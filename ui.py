import streamlit as st
from streamlit.runtime.scriptrunner import add_script_run_ctx
from dotenv import load_dotenv
load_dotenv()
import asyncio
import nest_asyncio
import json
import threading
import time
import uuid

from browser_manager import BrowserManager
from agent_engine import BrowserAgent, AgentState
from langchain_core.messages import HumanMessage, AIMessage

nest_asyncio.apply()

st.set_page_config(page_title="Operator Live Browser", layout="wide")

# Initialize shared components
import os
if "GOOGLE_API_KEY" not in os.environ:
    st.sidebar.error("⚠️ GOOGLE_API_KEY is missing! Please set it in your environment or .env file.")

if "browser_manager" not in st.session_state:
    st.session_state.browser_manager = BrowserManager()
if "agent" not in st.session_state:
    st.session_state.agent = BrowserAgent()
if "messages" not in st.session_state:
    st.session_state.messages = []
if "is_running" not in st.session_state:
    st.session_state.is_running = False
# Recruitment Analyst state
if "recruitment_report" not in st.session_state:
    st.session_state.recruitment_report = None
if "recruitment_running" not in st.session_state:
    st.session_state.recruitment_running = False
if "recruitment_todos" not in st.session_state:
    st.session_state.recruitment_todos = []

tab_live, tab_recruitment = st.tabs(["🤖 Live Agent", "📋 Recruitment Analyst"])

col_chat, col_browser = st.columns([1, 1])

def _agent_thread_fn(user_input, browser_manager, agent, session_state_proxy):
    # This runs in a background thread
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    
    browser_manager.start()
    
    # Initial state
    screenshot = browser_manager.screenshot_base64()
    state = {
        "messages": [HumanMessage(content=user_input)],
        "screenshot": screenshot,
        "url": browser_manager.page.url if browser_manager.page else "",
        "last_action": "start",
        "status": "thinking",
        "recent_actions": [],
    }

    MAX_CONSECUTIVE_SCROLLS = 4  # force different action or finish after this many scrolls in a row

    while session_state_proxy.get('is_running', False):
        try:
            # Think
            result = loop.run_until_complete(agent.workflow.ainvoke(state))
            state.update(result)

            # Update messages
            ai_msg = state['messages'][-1].content
            action = None
            try:
                action = json.loads(state['last_action'])

                # Guard: if agent keeps scrolling, force finish so we don't loop forever
                recent = state.get("recent_actions") or []
                if action['action'] == "scroll" and len(recent) >= MAX_CONSECUTIVE_SCROLLS:
                    if all(a == "scroll" for a in recent[-MAX_CONSECUTIVE_SCROLLS:]):
                        action = {
                            "action": "finish",
                            "answer": "Stopped after repeated scrolling. Could not find the requested section in view. Try asking for a specific section (e.g. 'Click the Education section') or a shorter summary.",
                        }
                        session_state_proxy['messages'].append({"role": "assistant", "content": "🔄 Agent decided: scroll (limit reached, forcing finish)"})
                else:
                    chat_status = f"🔄 Agent decided: {action['action']}"
                    session_state_proxy['messages'].append({"role": "assistant", "content": chat_status})

                if action['action'] == "finish":
                    final_answer = action.get('answer', 'Done')
                    session_state_proxy['messages'].append({"role": "assistant", "content": final_answer})
                    session_state_proxy['is_running'] = False
                    break
            except Exception:
                chat_status = f"🤖 {ai_msg}"
                session_state_proxy['messages'].append({"role": "assistant", "content": chat_status})

            # Track recent actions for next turn (so agent can avoid repeating)
            recent = state.get("recent_actions") or []
            if action and action.get("action"):
                recent = (recent + [action["action"]])[-10:]
            state["recent_actions"] = recent

            # Execute (Act)
            if action:
                if action['action'] == "navigate":
                    browser_manager.navigate(action['url'])
                elif action['action'] == "click":
                    browser_manager.click(action.get('selector', ''))
                elif action['action'] == "type":
                    browser_manager.type(action.get('selector', ''), action.get('text', ''))
                elif action['action'] == "scroll":
                    browser_manager.scroll(action.get('direction', 'down'))

            # Observe (extra wait after scroll so the page actually moves before screenshot)
            wait_sec = 1.5 if (action and action.get("action") == "scroll") else 1
            time.sleep(wait_sec)
            state['screenshot'] = browser_manager.screenshot_base64()
            state['url'] = browser_manager.page.url if browser_manager.page else ""
        except Exception as e:
            session_state_proxy['messages'].append({"role": "assistant", "content": f"❌ Error: {str(e)}"})
            session_state_proxy['is_running'] = False
            break

def start_agent(user_input: str):
    st.session_state.is_running = True
    st.session_state.messages.append({"role": "user", "content": user_input})
    
    thread = threading.Thread(
        target=_agent_thread_fn, 
        args=(user_input, st.session_state.browser_manager, st.session_state.agent, st.session_state),
        daemon=True
    )
    add_script_run_ctx(thread)
    thread.start()


def _recruitment_thread_fn(linkedin_url, cv_text, job_description, candidate_id, session_state_proxy):
    from recruitment_agent import run_recruitment_analysis, flush_langfuse
    bm = BrowserManager()
    try:
        bm.start()
        report = run_recruitment_analysis(
            bm,
            linkedin_url=linkedin_url,
            cv_text=cv_text,
            job_description=job_description,
            candidate_id=candidate_id,
        )
        session_state_proxy["recruitment_report"] = report
        session_state_proxy["recruitment_todos"] = report.get("todos", [])
        flush_langfuse()
    except Exception as e:
        session_state_proxy["recruitment_report"] = {
            "link_findings": [],
            "hunting_signals": [],
            "verification_flags": [],
            "error": str(e),
        }
    finally:
        session_state_proxy["recruitment_running"] = False
        try:
            bm.stop()
        except Exception:
            pass


