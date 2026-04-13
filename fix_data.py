"""One-off script to fix broken records and backfill VIN field.

Rescrapes:
  1. The 100 listings where make is null (scraped before Cloudflare was stable)
  2. All listings to populate VIN (parser bug — now fixed)

Uses the browser fetcher to get through Cloudflare.
"""
import asyncio
import sys
import aiohttp
from config import Config
from db import MongoDB
from http_client import init_browser, close_browser, fetch
from logger import log, setup_logger
from parser import parse_car_detail


async def rescrape_urls(urls: list[str], db: MongoDB, session):
    """Rescrape a list of URLs and upsert results."""
    success = 0
    failed = 0
    for i, url in enumerate(urls):
        try:
            html = await fetch(session, url)
            car = parse_car_detail(html, url)
            doc = car.to_mongo_doc()
            await db.upsert_listing(doc)
            success += 1
            if (i + 1) % 50 == 0:
                log.info("Progress: %d/%d (success=%d failed=%d)", i + 1, len(urls), success, failed)
        except Exception as e:
            log.warning("Failed %s: %s", url, e)
            failed += 1
    log.info("Done. Success: %d, Failed: %d", success, failed)


async def main():
    cfg = Config()
    setup_logger(level=cfg.LOG_LEVEL)

    db = MongoDB(cfg)

    mode = sys.argv[1] if len(sys.argv) > 1 else "help"

    if mode == "broken":
        # Find listings with null make (broken records)
        cursor = db.listings.find({"make": None}, projection={"_id": 1, "url": 1})
        urls = [doc["url"] async for doc in cursor]
        log.info("Found %d broken records to rescrape", len(urls))
    elif mode == "vin":
        # Find listings without VIN (for backfill)
        cursor = db.listings.find({"vin": None, "make": {"$ne": None}}, projection={"_id": 1, "url": 1})
        urls = [doc["url"] async for doc in cursor]
        log.info("Found %d records without VIN to backfill", len(urls))
    elif mode == "help":
        print("Usage:")
        print("  python fix_data.py broken   # rescrape 100 broken records")
        print("  python fix_data.py vin      # backfill VIN field on all records")
        db.close()
        return
    else:
        log.error("Unknown mode: %s", mode)
        db.close()
        return

    if not urls:
        log.info("Nothing to do")
        db.close()
        return

    await init_browser()
    try:
        async with aiohttp.ClientSession() as session:
            await rescrape_urls(urls, db, session)
    finally:
        db.close()
        close_browser()


if __name__ == "__main__":
    asyncio.run(main())
