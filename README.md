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
