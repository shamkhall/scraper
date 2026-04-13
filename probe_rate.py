"""Probe turbo.az rate limit by ramping up request rate until 403.

Strategy:
- Start at 1 req/s, ramp up exponentially
- Every 30s increase the rate
- When we hit 403, record the threshold and back off
- Respects Cloudflare — waits for cooldowns, stops if bans persist
"""
import asyncio
import sys
import time
import aiohttp
from http_client import get_headers
from logger import log, setup_logger


TEST_URL = "https://turbo.az/autos?page=1"


async def make_request(session, attempt_num: int) -> tuple[int, float]:
    """Returns (status_code, elapsed_seconds)."""
    start = time.monotonic()
    try:
        async with session.get(
            TEST_URL,
            headers=get_headers(),
            timeout=aiohttp.ClientTimeout(total=10),
        ) as resp:
            await resp.read()
            return resp.status, time.monotonic() - start
    except asyncio.TimeoutError:
        return -1, time.monotonic() - start
    except Exception:
        return -2, time.monotonic() - start


async def probe_rate(rate_per_sec: float, duration_sec: int, session) -> dict:
    """Make requests at given rate for duration. Returns stats."""
    interval = 1.0 / rate_per_sec
    total = 0
    ok = 0
    blocked_403 = 0
    rate_limited_429 = 0
    errors = 0
    first_block_at = None

    end_time = time.monotonic() + duration_sec

    while time.monotonic() < end_time:
        status, elapsed = await make_request(session, total)
        total += 1

        if status == 200:
            ok += 1
        elif status == 403:
            blocked_403 += 1
            if first_block_at is None:
                first_block_at = total
        elif status == 429:
            rate_limited_429 += 1
        else:
            errors += 1

        # Pacing
        await asyncio.sleep(max(0, interval - elapsed))

        # Early exit if we're consistently blocked
        if blocked_403 > 5 and blocked_403 / total > 0.5:
            log.warning("Consistent 403s — aborting this tier early")
            break

    return {
        "rate": rate_per_sec,
        "duration": duration_sec,
        "total": total,
        "ok": ok,
        "blocked_403": blocked_403,
        "rate_limited_429": rate_limited_429,
        "errors": errors,
        "first_block_at": first_block_at,
    }


async def main():
    setup_logger()

    # Ramp tiers: (rate_per_sec, duration_sec)
    tiers = [
        (1.0, 30),
        (2.0, 30),
        (5.0, 30),
        (10.0, 30),
        (15.0, 30),
        (20.0, 30),
        (30.0, 30),
        (50.0, 30),
    ]

    log.info("=" * 70)
    log.info("TURBO.AZ RATE LIMIT PROBE")
    log.info("=" * 70)

    connector = aiohttp.TCPConnector(limit=100)
    async with aiohttp.ClientSession(connector=connector) as session:
        for rate, duration in tiers:
            log.info("Testing %.1f req/s for %ds...", rate, duration)
            stats = await probe_rate(rate, duration, session)

            log.info(
                "  RESULT: total=%d ok=%d 403=%d 429=%d err=%d first_block=%s",
                stats["total"], stats["ok"], stats["blocked_403"],
                stats["rate_limited_429"], stats["errors"], stats["first_block_at"],
            )

            # If we got any 403s at this rate, we found the limit
            if stats["blocked_403"] > 0:
                log.warning("=" * 70)
                log.warning("LIMIT FOUND at %.1f req/s", rate)
                log.warning(
                    "  First 403 after %s requests (out of %d total)",
                    stats["first_block_at"], stats["total"],
                )
                log.warning("=" * 70)
                log.info("Cooling down 60s before exit...")
                await asyncio.sleep(60)
                break

            # Short cooldown between tiers
            log.info("Cooldown 10s...")
            await asyncio.sleep(10)
        else:
            log.info("=" * 70)
            log.info("No 403s observed up to %.1f req/s — limit is higher", tiers[-1][0])
            log.info("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())
