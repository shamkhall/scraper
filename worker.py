import asyncio
import time
import aiohttp
from config import Config
from db import MongoDB
from http_client import fetch
from parser import parse_car_detail


class Stats:
    """Shared progress counter across all workers."""

    def __init__(self, total_expected: int = 0):
        self.scraped = 0
        self.failed = 0
        self.total_expected = total_expected
        self._lock = asyncio.Lock()
        self._start_time = time.monotonic()
        self._last_log_time = 0.0
        self.failed_urls: list[str] = []

    async def record_success(self):
        async with self._lock:
            self.scraped += 1
            await self._maybe_log()

    async def record_failure(self, url: str, error: str):
        async with self._lock:
            self.failed += 1
            self.failed_urls.append(url)
            print(f"[Worker] FAILED {url}: {error}")
            await self._maybe_log()

    async def _maybe_log(self):
        now = time.monotonic()
        if now - self._last_log_time < 15:
            return
        self._last_log_time = now
        elapsed = now - self._start_time
        rate = self.scraped / (elapsed / 60) if elapsed > 0 else 0
        total = self.scraped + self.failed
        pct = (total / self.total_expected * 100) if self.total_expected > 0 else 0
        print(
            f"[Progress] {total}/{self.total_expected} ({pct:.1f}%) | "
            f"{rate:.0f}/min | Failed: {self.failed}"
        )

    def summary(self):
        elapsed = time.monotonic() - self._start_time
        mins = elapsed / 60
        print(f"\n{'=' * 50}")
        print(f"Scraping complete!")
        print(f"  Scraped: {self.scraped}")
        print(f"  Failed:  {self.failed}")
        print(f"  Time:    {mins:.1f} minutes")
        if self.scraped > 0:
            print(f"  Rate:    {self.scraped / mins:.0f}/min")
        if self.failed_urls:
            print(f"\nFailed URLs:")
            for url in self.failed_urls:
                print(f"  {url}")
        print(f"{'=' * 50}")


class Worker:
    """Consumes detail page URLs from the queue, scrapes, and stores in MongoDB."""

    def __init__(
        self,
        worker_id: int,
        queue: asyncio.Queue,
        session: aiohttp.ClientSession,
        db: MongoDB,
        stats: Stats,
        cfg: Config,
    ):
        self.id = worker_id
        self.queue = queue
        self.session = session
        self.db = db
        self.stats = stats
        self.cfg = cfg

    async def run(self):
        while True:
            url = await self.queue.get()
            if url is None:
                self.queue.task_done()
                break

            try:
                html = await fetch(
                    self.session,
                    url,
                    max_retries=self.cfg.MAX_RETRIES,
                    backoff=self.cfg.RETRY_BACKOFF,
                    timeout=self.cfg.REQUEST_TIMEOUT,
                )
                car = parse_car_detail(html, url)
                doc = car.to_mongo_doc()
                await self.db.upsert_listing(doc)
                await self.stats.record_success()
            except Exception as e:
                await self.stats.record_failure(url, str(e))
            finally:
                self.queue.task_done()
