import asyncio
import sys
import aiohttp
from config import Config
from coordinator import Coordinator
from worker import Worker, Stats
from db import MongoDB
from http_client import init_rate_limiter
from logger import log, setup_logger


async def run(cfg: Config):
    db = MongoDB(cfg)
    existing = await db.count_listings()
    log.info("MongoDB: %d existing listings in '%s'", existing, cfg.MONGO_DB)

    queue = asyncio.Queue(maxsize=cfg.MAX_WORKERS * cfg.QUEUE_MAXSIZE_MULTIPLIER)
    stats = Stats()

    init_rate_limiter(cfg.RATE_LIMIT_RPS)

    connector = aiohttp.TCPConnector(
        limit=cfg.MAX_WORKERS + cfg.PAGE_BATCH_SIZE,
        ttl_dns_cache=300,
        force_close=False,
        enable_cleanup_closed=True,
    )

    try:
        async with aiohttp.ClientSession(connector=connector) as session:
            coordinator = Coordinator(cfg, queue, session, db, stats)
            workers = [
                Worker(i, queue, session, db, stats, cfg)
                for i in range(cfg.MAX_WORKERS)
            ]

            await asyncio.gather(
                coordinator.run(),
                *[w.run() for w in workers],
            )

        stats.summary()
    finally:
        final_count = await db.count_listings()
        log.info("MongoDB now has %d listings", final_count)
        db.close()


def main():
    cfg = Config()
    setup_logger(level=cfg.LOG_LEVEL)

    if "--workers" in sys.argv:
        idx = sys.argv.index("--workers")
        cfg.MAX_WORKERS = int(sys.argv[idx + 1])
        log.info("Overriding workers to %d", cfg.MAX_WORKERS)

    log.info("Starting scraper: %d workers, %.1f req/s, batch size %d",
             cfg.MAX_WORKERS, cfg.RATE_LIMIT_RPS, cfg.PAGE_BATCH_SIZE)
    asyncio.run(run(cfg))


if __name__ == "__main__":
    main()
