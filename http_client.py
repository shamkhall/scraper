import asyncio
import shutil
import tempfile
import aiohttp
import browser_cookie3
from logger import log

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def get_headers() -> dict:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "az,en;q=0.9",
    }


def load_chrome_cookies() -> dict[str, str]:
    """Read turbo.az cookies from Chrome's cookie store.

    Copies the cookie file first so Chrome can stay open.
    """
    import os
    cookie_path = os.path.expandvars(
        r"%LOCALAPPDATA%\Google\Chrome\User Data\Default\Cookies"
    )

    # Copy cookie file to temp so Chrome doesn't lock us out
    tmp = None
    try:
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
        tmp.close()
        shutil.copy2(cookie_path, tmp.name)
        cj = browser_cookie3.chrome(domain_name=".turbo.az", cookie_file=tmp.name)
        cookies = {c.name: c.value for c in cj}
        log.info("Loaded %d cookies from Chrome: %s", len(cookies), list(cookies.keys()))
        return cookies
    except Exception as e:
        log.error("Failed to read Chrome cookies: %s", e)
        raise RuntimeError(
            "Could not read Chrome cookies. Make sure:\n"
            "  1. You have visited turbo.az in Chrome recently\n"
            "  2. The page loaded fully (not stuck on 'Just a moment')"
        ) from e
    finally:
        if tmp:
            try:
                os.unlink(tmp.name)
            except OSError:
                pass


_cookies: dict[str, str] = {}


async def init_cookies():
    """Load cookies from Chrome. Call before starting workers."""
    global _cookies
    _cookies = load_chrome_cookies()

    # Verify they work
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
                    log.info("Cookies verified — turbo.az returns 200 OK")
                    return
            log.error("Cookies invalid — got status %d", resp.status)
            raise RuntimeError(
                "Chrome cookies didn't work. Open turbo.az in Chrome, "
                "make sure the page loads fully, then try again."
            )


async def refresh_cookies():
    """Re-read cookies from Chrome (e.g., after a 403)."""
    global _cookies
    log.info("Refreshing cookies from Chrome...")
    _cookies = load_chrome_cookies()


async def fetch(
    session: aiohttp.ClientSession,
    url: str,
    max_retries: int = 3,
    backoff: float = 1.5,
    timeout: int = 15,
) -> str:
    """Fetch a URL using Chrome's cookies.

    On 403, refreshes cookies from Chrome and retries.
    """
    global _cookies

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
                    log.warning("403 — refreshing Chrome cookies (attempt %d/%d)", attempt + 1, max_retries)
                    await refresh_cookies()
                    continue
                resp.raise_for_status()
                return await resp.text(encoding="utf-8")
        except (aiohttp.ClientError, asyncio.TimeoutError):
            if attempt == max_retries - 1:
                raise
            await asyncio.sleep(backoff ** (attempt + 1))
    raise aiohttp.ClientError(f"Failed to fetch {url} after {max_retries} retries")
