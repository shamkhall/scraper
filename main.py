import asyncio
import sys
import aiohttp
from config import Config
from coordinator import Coordinator
from worker import Worker, Stats
from db import MongoDB
from http_client import init_browser, close_browser
from logger import log, setup_logger


async def run(cfg: Config):
    db = MongoDB(cfg)
    existing = await db.count_listings()
    log.info("MongoDB: %d existing listings in '%s'", existing, cfg.MONGO_DB)

    # Browser-based fetching is sequential — use 1 worker
    cfg.MAX_WORKERS = 1
    log.info("Using 1 worker (browser-based sequential fetching)")

    queue = asyncio.Queue(maxsize=cfg.QUEUE_MAXSIZE_MULTIPLIER)
    stats = Stats()

    await init_browser()

    async with aiohttp.ClientSession() as session:
        coordinator = Coordinator(cfg, queue, session, db, stats)

        workers = [
            Worker(0, queue, session, db, stats, cfg)
        ]

        await asyncio.gather(
            coordinator.run(),
            *[w.run() for w in workers],
        )

    stats.summary()

    final_count = await db.count_listings()
    log.info("MongoDB now has %d listings", final_count)
    db.close()
    close_browser()


def main():
    cfg = Config()
    setup_logger(level=cfg.LOG_LEVEL)

    log.info("Starting scraper (browser mode)")
    asyncio.run(run(cfg))


if __name__ == "__main__":
    main()
