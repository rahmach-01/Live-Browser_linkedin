import asyncio
import sys
import threading
from playwright.async_api import async_playwright
import base64
from concurrent.futures import Future
import os

class BrowserManager:
    def __init__(self, session_file=None):
        # On Windows, subprocess creation requires ProactorEventLoop (SelectorEventLoop raises NotImplementedError).
        if sys.platform == "win32":
            self.loop = asyncio.ProactorEventLoop()
        else:
            self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()
        
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.session_file = session_file or ".browser_session.json"

    def _run_loop(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def _run_coro(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result()

    def start(self):
        if not self.page:
            self._run_coro(self._start_async())

    async def _start_async(self):
        self.playwright = await async_playwright().start()
        
        # Launch with anti-detection args
        self.browser = await self.playwright.chromium.launch(
            headless=True,  # Keep headless but bypass detection
            args=[
                '--disable-blink-features=AutomationControlled',
                '--disable-dev-shm-usage',
                '--disable-web-security',
                '--disable-features=IsolateOrigins,site-per-process',
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-accelerated-2d-canvas',
                '--no-first-run',
                '--no-zygote',
                '--disable-gpu'
            ]
        )
        
        # Create context with realistic fingerprint and optional session persistence
        context_options = {
            'viewport': {'width': 1920, 'height': 1080},
            'user_agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'locale': 'en-US',
            'timezone_id': 'America/New_York',
            'permissions': ['geolocation', 'notifications'],
            'color_scheme': 'dark',
            'extra_http_headers': {
                'Accept-Language': 'en-US,en;q=0.9',
                'Accept-Encoding': 'gzip, deflate, br',
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
                'Sec-Fetch-Site': 'none',
                'Sec-Fetch-Mode': 'navigate',
                'Sec-Fetch-User': '?1',
                'Sec-Fetch-Dest': 'document',
            }
        }
        
        # Load saved session if exists
        if os.path.exists(self.session_file):
            context_options['storage_state'] = self.session_file
        
        self.context = await self.browser.new_context(**context_options)
        
        self.page = await self.context.new_page()
        
        # Inject anti-detection scripts
        await self.page.add_init_script("""
            // Remove webdriver flag
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            });
            
            // Mock plugins
            Object.defineProperty(navigator, 'plugins', {
                get: () => [1, 2, 3, 4, 5]
            });
            
            // Mock languages
            Object.defineProperty(navigator, 'languages', {
                get: () => ['en-US', 'en']
            });
            
            // Mock chrome object
            window.chrome = {
                runtime: {}
            };
            
            // Mock permissions
            const originalQuery = window.navigator.permissions.query;
            window.navigator.permissions.query = (parameters) => (
                parameters.name === 'notifications' ?
                    Promise.resolve({ state: Notification.permission }) :
                    originalQuery(parameters)
            );
        """)

    def stop(self):
        if self.page:
            self._run_coro(self._stop_async())

    async def _stop_async(self):
        # Save session before closing
        try:
            await self.context.storage_state(path=self.session_file)
        except:
            pass
        await self.browser.close()
        await self.playwright.stop()
        self.page = self.context = self.browser = self.playwright = None

    def navigate(self, url: str):
        try:
            return self._run_coro(self.page.goto(url, wait_until="networkidle"))
        except Exception as e:
            print(f"Navigation error: {e}")
            return None

    def click(self, selector: str):
        try:
            return self._run_coro(self.page.click(selector))
        except Exception as e:
            print(f"Click error: {e}")
            return None

    def type(self, selector: str, text: str):
        try:
            return self._run_coro(self.page.fill(selector, text))
        except Exception as e:
            print(f"Type error: {e}")
            return None

    async def _scroll_async(self, direction: str):
        """Scroll using multiple strategies so it works on SPAs (e.g. LinkedIn) that use inner scroll containers."""
        step = 800
        down = direction == "down"
        delta = step if down else -step
        # 1) Mouse wheel at center of viewport – many SPAs (e.g. LinkedIn) handle this
        try:
            await self.page.mouse.move(500, 400)
            await self.page.mouse.wheel(0, delta)
            await asyncio.sleep(0.1)
            await self.page.mouse.wheel(0, delta)
            await asyncio.sleep(0.15)
        except Exception:
            pass
        # 2) Keyboard Page Down/Up – fallback when wheel isn't enough
        try:
            key = "PageDown" if down else "PageUp"
            for _ in range(2):
                await self.page.keyboard.press(key)
                await asyncio.sleep(0.15)
        except Exception:
            pass
        # 3) Scroll document and main container via JS (LinkedIn inner scroll containers)
        try:
            await self.page.evaluate(
                """([step, down]) => {
                    const d = down ? step : -step;
                    const el = document.scrollingElement || document.documentElement;
                    if (el) el.scrollTop += d;
                    const main = document.querySelector('main') || document.querySelector('[role="main"]')
                        || document.querySelector('.scaffold-layout__main') || document.querySelector('#main');
                    if (main && main.scrollHeight > main.clientHeight) main.scrollTop += d;
                    window.scrollBy(0, d);
                }""",
                [step, down],
            )
        except Exception:
            pass
        await asyncio.sleep(0.2)

    def scroll(self, direction: str):
        try:
            self._run_coro(self._scroll_async(direction))
        except Exception as e:
            print(f"Scroll error: {e}")

    def screenshot_base64(self):
        if not self.page: return ""
        try:
            screenshot = self._run_coro(self.page.screenshot(full_page=False, timeout=5000))
            return base64.b64encode(screenshot).decode('utf-8')
        except Exception as e:
            print(f"Screenshot (base64) error: {e}")
            return ""

    def screenshot_bytes(self):
        if not self.page: return None
        try:
            return self._run_coro(self.page.screenshot(full_page=False, timeout=5000))
        except Exception as e:
            print(f"Screenshot (bytes) error: {e}")
            return None

    def is_active(self):
        return self.page is not None
