import asyncio
import random
import time
import aiohttp
from logger import log

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:134.0) Gecko/20100101 Firefox/134.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
]


def get_headers() -> dict:
    return {
        "User-Agent": random.choice(USER_AGENTS),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "az,en;q=0.9",
    }


class RequestCounter:
    """Tracks HTTP requests sent to turbo.az and logs the rate every 15s."""

    def __init__(self):
        self.total = 0
        self.blocked_403 = 0
        self.rate_limited_429 = 0
        self._start = time.monotonic()
        self._last_log = self._start
        self._last_total = 0
        self._lock = asyncio.Lock()

    async def record(self, status: int):
        async with self._lock:
            self.total += 1
            if status == 403:
                self.blocked_403 += 1
            elif status == 429:
                self.rate_limited_429 += 1

            now = time.monotonic()
            if now - self._last_log >= 15:
                window = now - self._last_log
                window_count = self.total - self._last_total
                rate = window_count / window
                avg_rate = self.total / (now - self._start)
                log.info(
                    "HTTP: %d reqs total | %.1f req/s (last 15s) | %.1f req/s (avg) | 403=%d 429=%d",
                    self.total, rate, avg_rate, self.blocked_403, self.rate_limited_429,
                )
                self._last_log = now
                self._last_total = self.total


counter = RequestCounter()


async def fetch(
    session: aiohttp.ClientSession,
    url: str,
    max_retries: int = 3,
    backoff: float = 1.5,
    timeout: int = 15,
) -> str:
    """Fetch a URL with retries and exponential backoff."""
    for attempt in range(max_retries):
        try:
            async with session.get(
                url,
                headers=get_headers(),
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as resp:
                await counter.record(resp.status)
                if resp.status == 429:
                    wait = (2 ** attempt) * 2
                    log.warning("429 on %s — waiting %ds", url, wait)
                    await asyncio.sleep(wait)
                    continue
                if resp.status == 403:
                    wait = 30 * (attempt + 1)
                    log.warning("403 — Cloudflare cooldown %ds (attempt %d/%d)", wait, attempt + 1, max_retries)
                    await asyncio.sleep(wait)
                    continue
                resp.raise_for_status()
                return await resp.text(encoding="utf-8")
        except (aiohttp.ClientError, asyncio.TimeoutError):
            if attempt == max_retries - 1:
                raise
            await asyncio.sleep(backoff ** (attempt + 1))
    raise aiohttp.ClientError(f"Failed to fetch {url} after {max_retries} retries")
