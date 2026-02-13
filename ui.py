import streamlit as st
from streamlit.runtime.scriptrunner import add_script_run_ctx
from dotenv import load_dotenv
load_dotenv()
import asyncio
import nest_asyncio
from browser_manager import BrowserManager
from agent_engine import BrowserAgent, AgentState
from langchain_core.messages import HumanMessage, AIMessage
import json
import threading
import queue
import time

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

st.title("🤖 Operator: Live Agent Interface")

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
        "status": "thinking"
    }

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
                chat_status = f"🔄 Agent decided: {action['action']}"
                session_state_proxy['messages'].append({"role": "assistant", "content": chat_status})

                if action['action'] == "finish":
                    final_answer = action.get('answer', 'Done')
                    session_state_proxy['messages'].append({"role": "assistant", "content": final_answer})
                    session_state_proxy['is_running'] = False
                    break
            except:
                chat_status = f"🤖 {ai_msg}"
                session_state_proxy['messages'].append({"role": "assistant", "content": chat_status})
            
            # Execute (Act)
            if action:
                if action['action'] == "navigate":
                    browser_manager.navigate(action['url'])
                elif action['action'] == "click":
                    browser_manager.click(action['selector'])
                elif action['action'] == "type":
                    browser_manager.type(action['selector'], action['text'])
                elif action['action'] == "scroll":
                    browser_manager.scroll(action['direction'])
            
            # Observe
            time.sleep(1) # Wait for render
            state['screenshot'] = browser_manager.screenshot_base64()
            state['url'] = browser_manager.page.url if browser_manager.page else ""
        except Exception as e:
            session_state_proxy['messages'].append({"role": "assistant", "content": f"❌ Error: {str(e)}"})
            session_state_proxy['is_running'] = False
            break

def start_agent(user_input: str):
    st.session_state.is_running = True
    st.session_state.messages.append({"role": "user", "content": user_input})
    
    # We pass a dictionary proxy or just the session state directly if it's safe
    # In some Streamlit versions, you need to be careful with session_state in threads
    # For simplicity, we'll pass the session_state and hope for the best, or use a shared dict
    thread = threading.Thread(
        target=_agent_thread_fn, 
        args=(user_input, st.session_state.browser_manager, st.session_state.agent, st.session_state),
        daemon=True
    )
    add_script_run_ctx(thread)
    thread.start()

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

# Auto-refresh UI when agent is running to show new messages
if st.session_state.get('is_running'):
    time.sleep(1)
    st.rerun()
