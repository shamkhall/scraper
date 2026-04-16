import asyncio
import time
import nodriver as uc
from logger import log

CLOUDFLARE_MARKERS = ["Just a moment", "Checking your browser", "Verifying you are human"]


def _is_cloudflare_page(content: str) -> bool:
    snippet = content[:1000]
    return any(marker in snippet for marker in CLOUDFLARE_MARKERS)


class RequestCounter:
    """Tracks HTTP requests and logs the rate every 15s."""

    def __init__(self):
        self.total = 0
        self._start = time.monotonic()
        self._last_log = self._start
        self._last_total = 0

    async def record(self):
        self.total += 1
        now = time.monotonic()
        if now - self._last_log >= 15:
            window = now - self._last_log
            window_count = self.total - self._last_total
            rate = window_count / window
            avg_rate = self.total / (now - self._start)
            log.info(
                "HTTP: %d reqs total | %.1f req/s (last 15s) | %.1f req/s (avg)",
                self.total, rate, avg_rate,
            )
            self._last_log = now
            self._last_total = self.total


counter = RequestCounter()


class BrowserFetcher:
    """Uses nodriver (undetected Chrome) to fetch pages through Cloudflare.

    Auto-restarts the browser if Cloudflare re-challenges mid-scrape.
    """

    def __init__(self):
        self._browser = None
        self._page = None
        self._lock = asyncio.Lock()
        self._consecutive_cf_fails = 0

    async def _start_browser(self):
        """Start browser and solve Cloudflare challenge."""
        # Close existing browser if any
        if self._browser:
            try:
                self._browser.stop()
            except Exception:
                pass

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
                    self._consecutive_cf_fails = 0
                    return
            except Exception:
                continue
        raise RuntimeError("Cloudflare challenge not solved after 60s")

    async def init(self):
        await self._start_browser()

    async def fetch(self, url: str, max_retries: int = 3) -> str:
        async with self._lock:
            for attempt in range(max_retries):
                try:
                    # Navigate
                    try:
                        await asyncio.wait_for(
                            self._page.get(url, new_tab=False),
                            timeout=20,
                        )
                    except asyncio.TimeoutError:
                        self._consecutive_cf_fails += 1
                        log.warning(
                            "Navigation timeout for %s (consecutive fails: %d, attempt %d/%d)",
                            url, self._consecutive_cf_fails, attempt + 1, max_retries,
                        )
                        # After 3 consecutive failures, restart browser
                        if self._consecutive_cf_fails >= 3:
                            log.info("Too many consecutive timeouts — restarting browser...")
                            await self._start_browser()
                            continue
                        if attempt == max_retries - 1:
                            raise
                        await asyncio.sleep(2)
                        continue

                    # Wait for real content
                    for _ in range(15):
                        await self._page.sleep(0.2)
                        content = await self._page.get_content()
                        if len(content) > 3000 and not _is_cloudflare_page(content):
                            await counter.record()
                            self._consecutive_cf_fails = 0
                            return content

                    # Final check
                    content = await self._page.get_content()
                    if len(content) > 3000 and not _is_cloudflare_page(content):
                        await counter.record()
                        self._consecutive_cf_fails = 0
                        return content

                    # If we're here, the page is either too small or Cloudflare
                    if _is_cloudflare_page(content):
                        self._consecutive_cf_fails += 1
                        log.warning(
                            "Cloudflare re-challenge detected (consecutive: %d), attempt %d/%d",
                            self._consecutive_cf_fails, attempt + 1, max_retries,
                        )
                        # Restart browser to re-solve
                        log.info("Restarting browser to re-solve Cloudflare...")
                        await self._start_browser()
                        continue
                    else:
                        log.warning("Short/bad response for %s (%d chars), retry %d", url, len(content), attempt + 1)

                except asyncio.TimeoutError:
                    raise
                except RuntimeError as e:
                    if "Cloudflare" in str(e):
                        raise
                    if attempt == max_retries - 1:
                        raise
                    log.warning("Fetch error for %s: %s (retry %d)", url, e, attempt + 1)
                    await asyncio.sleep(2)
                except Exception as e:
                    if attempt == max_retries - 1:
                        raise
                    log.warning("Fetch error for %s: %s (retry %d)", url, e, attempt + 1)
                    await asyncio.sleep(2)

            raise RuntimeError(f"Failed to fetch {url} after {max_retries} retries")

    def close(self):
        if self._browser:
            try:
                self._browser.stop()
            except Exception:
                pass
            self._browser = None


_fetcher = BrowserFetcher()


async def init_browser():
    await _fetcher.init()


async def fetch(session, url: str, max_retries: int = 3, **kwargs) -> str:
    return await _fetcher.fetch(url, max_retries=max_retries)


def close_browser():
    _fetcher.close()
