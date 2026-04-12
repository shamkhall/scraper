import asyncio
import random
import aiohttp
from playwright.async_api import async_playwright
from logger import log

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def get_headers() -> dict:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "az,en;q=0.9",
    }


class CloudflareSolver:
    """Solves Cloudflare challenges via Playwright and provides cookies for aiohttp."""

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
        """Open a real browser, solve the Cloudflare challenge, extract cookies."""
        log.info("Solving Cloudflare challenge via browser...")
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=False,
                args=["--disable-blink-features=AutomationControlled"],
            )
            context = await browser.new_context(
                user_agent=USER_AGENT,
                viewport={"width": 1920, "height": 1080},
            )
            page = await context.new_page()

            await page.goto("https://turbo.az/autos", wait_until="domcontentloaded", timeout=30000)

            # Wait for challenge to resolve — poll for real content
            for i in range(60):
                await page.wait_for_timeout(1000)
                title = await page.title()
                if "moment" not in title.lower():
                    break
            else:
                await browser.close()
                raise RuntimeError("Cloudflare challenge not solved after 60s — solve it manually in the browser window")

            log.info("Cloudflare challenge solved!")

            # Extract cookies
            raw_cookies = await context.cookies()
            cookies = {c["name"]: c["value"] for c in raw_cookies if "turbo.az" in c.get("domain", "")}
            log.info("Got %d cookies from browser", len(cookies))

            await browser.close()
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

    On 403, refreshes Cloudflare cookies via browser and retries.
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
                    log.warning("403 on %s — refreshing Cloudflare cookies (attempt %d/%d)", url, attempt + 1, max_retries)
                    cookies = await _solver.get_cookies(force_refresh=True)
                    continue
                resp.raise_for_status()
                return await resp.text(encoding="utf-8")
        except (aiohttp.ClientError, asyncio.TimeoutError):
            if attempt == max_retries - 1:
                raise
            await asyncio.sleep(backoff ** (attempt + 1))
    raise aiohttp.ClientError(f"Failed to fetch {url} after {max_retries} retries")
