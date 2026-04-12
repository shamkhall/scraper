import asyncio
import os
import aiohttp
from dotenv import load_dotenv
from logger import log

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def get_headers() -> dict:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "az,en;q=0.9",
    }


def load_cookies() -> dict[str, str]:
    """Load Cloudflare cookies from .env file."""
    load_dotenv(override=True)
    cf = os.getenv("CF_CLEARANCE", "")
    if not cf:
        raise RuntimeError(
            "CF_CLEARANCE not set in .env. To get it:\n"
            "  1. Open turbo.az in Chrome\n"
            "  2. Press F12 > Application > Cookies > turbo.az\n"
            "  3. Copy the 'cf_clearance' cookie value\n"
            "  4. Add to .env: CF_CLEARANCE=<paste value here>"
        )
    cookies = {"cf_clearance": cf}
    log.info("Loaded cf_clearance cookie from .env")
    return cookies


_cookies: dict[str, str] = {}


async def init_cookies():
    """Load and verify Cloudflare cookies."""
    global _cookies
    _cookies = load_cookies()

    async with aiohttp.ClientSession() as session:
        async with session.get(
            "https://turbo.az/autos?page=1",
            headers=get_headers(),
            cookies=_cookies,
            timeout=aiohttp.ClientTimeout(total=15),
        ) as resp:
            if resp.status == 200:
                text = await resp.text()
                if len(text) > 10000:
                    log.info("Cookie verified — turbo.az returns 200 OK")
                    return
            raise RuntimeError(
                f"Cookie invalid (status {resp.status}). Get a fresh cf_clearance from Chrome DevTools."
            )


async def fetch(
    session: aiohttp.ClientSession,
    url: str,
    max_retries: int = 3,
    backoff: float = 1.5,
    timeout: int = 15,
) -> str:
    """Fetch a URL with Cloudflare cookies."""
    for attempt in range(max_retries):
        try:
            async with session.get(
                url,
                headers=get_headers(),
                cookies=_cookies,
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as resp:
                if resp.status == 429:
                    wait = (2 ** attempt) * 2
                    log.warning("429 on %s — waiting %ds", url, wait)
                    await asyncio.sleep(wait)
                    continue
                if resp.status == 403:
                    wait = 30 * (attempt + 1)
                    log.warning("403 — cookie may be expired. Cooldown %ds (attempt %d/%d)", wait, attempt + 1, max_retries)
                    await asyncio.sleep(wait)
                    continue
                resp.raise_for_status()
                return await resp.text(encoding="utf-8")
        except (aiohttp.ClientError, asyncio.TimeoutError):
            if attempt == max_retries - 1:
                raise
            await asyncio.sleep(backoff ** (attempt + 1))
    raise aiohttp.ClientError(f"Failed to fetch {url} after {max_retries} retries")
