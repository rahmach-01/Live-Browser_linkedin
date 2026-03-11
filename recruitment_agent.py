"""
LinkedIn + CV recruitment analysis agent using LangChain v1 create_agent
with TodoListMiddleware and ModelCallLimitMiddleware.
"""
import json
import os
from typing import Any, Optional

from dotenv import load_dotenv

load_dotenv()

# Optional: LangChain v1 agent API (create_agent, middleware)
try:
    from langchain.agents import create_agent
    from langchain.agents.middleware.todo import TodoListMiddleware
    LANGCHAIN_V1_AGENT = True
except ImportError:
    create_agent = None
    TodoListMiddleware = None
    LANGCHAIN_V1_AGENT = False

try:
    from langchain.agents.middleware import ModelCallLimitMiddleware
except ImportError:
    ModelCallLimitMiddleware = None

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI

from browser_manager import BrowserManager
from recruitment_schemas import CandidateReport, LinkFinding, HuntingSignal, VerificationFlag

# Default model (LiteLLM or OpenAI)
def _get_llm():
    model = os.getenv("LITELLM_MODEL") or "gpt-4o"
    api_key = os.getenv("LITELLM_API_KEY") or os.getenv("OPENAI_API_KEY")
    base_url = os.getenv("BASE_URL_LITELLM") or None
    return ChatOpenAI(
        model=model,
        api_key=api_key,
        base_url=base_url,
        temperature=0.2,
    )


def build_report_prompt(cv_text: str, job_description: str, linkedin_content: str) -> str:
    """Dynamic prompt for comparing CV, LinkedIn, and JD."""
    return f"""You are a senior talent advisor. Compare the candidate's CV with their LinkedIn profile content and the job description. Produce a structured recruitment report.

JOB DESCRIPTION:
{job_description}

---

CV TEXT:
{cv_text}

---

LINKEDIN PROFILE CONTENT (extracted from their profile page):
{linkedin_content}

---

TASK:
1. link_findings: For the LinkedIn link, state what confirms the CV, what contradicts it, and any extra signal (e.g. endorsements, recommendations) not in the CV.
2. hunting_signals: Identify what makes this person exceptional (e.g. Impact Pattern, Trajectory Velocity, Scope Beyond Title). Use evidence from CV and LinkedIn. Strength: strong/moderate/weak.
3. verification_flags: Things to confirm in interview (gaps, title mismatches, etc.). Include the exact question_to_ask and whether it is blocking.

Respond with valid JSON only, in this exact structure:
{{
  "link_findings": [
    {{
      "link_type": "LinkedIn",
      "url": "<the linkedin url>",
      "confirms": "string or null",
      "contradicts": "string or null",
      "extra_signal": "string or null"
    }}
  ],
  "hunting_signals": [
    {{
      "signal": "string",
      "evidence": "string",
      "strength": "strong|moderate|weak",
      "why_it_matters": "string"
    }}
  ],
  "verification_flags": [
    {{
      "flag": "string",
      "source": "string",
      "question_to_ask": "string",
      "blocking": false
    }}
  ]
}}
"""


def make_browser_tools(browser_manager: BrowserManager):
    """Create tools that use the shared BrowserManager (sync API)."""

    @tool
    def navigate_to_linkedin(url: str) -> str:
        """Navigate the browser to a LinkedIn profile URL. Call this first with the candidate's LinkedIn URL."""
        if not url.strip().startswith("http"):
            url = "https://" + url.strip()
        try:
            browser_manager.navigate(url)
            current = browser_manager.page.url if browser_manager.page else ""
            return f"Navigated to {current}"
        except Exception as e:
            return f"Navigation error: {e}"

    @tool
    def scroll_linkedin_page(direction: str = "down") -> str:
        """Scroll the current LinkedIn page up or down to load more sections (About, Experience, Education, etc.). Use 'down' or 'up'."""
        try:
            browser_manager.scroll(direction)
            return f"Scrolled {direction}"
        except Exception as e:
            return f"Scroll error: {e}"

    @tool
    def get_linkedin_page_text() -> str:
        """Extract the visible text content from the current LinkedIn profile page. Call this after navigating and scrolling to capture About, Experience, Education, skills, recommendations."""
        if not browser_manager.page:
            return "Browser not ready. Call navigate_to_linkedin first."
        try:
            text = browser_manager._run_coro(
                browser_manager.page.evaluate("""() => {
                    const sel = document.querySelector('.scaffold-layout__main') || document.querySelector('main') || document.body;
                    return sel ? sel.innerText : document.body.innerText;
                }""")
            )
            return (text or "")[:15000]
        except Exception as e:
            return f"Error getting page text: {e}"

    return [navigate_to_linkedin, scroll_linkedin_page, get_linkedin_page_text]


