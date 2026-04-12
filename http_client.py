import asyncio
import aiohttp
from logger import log

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36"


def get_headers() -> dict:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "az,en;q=0.9",
    }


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
