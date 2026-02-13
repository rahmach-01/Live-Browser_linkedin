import streamlit as st
from dotenv import load_dotenv
load_dotenv()
import asyncio
import nest_asyncio
from playwright.async_api import async_playwright
from flask import Flask, Response
import threading
import time
from io import BytesIO

nest_asyncio.apply()

# Global proxy state
proxy_app = Flask(__name__)
page = None

@proxy_app.route('/')
def proxy():
    if page:
        content = page.content()
        return Response(content, mimetype='text/html')
    return "No browser"

def run_proxy():
    proxy_app.run(port=8507, threaded=True)

# Start proxy thread
if 'proxy_thread' not in st.session_state:
    st.session_state.proxy_thread = threading.Thread(target=run_proxy, daemon=True)
    st.session_state.proxy_thread.start()

async def control_browser(action="search hello"):
    global page
    playwright = await async_playwright().start()
    browser = await playwright.chromium.launch(headless=True, devtools=False)
    page = await browser.new_page(viewport={'width': 1200, 'height': 800})
    
    if "google" in action.lower():
        await page.goto("https://www.google.com")
        await page.fill('textarea[name="q"]', "hello")
        await page.press('textarea[name="q"]', 'Enter')
        await page.wait_for_load_state('networkidle')
    
    st.success(f"Executed: {action}")
    st.rerun()  # Refresh iframe

st.title("🌐 Full Browser Embed in Streamlit (Headless Proxy)")

col1, col2 = st.columns(2)

with col1:
    if st.button("🔍 Google: Search 'hello'"):
        asyncio.run(control_browser("search hello"))

with col2:
    st.components.v1.iframe("http://localhost:8502", 
                           width=800, height=600, scrolling=True)

st.caption("Full interactive browser via proxy. Agent controls via Playwright headless.")
