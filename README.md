# 🔴 LIVE Browser Preview

A Streamlit application that provides a real-time, interactive browser preview embedded within the UI. It uses Playwright in headless mode to browse websites and Streamlit Fragments for a near-live update experience.

## Prerequisites

- Python 3.11+
- [uv](https://github.com/astral-sh/uv) (recommended) or pip

## Setup

1. **Install dependencies**:
   ```bash
   pip install streamlit playwright nest_asyncio
   ```

2. **Install Playwright browsers**:
   ```bash
   playwright install chromium
   ```

## Running the App

Start the Streamlit server:

```bash
streamlit run ui.py
```

The application is configured to run in **headless mode**, so it will not open a new browser tab on your local machine. You can access the UI at `http://localhost:8501`.

## Features

- **Live Preview**: Updates the browser view every second.
- **Navigation**: Enter a URL and navigate directly.
- **Browser Controls**: Back, Forward, and Reload buttons.
- **Headless**: No local browser windows popped up.

---

## LinkedIn + CV Recruitment Analyst (LangChain v1)

A separate flow compares a candidate's **CV**, **LinkedIn profile**, and **job description** using a LangChain v1 agent with **TodoListMiddleware** and **ModelCallLimitMiddleware**, plus **Langfuse** for tracing and token usage per candidate.

### Inputs

1. **LinkedIn profile URL** – Candidate's profile link  
2. **CV / Resume text** – Pasted CV content  
3. **Job description** – Pasted JD  

### Output

Structured report with:

- **link_findings**: What the LinkedIn link confirms, contradicts, or adds vs the CV  
- **hunting_signals**: Standout signals (e.g. Impact Pattern, evidence, strength)  
- **verification_flags**: Gaps or questions to ask (with `question_to_ask`, `blocking`)  

### Run the app (Live Agent + Recruitment Analyst)

```bash
uv sync   # or: pip install -e .
playwright install chromium
streamlit run ui.py
```

Open the **"Recruitment Analyst"** tab for the CV + LinkedIn + JD flow.

### Environment

- **LLM**: Set `LITELLM_MODEL`, `LITELLM_API_KEY`, `BASE_URL_LITELLM` (or `OPENAI_API_KEY`) for the agent.
- **Langfuse** (optional): Set `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` to see traces and token consumption per candidate.
