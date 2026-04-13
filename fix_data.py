"""One-off script to fix broken records and backfill VIN field.

Rescrapes:
  1. The 100 listings where make is null (scraped before Cloudflare was stable)
  2. All listings to populate VIN (parser bug — now fixed)

Uses aiohttp with multiple workers for speed.
"""
import asyncio
import sys
import aiohttp
from config import Config
from db import MongoDB
from http_client import fetch
from logger import log, setup_logger
from parser import parse_car_detail


async def worker(worker_id: int, queue: asyncio.Queue, session, db: MongoDB, stats: dict):
    while True:
        url = await queue.get()
        if url is None:
            queue.task_done()
            break
        try:
            html = await fetch(session, url, max_retries=3)
            car = parse_car_detail(html, url)
            doc = car.to_mongo_doc()
            await db.upsert_listing(doc)
            stats["success"] += 1
        except Exception as e:
            log.warning("Failed %s: %s", url, e)
            stats["failed"] += 1
        finally:
            queue.task_done()

        if (stats["success"] + stats["failed"]) % 100 == 0:
            log.info("Progress: %d success, %d failed", stats["success"], stats["failed"])


async def main():
    cfg = Config()
    setup_logger(level=cfg.LOG_LEVEL)

    num_workers = cfg.MAX_WORKERS
    if "--workers" in sys.argv:
        idx = sys.argv.index("--workers")
        num_workers = int(sys.argv[idx + 1])

    mode = None
    for arg in sys.argv[1:]:
        if arg in ("broken", "vin"):
            mode = arg

    if not mode:
        print("Usage:")
        print("  python fix_data.py broken [--workers N]   # rescrape broken records (make=null)")
        print("  python fix_data.py vin [--workers N]      # backfill VIN on listings missing it")
        return

    db = MongoDB(cfg)

    if mode == "broken":
        cursor = db.listings.find({"make": None}, projection={"_id": 1, "url": 1})
    elif mode == "vin":
        cursor = db.listings.find({"vin": None, "make": {"$ne": None}}, projection={"_id": 1, "url": 1})

    urls = [doc["url"] async for doc in cursor]
    log.info("Found %d URLs to rescrape (mode=%s, workers=%d)", len(urls), mode, num_workers)

    if not urls:
        log.info("Nothing to do")
        db.close()
        return

    queue = asyncio.Queue(maxsize=num_workers * 4)
    stats = {"success": 0, "failed": 0}

    connector = aiohttp.TCPConnector(limit=num_workers + 5)
    try:
        async with aiohttp.ClientSession(connector=connector) as session:
            workers = [
                asyncio.create_task(worker(i, queue, session, db, stats))
                for i in range(num_workers)
            ]

            for url in urls:
                await queue.put(url)
            for _ in range(num_workers):
                await queue.put(None)

            await asyncio.gather(*workers)

        log.info("Done. Success: %d, Failed: %d", stats["success"], stats["failed"])
    finally:
        db.close()


if __name__ == "__main__":
    asyncio.run(main())
