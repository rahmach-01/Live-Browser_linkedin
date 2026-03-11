import functions_framework
import json
import vertexai
from vertexai.generative_models import GenerativeModel

vertexai.init(project="your-project-id", location="us-central1")

# ─────────────────────────────────────────────
# THE CORE PROMPT
# ─────────────────────────────────────────────

def build_prompt(cv_text: str, links_content: dict, job_description: str) -> str:
    return f"""
You are a senior talent advisor helping a hiring manager 
find the best possible candidate — not just a matching one.

Your job is to read this CV and any content from links found in it,
then produce a clear, honest signal report.

You are working across ALL professional domains — tech, healthcare, 
law, finance, education, engineering, marketing, research, design, 
operations, and others. Adapt your reading accordingly.

---

JOB DESCRIPTION:
{job_description}

---

CV TEXT:
{cv_text}

---

CONTENT FROM CV LINKS:
{json.dumps(links_content, indent=2)}

---

YOUR TASK:

Read everything above and extract two things:

1. HUNTING SIGNALS  — what makes this person exceptional or potentially exceptional
2. VERIFICATION FLAGS — the small number of things that must be confirmed before moving forward

Do NOT produce a long report.
Do NOT score everything.
Do NOT check for AI writing.
Be direct. Be specific. Use plain language.

---

RESPOND IN THIS EXACT JSON STRUCTURE:

{{
  "candidate_name": "extracted from CV",
  "domain": "inferred domain — be specific e.g. Clinical Healthcare, Frontend Engineering, B2B Marketing",
  "seniority_read": "what level they are actually operating at based on evidence — ignore their title",

  "jd_match": {{
    "strong": ["requirement from JD that CV clearly addresses — one line each"],
    "partial": [
      {{
        "requirement": "what JD asks for",
        "what_cv_shows": "what candidate actually shows",
        "gap": "what is missing or unclear"
      }}
    ],
    "absent": ["JD requirement with zero evidence in CV or links"]
  }},

  "hunting_signals": [
    {{
      "signal": "name the signal — e.g. Trajectory Velocity / Voluntary Difficulty / Scope Beyond Title / Obsession Evidence / Transfer Thinking / Impact Pattern / Self-Directed Learning",
      "evidence": "specific thing from CV or links that shows this — quote or describe exactly what you saw",
      "strength": "strong / moderate / weak",
      "why_it_matters": "one sentence — what does this predict about this person?"
    }}
  ],

  "verification_flags": [
    {{
      "flag": "what needs to be confirmed",
      "source": "where the discrepancy or question came from — CV, LinkedIn, link, date, title",
      "question_to_ask": "the exact question the hiring manager should ask — plain language",
      "blocking": true or false
    }}
  ],

  "link_findings": [
    {{
      "link_type": "LinkedIn / GitHub / Portfolio / Publication / Certificate / Company / Other",
      "url": "the link",
      "confirms": "what CV claim this supports — or null",
      "contradicts": "what CV claim this weakens — or null",
      "extra_signal": "anything found here that the CV did not mention — or null"
    }}
  ],

  "tension_note": "If JD match is lower than hunting potential — write one honest sentence explaining the tension. Otherwise null.",

  "what_to_test_next": {{
    "quiz": ["exact knowledge gap to test — one line each — domain appropriate"],
    "interview": ["exact behavioral or contextual question to probe — one line each"],
    "practical": ["exact scenario or task that would surface unresolved signal — one line each"]
  }},

  "hiring_manager_summary": {{
    "one_line": "one sentence — who is this person really?",
    "continue": true or false,
    "reason_if_no": "only if continue is false — one sentence why",
    "biggest_question": "the one thing that matters most to find out next"
  }}
}}

---

RULES:

- Be specific. Never write "strong leadership skills." Write what you actually saw.
- Hunting signals must come from real evidence in the CV or links — not inference.
- If a link is broken or inaccessible, note it in link_findings with url and null for the rest.
- If domain is unclear from CV, say so — do not guess.
- Verification flags should be maximum 3. Only the ones that actually matter.
- what_to_test_next must be tailored to this specific candidate and this specific JD — never generic.
- If no hunting signals are found, return an empty array — do not invent them.
- The hiring_manager_summary one_line must be honest — not a sales pitch for the candidate.
"""


