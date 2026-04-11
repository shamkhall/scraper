import asyncio
import aiohttp
from config import Config
from db import MongoDB
from http_client import fetch
from parser import parse_total_pages, extract_listing_urls, extract_listing_id


class Coordinator:
    """Crawls listing pages and feeds detail URLs into the worker queue."""

    def __init__(
        self,
        cfg: Config,
        queue: asyncio.Queue,
        session: aiohttp.ClientSession,
        db: MongoDB,
        stats=None,
    ):
        self.cfg = cfg
        self.queue = queue
        self.session = session
        self.db = db
        self.stats = stats
        self.total_urls_queued = 0
        self.total_urls_skipped = 0

    async def run(self) -> int:
        """Crawl all listing pages. Returns total URLs queued.

        Pushes detail URLs into queue.
        Sends poison pills (None) when done to shut down workers.
        """
        total_pages = await self._get_total_pages()
        print(f"[Coordinator] Found {total_pages} listing pages")

        # Estimate total for progress tracking (~36 listings/page)
        if self.stats:
            self.stats.total_expected = total_pages * 36

        for batch_start in range(1, total_pages + 1, self.cfg.PAGE_BATCH_SIZE):
            batch_end = min(batch_start + self.cfg.PAGE_BATCH_SIZE, total_pages + 1)
            batch_pages = range(batch_start, batch_end)

            tasks = [
                fetch(
                    self.session,
                    f"{self.cfg.LISTING_URL}?page={page}",
                    max_retries=self.cfg.MAX_RETRIES,
                    timeout=self.cfg.REQUEST_TIMEOUT,
                )
                for page in batch_pages
            ]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            # Collect all URLs from this batch
            batch_urls = []
            for i, result in enumerate(results):
                page_num = batch_start + i
                if isinstance(result, Exception):
                    print(f"[Coordinator] Page {page_num} failed: {result}")
                    continue
                urls = extract_listing_urls(result)
                batch_urls.extend(urls)

            if not batch_urls:
                continue

            # Batch dedup check against MongoDB
            batch_ids = [extract_listing_id(u) for u in batch_urls]
            already_scraped = await self.db.get_scraped_ids(batch_ids)

            for url, lid in zip(batch_urls, batch_ids):
                if lid in already_scraped:
                    self.total_urls_skipped += 1
                    continue
                await self.queue.put(url)
                self.total_urls_queued += 1

            print(
                f"[Coordinator] Pages {batch_start}-{batch_end - 1} | "
                f"Queued: {self.total_urls_queued} | Skipped: {self.total_urls_skipped}"
            )

        # Poison pills to shut down workers
        for _ in range(self.cfg.MAX_WORKERS):
            await self.queue.put(None)

        print(
            f"[Coordinator] Done. Queued {self.total_urls_queued} URLs "
            f"({self.total_urls_skipped} skipped as already scraped)"
        )
        return self.total_urls_queued

    async def _get_total_pages(self) -> int:
        html = await fetch(
            self.session,
            self.cfg.LISTING_URL,
            max_retries=self.cfg.MAX_RETRIES,
            timeout=self.cfg.REQUEST_TIMEOUT,
        )
        return parse_total_pages(html)
