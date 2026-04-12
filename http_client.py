import asyncio
import aiohttp
import nodriver as uc
from logger import log

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def get_headers() -> dict:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "az,en;q=0.9",
    }


class CloudflareSolver:
    """Solves Cloudflare challenges via nodriver and provides cookies for aiohttp."""

    def __init__(self):
        self._cookies: dict[str, str] = {}
        self._lock = asyncio.Lock()

    async def get_cookies(self, force_refresh: bool = False) -> dict[str, str]:
        """Return valid Cloudflare cookies. Solves challenge if needed."""
        async with self._lock:
            if self._cookies and not force_refresh:
                return self._cookies
            self._cookies = await self._solve()
            return self._cookies

    async def _solve(self) -> dict[str, str]:
        """Open undetected Chrome, solve the Cloudflare challenge, extract cookies."""
        log.info("Solving Cloudflare challenge via nodriver...")
        browser = await uc.start()
        page = await browser.get("https://turbo.az/autos")

        # Wait for challenge to resolve
        solved = False
        for i in range(60):
            await page.sleep(1)
            try:
                title = await page.evaluate("document.title")
                if "moment" not in title.lower() and "just" not in title.lower():
                    solved = True
                    break
            except Exception:
                continue

        if not solved:
            browser.stop()
            raise RuntimeError("Cloudflare challenge not solved after 60s")

        log.info("Cloudflare challenge solved!")

        # Extract cookies
        try:
            all_cookies = await browser.cookies.get_all()
            log.info("Raw cookies: %d total", len(all_cookies))
            cookies = {}
            for c in all_cookies:
                domain = getattr(c, "domain", "")
                name = getattr(c, "name", "")
                value = getattr(c, "value", "")
                if "turbo" in domain:
                    cookies[name] = value
            log.info("Got %d turbo.az cookies: %s", len(cookies), list(cookies.keys()))
        except Exception as e:
            log.error("Failed to extract cookies: %s", e)
            cookies = {}
        finally:
            try:
                browser.stop()
            except Exception:
                pass

        if not cookies:
            raise RuntimeError("No cookies extracted from browser")

        return cookies


# Global solver instance
_solver = CloudflareSolver()


async def fetch(
    session: aiohttp.ClientSession,
    url: str,
    max_retries: int = 3,
    backoff: float = 1.5,
    timeout: int = 15,
) -> str:
    """Fetch a URL with retries and exponential backoff.

    On 403, refreshes Cloudflare cookies via nodriver and retries.
    """
    cookies = await _solver.get_cookies()

    for attempt in range(max_retries):
        try:
            async with session.get(
                url,
                headers=get_headers(),
                cookies=cookies,
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as resp:
                if resp.status == 429:
                    wait = (2 ** attempt) * 2
                    log.warning("429 on %s — waiting %ds", url, wait)
                    await asyncio.sleep(wait)
                    continue
                if resp.status == 403:
                    log.warning("403 on %s — refreshing cookies (attempt %d/%d)", url, attempt + 1, max_retries)
                    cookies = await _solver.get_cookies(force_refresh=True)
                    continue
                resp.raise_for_status()
                return await resp.text(encoding="utf-8")
        except (aiohttp.ClientError, asyncio.TimeoutError):
            if attempt == max_retries - 1:
                raise
            await asyncio.sleep(backoff ** (attempt + 1))
    raise aiohttp.ClientError(f"Failed to fetch {url} after {max_retries} retries")