# ─────────────────────────────────────────────
# LINK CONTENT FETCHER
# ─────────────────────────────────────────────

import requests
from bs4 import BeautifulSoup
import re

def extract_links_from_cv(cv_text: str) -> list:
    """Extract all URLs from raw CV text"""
    url_pattern = r'https?://[^\s\)\]\,\"\'<>]+'
    return list(set(re.findall(url_pattern, cv_text)))

def classify_link(url: str) -> str:
    """Classify link type by domain"""
    rules = {
        "linkedin.com":   "LinkedIn",
        "github.com":     "GitHub",
        "gitlab.com":     "GitHub",
        "behance.net":    "Portfolio",
        "dribbble.com":   "Portfolio",
        "medium.com":     "Publication",
        "scholar.google": "Publication",
        "researchgate":   "Publication",
        "credly.com":     "Certificate",
        "coursera.org":   "Certificate",
        "credential":     "Certificate",
    }
    for key, label in rules.items():
        if key in url:
            return label
    return "Other"

def fetch_link_content(url: str) -> dict:
    """
    Fetch and extract readable text from a URL.
    Returns structured content or error state.
    """
    result = {
        "url": url,
        "type": classify_link(url),
        "accessible": False,
        "content": None,
        "error": None
    }
    try:
        headers = {"User-Agent": "Mozilla/5.0"}
        resp = requests.get(url, headers=headers, timeout=8)
        if resp.status_code == 200:
            soup = BeautifulSoup(resp.text, "html.parser")
            # Remove noise
            for tag in soup(["script", "style", "nav", "footer", "header"]):
                tag.decompose()
            text = soup.get_text(separator=" ", strip=True)
            # Trim to relevant length
            result["accessible"] = True
            result["content"] = text[:3000]
        else:
            result["error"] = f"HTTP {resp.status_code}"
    except Exception as e:
        result["error"] = str(e)
    return result

def fetch_all_links(cv_text: str) -> dict:
    """Fetch content from all links found in CV"""
    links = extract_links_from_cv(cv_text)
    return {link: fetch_link_content(link) for link in links[:10]}  # cap at 10 links


# ─────────────────────────────────────────────
# GCP CLOUD FUNCTION ENTRY POINT
# ─────────────────────────────────────────────

@functions_framework.http
def analyze_candidate(request):
    """
    POST endpoint
    Body: { "cv_text": "...", "job_description": "..." }
    Returns: structured hunting + verification report
    """

    # ── Parse input ──────────────────────────
    body = request.get_json(silent=True)
    if not body:
        return ({"error": "Request body required"}, 400)

    cv_text = body.get("cv_text", "").strip()
    job_description = body.get("job_description", "").strip()

    if not cv_text or not job_description:
        return ({"error": "cv_text and job_description are required"}, 400)

    # ── Fetch link content ───────────────────
    links_content = fetch_all_links(cv_text)

    # ── Build and run prompt ─────────────────
    prompt = build_prompt(cv_text, links_content, job_description)

    model = GenerativeModel("gemini-1.5-pro")
    response = model.generate_content(
        prompt,
        generation_config={
            "temperature": 0.2,       # low — we want precision not creativity
            "max_output_tokens": 4096,
            "response_mime_type": "application/json"
        }
    )

    # ── Parse and return ─────────────────────
    try:
        result = json.loads(response.text)
        return (result, 200)
    except json.JSONDecodeError:
        return ({
            "error": "Model returned invalid JSON",
            "raw": response.text
        }, 500)