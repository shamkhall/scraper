import asyncio
import nodriver as uc
from logger import log


class BrowserPool:
    """Pool of browser tabs for parallel fetching through Cloudflare."""

    def __init__(self, pool_size: int = 10):
        self._browser = None
        self._tabs: asyncio.Queue = asyncio.Queue()
        self._pool_size = pool_size
        self._init_lock = asyncio.Lock()
        self._ready = False

    async def init(self):
        """Start browser, solve Cloudflare, create tab pool."""
        async with self._init_lock:
            if self._ready:
                return

            log.info("Starting undetected Chrome (%d tabs)...", self._pool_size)
            self._browser = await uc.start()

            # Solve Cloudflare on first page
            page = await self._browser.get("https://turbo.az/autos")
            log.info("Waiting for Cloudflare challenge...")
            for i in range(60):
                await page.sleep(1)
                try:
                    title = await page.evaluate("document.title")
                    if "moment" not in title.lower() and "just" not in title.lower():
                        log.info("Cloudflare solved after %ds", i)
                        break
                except Exception:
                    continue
            else:
                raise RuntimeError("Cloudflare challenge not solved after 60s")

            # Put the first tab back into the pool
            await self._tabs.put(page)

            # Create additional tabs via JS window.open
            for i in range(self._pool_size - 1):
                await page.evaluate("window.open('about:blank', '_blank')")
                await asyncio.sleep(0.3)

            # Collect all tabs from browser
            tabs = self._browser.tabs
            log.info("Browser has %d tabs", len(tabs))
            for tab in tabs:
                if tab != page:
                    await self._tabs.put(tab)

            log.info("Browser pool ready: %d tabs", self._pool_size)
            self._ready = True

    async def fetch(self, url: str, max_retries: int = 3) -> str:
        """Fetch a URL using an available tab from the pool."""
        await self.init()

        tab = await self._tabs.get()
        try:
            for attempt in range(max_retries):
                try:
                    await tab.get(url)
                    # Wait for content to load
                    for _ in range(10):
                        await tab.sleep(0.3)
                        content = await tab.get_content()
                        if len(content) > 2000:
                            return content
                    # If content is still small, might be challenge
                    content = await tab.get_content()
                    if len(content) > 2000:
                        return content
                    log.warning("Short response (%d chars) for %s, retrying...", len(content), url)
                except Exception as e:
                    if attempt == max_retries - 1:
                        raise
                    log.warning("Tab fetch failed for %s (attempt %d): %s", url, attempt + 1, e)
                    await asyncio.sleep(1)
            raise RuntimeError(f"Failed to fetch {url} after {max_retries} retries")
        finally:
            await self._tabs.put(tab)

    def close(self):
        if self._browser:
            self._browser.stop()
            self._browser = None


_pool = BrowserPool()


async def init_browser(pool_size: int = 10):
    """Initialize the browser pool. Call before starting workers."""
    _pool._pool_size = pool_size
    await _pool.init()


async def fetch(session, url: str, max_retries: int = 3, **kwargs) -> str:
    """Fetch a URL through the browser tab pool.

    The session parameter is kept for API compatibility but not used.
    """
    return await _pool.fetch(url, max_retries=max_retries)


def close_browser():
    _pool.close()
