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

    Auto-restarts the browser on Cloudflare re-challenges, timeouts, and QUIC errors.
    """

    def __init__(self):
        self._browser = None
        self._page = None
        self._lock = asyncio.Lock()
        self._consecutive_fails = 0
        self._max_consecutive_before_restart = 3

    async def _start_browser(self):
        """Start browser and solve Cloudflare challenge."""
        if self._browser:
            try:
                self._browser.stop()
            except Exception:
                pass
            await asyncio.sleep(2)

        log.info("Starting undetected Chrome...")
        self._browser = await uc.start(
            browser_args=[
                "--disable-features=OptimizationGuideModelDownloading",
                "--disable-quic",  # Prevents ERR_QUIC_PROTOCOL_ERROR
            ]
        )
        self._page = await self._browser.get("https://turbo.az/autos")

        log.info("Waiting for Cloudflare challenge...")
        for i in range(60):
            await self._page.sleep(1)
            try:
                title = await self._page.evaluate("document.title")
                if "moment" not in title.lower() and "just" not in title.lower():
                    log.info("Cloudflare solved after %ds", i)
                    self._consecutive_fails = 0
                    return
            except Exception:
                continue
        raise RuntimeError("Cloudflare challenge not solved after 60s")

    async def init(self):
        await self._start_browser()

    async def _maybe_restart(self, reason: str) -> bool:
        """Restart browser if too many consecutive failures. Returns True if restarted."""
        self._consecutive_fails += 1
        if self._consecutive_fails >= self._max_consecutive_before_restart:
            log.info("%s (consecutive: %d) — restarting browser...", reason, self._consecutive_fails)
            await self._start_browser()
            return True
        return False

    async def fetch(self, url: str, max_retries: int = 5) -> str:
        """Fetch with up to 5 retries. Browser restarts don't count as wasted retries."""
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
                        restarted = await self._maybe_restart("Navigation timeout")
                        if not restarted:
                            log.warning("Timeout for %s (attempt %d/%d)", url, attempt + 1, max_retries)
                        continue

                    # Wait for real content
                    for _ in range(15):
                        await self._page.sleep(0.2)
                        content = await self._page.get_content()
                        if len(content) > 3000 and not _is_cloudflare_page(content):
                            await counter.record()
                            self._consecutive_fails = 0
                            return content

                    # Final check
                    content = await self._page.get_content()
                    if len(content) > 3000 and not _is_cloudflare_page(content):
                        await counter.record()
                        self._consecutive_fails = 0
                        return content

                    # Cloudflare page?
                    if _is_cloudflare_page(content):
                        await self._maybe_restart("Cloudflare re-challenge")
                        continue
                    else:
                        log.warning("Short response for %s (%d chars), attempt %d/%d", url, len(content), attempt + 1, max_retries)

                except RuntimeError as e:
                    if "Cloudflare challenge not solved" in str(e):
                        raise
                    log.warning("Error for %s: %s (attempt %d/%d)", url, e, attempt + 1, max_retries)
                    await self._maybe_restart("Runtime error")
                except Exception as e:
                    log.warning("Error for %s: %s (attempt %d/%d)", url, e, attempt + 1, max_retries)
                    restarted = await self._maybe_restart(f"Exception: {type(e).__name__}")
                    if not restarted:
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
    # Browser gets 5 retries regardless of caller's max_retries
    return await _fetcher.fetch(url, max_retries=5)


def close_browser():
    _fetcher.close()
