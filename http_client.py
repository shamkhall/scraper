import asyncio
import nodriver as uc
from logger import log


class BrowserPool:
    """Manages a nodriver browser instance for fetching pages through Cloudflare."""

    def __init__(self):
        self._browser = None
        self._lock = asyncio.Lock()

    async def _ensure_browser(self):
        if self._browser is None:
            log.info("Starting undetected Chrome browser...")
            self._browser = await uc.start()
            # Solve Cloudflare challenge on first page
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

    async def fetch(self, url: str, max_retries: int = 3, **kwargs) -> str:
        """Fetch a URL using the browser. Thread-safe via lock."""
        async with self._lock:
            await self._ensure_browser()
            for attempt in range(max_retries):
                try:
                    page = await self._browser.get(url)
                    await page.sleep(0.5)
                    content = await page.get_content()
                    if len(content) < 1000:
                        # Might be a challenge page, wait longer
                        await page.sleep(3)
                        content = await page.get_content()
                    return content
                except Exception as e:
                    if attempt == max_retries - 1:
                        raise
                    log.warning("Fetch attempt %d failed for %s: %s", attempt + 1, url, e)
                    await asyncio.sleep(2)
        raise RuntimeError(f"Failed to fetch {url} after {max_retries} retries")

    def close(self):
        if self._browser:
            self._browser.stop()
            self._browser = None


_pool = BrowserPool()


async def fetch(session, url: str, max_retries: int = 3, **kwargs) -> str:
    """Fetch a URL through the undetected browser.

    The session parameter is kept for API compatibility but not used.
    """
    return await _pool.fetch(url, max_retries=max_retries)


def close_browser():
    _pool.close()