def make_produce_report_tool(cv_text: str, job_description: str, linkedin_url: str):
    """Tool that takes collected LinkedIn content and produces the structured report (CV + JD + LinkedIn comparison)."""
    llm = _get_llm()

    @tool
    def produce_candidate_report(linkedin_content: str) -> str:
        """Call this when you have collected enough LinkedIn profile text. Pass the full extracted LinkedIn content. It will compare CV, job description, and LinkedIn and return the recruitment report as JSON."""
        prompt = build_report_prompt(cv_text, job_description, linkedin_content)
        msg = HumanMessage(content=prompt)
        response = llm.invoke([msg])
        return response.content

    return produce_candidate_report


def build_system_prompt(linkedin_url: str, job_description: str) -> str:
    """Dynamic system prompt for the recruitment agent."""
    return f"""You are a recruitment analyst. You have access to:
1. The candidate's CV (provided in context).
2. The job description: {job_description[:500]}...
3. Browser tools to open their LinkedIn profile and extract content.

Your plan (use write_todos at the start):
1. Navigate to the LinkedIn profile: {linkedin_url}
2. Scroll the page to load key sections (About, Experience, Education, Skills, Recommendations).
3. Extract the page text with get_linkedin_page_text.
4. When you have enough content, call produce_candidate_report with the full LinkedIn text to generate link_findings, hunting_signals, and verification_flags.

Be efficient: scroll a few times if needed, then extract and produce the report. Do not scroll endlessly."""


def create_recruitment_agent(
    browser_manager: BrowserManager,
    cv_text: str,
    job_description: str,
    linkedin_url: str,
    model_call_limit: int = 25,
) -> tuple[Any, list]:
    """
    Create the LangChain v1 agent with TodoList + ModelCallLimit middleware and recruitment tools.
    Returns (agent, tools). Falls back to (llm.bind_tools(tools), tools) if create_agent is not available.
    """
    tools = make_browser_tools(browser_manager)
    tools.append(make_produce_report_tool(cv_text, job_description, linkedin_url))

    system_prompt = build_system_prompt(linkedin_url, job_description)
    llm = _get_llm()

    if LANGCHAIN_V1_AGENT and create_agent is not None:
        middleware = [
            TodoListMiddleware(
                system_prompt="At the start of the task, call write_todos once to create a clear plan (navigate, scroll, extract, produce report).",
                tool_description="Create a todo list for: 1) Navigate to LinkedIn, 2) Scroll to load sections, 3) Get page text, 4) Produce candidate report.",
            ),
        ]
        if ModelCallLimitMiddleware is not None:
            try:
                # Python API may use run_limit/thread_limit; fallback to no-arg if signature differs
                middleware.append(ModelCallLimitMiddleware(run_limit=model_call_limit))
            except TypeError:
                try:
                    middleware.append(ModelCallLimitMiddleware())
                except TypeError:
                    pass  # Skip middleware if constructor signature doesn't match
        agent = create_agent(
            llm,
            tools=tools,
            system_prompt=system_prompt,
            middleware=middleware,
        )
        return agent, tools

    # Fallback: use LangChain with bind_tools (no middleware)
    return llm.bind_tools(tools), tools


def get_langfuse_handler(candidate_id: Optional[str] = None):
    """Return a Langfuse callback handler for tracing and token usage per candidate.
    session_id/user_id are passed via config at invoke time, not constructor."""
    try:
        from langfuse.langchain import CallbackHandler as LangfuseCallbackHandler
        return LangfuseCallbackHandler()
    except ImportError:
        return None


def flush_langfuse():
    """Ensure Langfuse sends all pending events (e.g. after run_recruitment_analysis)."""
    try:
        from langfuse import flush
        flush()
    except ImportError:
        pass