@st.fragment(run_every=1.0)
def live_browser_view():
    with st.container(border=True):
        st.subheader("🌐 Live Browser View")
        if st.session_state.browser_manager.is_active():
            screenshot = st.session_state.browser_manager.screenshot_bytes()
            if screenshot:
                st.image(screenshot, width='stretch')
                st.caption(f"URL: {st.session_state.browser_manager.page.url if st.session_state.browser_manager.page else 'Navigating...'}")
        else:
            st.info("Browser is idle. Start a task to see live view.")


# ---------- Tab: Live Agent ----------
with tab_live:
    with col_chat:
        st.subheader("💬 Agent Chat")
        chat_container = st.container(height=500)
        for msg in st.session_state.messages:
            with chat_container.chat_message(msg["role"]):
                st.write(msg["content"])
        
        if prompt := st.chat_input("What should the agent do?"):
            start_agent(prompt)
            st.rerun()

        st.divider()
        if st.button("🔍 Agent: Analyze GitHub Profile", width="stretch"):
            start_agent("Go to https://github.com/microsoft/playwright and tell me how many stars it has.")
            st.rerun()

    with col_browser:
        live_browser_view()
        
        if st.button("⏹️ Stop Agent", width="stretch"):
            st.session_state.is_running = False
            st.session_state.browser_manager.stop()
            st.rerun()

# ---------- Tab: Recruitment Analyst ----------
with tab_recruitment:
    st.caption("Compare CV, LinkedIn profile, and job description. Uses LangChain v1 agent with TodoList + ModelCallLimit middleware and Langfuse tracing.")
    with st.form("recruitment_form"):
        rec_linkedin = st.text_input("LinkedIn profile URL", placeholder="https://www.linkedin.com/in/username/")
        rec_cv = st.text_area("CV / Resume text", placeholder="Paste the candidate's CV...", height=180)
        rec_jd = st.text_area("Job description", placeholder="Paste the job description...", height=120)
        rec_candidate_id = st.text_input("Candidate ID (optional)", placeholder="e.g. john_doe_2024", help="For Langfuse tracing / token usage per candidate.")
        rec_submitted = st.form_submit_button("Run analysis")

    if rec_submitted:
        if not rec_linkedin or not rec_cv or not rec_jd:
            st.error("Please fill in LinkedIn URL, CV text, and Job description.")
        else:
            st.session_state.recruitment_running = True
            st.session_state.recruitment_report = None
            st.session_state.recruitment_todos = []
            cid = rec_candidate_id or str(uuid.uuid4())[:8]
            thread = threading.Thread(
                target=_recruitment_thread_fn,
                args=(rec_linkedin, rec_cv, rec_jd, cid, st.session_state),
                daemon=True,
            )
            add_script_run_ctx(thread)
            thread.start()
            st.rerun()

    @st.fragment(run_every=2.0)
    def recruitment_poll():
        if st.session_state.recruitment_running:
            st.info("Analysis in progress: opening LinkedIn and extracting content. This may take a minute.")
            st.rerun()

    recruitment_poll()

    rec_report = st.session_state.get("recruitment_report")
    rec_todos = st.session_state.get("recruitment_todos", [])

    if rec_todos:
        st.subheader("Plan (todos)")
        for i, t in enumerate(rec_todos, 1):
            if isinstance(t, dict):
                status = t.get("status", "pending")
                label = t.get("title", t.get("content", str(t)))
            else:
                status = getattr(t, "status", "pending")
                label = getattr(t, "title", getattr(t, "content", str(t)))
            st.write(f"{i}. {label} — *{status}*")

    if rec_report:
        st.subheader("Report")
        if rec_report.get("error"):
            st.error(rec_report["error"])
        c1, c2, c3 = st.columns(3)
        with c1:
            st.markdown("#### Link findings (CV vs LinkedIn)")
            for f in rec_report.get("link_findings", []):
                if isinstance(f, dict):
                    st.markdown(f"**{f.get('link_type', '')}** — {f.get('url', '')}")
                    if f.get("confirms"):
                        st.success(f"Confirms: {f['confirms']}")
                    if f.get("contradicts"):
                        st.warning(f"Contradicts: {f['contradicts']}")
                    if f.get("extra_signal"):
                        st.info(f"Extra: {f['extra_signal']}")
        with c2:
            st.markdown("#### Hunting signals")
            for h in rec_report.get("hunting_signals", []):
                if isinstance(h, dict):
                    st.markdown(f"**{h.get('signal', '')}** ({h.get('strength', '')})")
                    st.caption(h.get("evidence", ""))
                    st.write(h.get("why_it_matters", ""))
        with c3:
            st.markdown("#### Verification flags")
            for v in rec_report.get("verification_flags", []):
                if isinstance(v, dict):
                    st.markdown(f"**{v.get('flag', '')}**")
                    st.caption(v.get("source", ""))
                    st.write(f"Question: {v.get('question_to_ask', '')}")
                    if v.get("blocking"):
                        st.error("Blocking")
        with st.expander("Raw JSON"):
            st.json({
                "link_findings": rec_report.get("link_findings", []),
                "hunting_signals": rec_report.get("hunting_signals", []),
                "verification_flags": rec_report.get("verification_flags", []),
            })

# Auto-refresh UI when agent is running to show new messages
if st.session_state.get('is_running'):
    time.sleep(1)
    st.rerun()
