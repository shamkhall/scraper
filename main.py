import asyncio
import sys
import aiohttp
from config import Config
from coordinator import Coordinator
from worker import Worker, Stats
from db import MongoDB


async def run(cfg: Config):
    db = MongoDB(cfg)
    existing = await db.count_listings()
    print(f"[Main] MongoDB: {existing} existing listings in '{cfg.MONGO_DB}'")

    queue = asyncio.Queue(maxsize=cfg.MAX_WORKERS * cfg.QUEUE_MAXSIZE_MULTIPLIER)
    stats = Stats()

    connector = aiohttp.TCPConnector(
        limit=cfg.MAX_WORKERS + cfg.PAGE_BATCH_SIZE,
        ttl_dns_cache=300,
        force_close=False,
        enable_cleanup_closed=True,
    )

    async with aiohttp.ClientSession(connector=connector) as session:
        coordinator = Coordinator(cfg, queue, session, db, stats)

        # Run coordinator and workers concurrently
        workers = [
            Worker(i, queue, session, db, stats, cfg)
            for i in range(cfg.MAX_WORKERS)
        ]

        await asyncio.gather(
            coordinator.run(),
            *[w.run() for w in workers],
        )

    stats.summary()

    final_count = await db.count_listings()
    print(f"[Main] MongoDB now has {final_count} listings")
    db.close()


def main():
    cfg = Config()

    # Allow overriding workers from CLI: python main.py --workers 5
    if "--workers" in sys.argv:
        idx = sys.argv.index("--workers")
        cfg.MAX_WORKERS = int(sys.argv[idx + 1])
        print(f"[Main] Overriding workers to {cfg.MAX_WORKERS}")

    print(f"[Main] Starting scraper: {cfg.MAX_WORKERS} workers, batch size {cfg.PAGE_BATCH_SIZE}")
    asyncio.run(run(cfg))


if __name__ == "__main__":
    main()