def run_recruitment_analysis(
    browser_manager: BrowserManager,
    linkedin_url: str,
    cv_text: str,
    job_description: str,
    callbacks: Optional[list] = None,
    candidate_id: Optional[str] = None,
) -> dict:
    """
    Run the full recruitment analysis: plan with todos, use browser to get LinkedIn content, produce report.
    Returns dict with keys: link_findings, hunting_signals, verification_flags (and optionally todos, messages).
    """
    agent, tools = create_recruitment_agent(
        browser_manager, cv_text, job_description, linkedin_url
    )

    user_message = (
        f"Analyze this candidate. LinkedIn: {linkedin_url}. "
        "Use your todos: navigate to the LinkedIn URL, scroll to load About/Experience/Education, "
        "get the page text, then call produce_candidate_report with that text. Return the final report."
    )

    config: dict = {}
    if callbacks is None and candidate_id:
        langfuse_handler = get_langfuse_handler(candidate_id)
        if langfuse_handler:
            callbacks = [langfuse_handler]
    if callbacks:
        config["callbacks"] = callbacks
    if candidate_id:
        config["run_name"] = f"recruitment_{candidate_id}"
        config["tags"] = [candidate_id, linkedin_url]

    if hasattr(agent, "invoke"):
        # Compiled graph (create_agent)
        result = agent.invoke(
            {"messages": [HumanMessage(content=user_message)]},
            config=config or None,
        )
        messages = result.get("messages", [])
        todos = result.get("todos", [])

        # Last tool message might contain the report JSON
        report_json = None
        for m in reversed(messages):
            if hasattr(m, "content") and m.content and isinstance(m.content, str):
                if "link_findings" in m.content or "verification_flags" in m.content:
                    try:
                        report_json = json.loads(
                            m.content.replace("```json", "").replace("```", "").strip()
                        )
                        break
                    except json.JSONDecodeError:
                        continue

        if report_json is None:
            # Try last AI message
            for m in reversed(messages):
                if hasattr(m, "content") and m.content:
                    s = m.content if isinstance(m.content, str) else str(m.content)
                    try:
                        report_json = json.loads(
                            s.replace("```json", "").replace("```", "").strip()
                        )
                        break
                    except (json.JSONDecodeError, TypeError):
                        continue

        if report_json:
            return {
                "link_findings": report_json.get("link_findings", []),
                "hunting_signals": report_json.get("hunting_signals", []),
                "verification_flags": report_json.get("verification_flags", []),
                "todos": todos,
                "messages": messages,
            }

        return {
            "link_findings": [],
            "hunting_signals": [],
            "verification_flags": [],
            "todos": todos,
            "messages": messages,
            "error": "Could not parse report JSON from agent response.",
        }

    # Fallback: simple tool loop (no create_agent)
    from langchain_core.messages import ToolMessage

    messages = [HumanMessage(content=user_message)]
    for _ in range(20):
        response = agent.invoke(messages, config=config or None)
        if not hasattr(response, "tool_calls") or not response.tool_calls:
            break
        messages.append(response)
        for tc in response.tool_calls:
            name = tc["name"]
            args = tc.get("args", {})
            tool_obj = next((t for t in tools if t.name == name), None)
            if not tool_obj:
                messages.append(
                    ToolMessage(content=f"Unknown tool: {name}", tool_call_id=tc["id"])
                )
                continue
            try:
                out = tool_obj.invoke(args)
                messages.append(
                    ToolMessage(content=str(out), tool_call_id=tc["id"])
                )
            except Exception as e:
                messages.append(
                    ToolMessage(content=f"Error: {e}", tool_call_id=tc["id"])
                )
        if len(messages) > 30:
            break

    # Parse last report from tool output
    report_json = None
    for m in reversed(messages):
        if hasattr(m, "content") and "link_findings" in str(m.content):
            try:
                report_json = json.loads(
                    str(m.content).replace("```json", "").replace("```", "").strip()
                )
                break
            except json.JSONDecodeError:
                continue

    return {
        "link_findings": report_json.get("link_findings", []) if report_json else [],
        "hunting_signals": report_json.get("hunting_signals", []) if report_json else [],
        "verification_flags": report_json.get("verification_flags", []) if report_json else [],
        "todos": [],
        "messages": messages,
    }
