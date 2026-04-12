import asyncio
import nodriver as uc
from logger import log

CLOUDFLARE_MARKERS = ["Just a moment", "Checking your browser", "Verifying you are human"]


def _is_cloudflare_page(content: str) -> bool:
    """Check if content looks like a Cloudflare challenge page."""
    snippet = content[:1000]
    return any(marker in snippet for marker in CLOUDFLARE_MARKERS)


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
                    # Navigate with timeout
                    try:
                        await asyncio.wait_for(
                            self._page.get(url, new_tab=False),
                            timeout=20,
                        )
                    except asyncio.TimeoutError:
                        log.warning("Navigation timeout for %s (attempt %d)", url, attempt + 1)
                        if attempt == max_retries - 1:
                            raise
                        await asyncio.sleep(2)
                        continue

                    # Wait for real content
                    for _ in range(15):
                        await self._page.sleep(0.2)
                        content = await self._page.get_content()
                        if len(content) > 3000 and not _is_cloudflare_page(content):
                            return content

                    # Final check with Cloudflare validation
                    content = await self._page.get_content()
                    if len(content) > 3000 and not _is_cloudflare_page(content):
                        return content

                    log.warning("Bad response for %s (%d chars, cf=%s), retry %d",
                                url, len(content), _is_cloudflare_page(content), attempt + 1)
                except asyncio.TimeoutError:
                    raise
                except Exception as e:
                    if attempt == max_retries - 1:
                        raise
                    log.warning("Fetch error for %s: %s (retry %d)", url, e, attempt + 1)
                    await asyncio.sleep(2)
            raise RuntimeError(f"Failed to fetch {url}")

    def close(self):
        if self._browser:
            try:
                self._browser.stop()
            except Exception:
                pass
            self._browser = None


_fetcher = BrowserFetcher()


async def init_browser():
    """Initialize browser. Call before starting workers."""
    await _fetcher.init()


async def fetch(session, url: str, max_retries: int = 3, **kwargs) -> str:
    """Fetch a URL through the browser."""
    return await _fetcher.fetch(url, max_retries=max_retries)


def close_browser():
    _fetcher.close()
