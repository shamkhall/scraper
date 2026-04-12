import asyncio
import nodriver as uc
from logger import log


class BrowserFetcher:
    """Uses nodriver (undetected Chrome) to fetch pages through Cloudflare."""

    def __init__(self):
        self._browser = None
        self._page = None
        self._lock = asyncio.Lock()

    async def init(self):
        """Start browser and solve Cloudflare challenge."""
        log.info("Starting undetected Chrome...")
        self._browser = await uc.start()
        self._page = await self._browser.get("https://turbo.az/autos")

        log.info("Waiting for Cloudflare challenge...")
        for i in range(60):
            await self._page.sleep(1)
            try:
                title = await self._page.evaluate("document.title")
                if "moment" not in title.lower() and "just" not in title.lower():
                    log.info("Cloudflare solved after %ds", i)
                    return
            except Exception:
                continue
        raise RuntimeError("Cloudflare challenge not solved after 60s")

    async def fetch(self, url: str, max_retries: int = 3) -> str:
        """Fetch a URL through the browser. Sequential via lock."""
        async with self._lock:
            for attempt in range(max_retries):
                try:
                    await self._page.get(url, new_tab=False)
                    # Wait for content
                    for _ in range(15):
                        await self._page.sleep(0.2)
                        content = await self._page.get_content()
                        if len(content) > 3000 and "Just a moment" not in content[:500]:
                            return content
                    # Final attempt
                    content = await self._page.get_content()
                    if len(content) > 3000:
                        return content
                    log.warning("Short response for %s (%d chars), retry %d", url, len(content), attempt + 1)
                except Exception as e:
                    if attempt == max_retries - 1:
                        raise
                    log.warning("Fetch error for %s: %s (retry %d)", url, e, attempt + 1)
                    await asyncio.sleep(1)
            raise RuntimeError(f"Failed to fetch {url}")

    def close(self):
        if self._browser:
            self._browser.stop()
            self._browser = None


_fetcher = BrowserFetcher()


async def init_browser():
    """Initialize browser. Call before starting workers."""
    await _fetcher.init()


async def fetch(session, url: str, max_retries: int = 3, **kwargs) -> str:
    """Fetch a URL through the browser.

    The session param is kept for API compatibility but not used.
    """
    return await _fetcher.fetch(url, max_retries=max_retries)


def close_browser():
    _fetcher.close()
