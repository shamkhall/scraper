import asyncio
import aiohttp
from lxml import html as lhtml
from config import Config
from db import MongoDB
from http_client import fetch
from logger import log
from parser import parse_total_pages, extract_listing_urls, extract_listing_id


class Coordinator:
    """Crawls listing pages by make to bypass turbo.az's pagination cap."""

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
        """Crawl all listings by iterating through each car make.

        turbo.az caps unfiltered pagination at ~10k results.
        Filtering by make bypasses this limit.
        """
        makes = await self._get_makes()
        log.info("Found %d car makes to iterate", len(makes))

        for make_id, make_name in makes:
            await self._crawl_make(make_id, make_name)

        # Poison pills to shut down workers
        for _ in range(self.cfg.MAX_WORKERS):
            await self.queue.put(None)

        log.info(
            "Done. Queued %d URLs (%d skipped as already scraped)",
            self.total_urls_queued, self.total_urls_skipped,
        )
        return self.total_urls_queued

    async def _get_makes(self) -> list[tuple[str, str]]:
        """Fetch the list of all car makes from the filter dropdown."""
        html = await fetch(
            self.session,
            self.cfg.LISTING_URL,
            max_retries=self.cfg.MAX_RETRIES,
            timeout=self.cfg.REQUEST_TIMEOUT,
        )
        tree = lhtml.fromstring(html)
        options = tree.cssselect('select[name="q[make][]"] option')
        makes = []
        for opt in options:
            value = opt.get("value", "").strip()
            name = opt.text_content().strip()
            if value:
                makes.append((value, name))
        return makes

    async def _crawl_make(self, make_id: str, make_name: str):
        """Crawl all pages for a single car make."""
        base_url = f"{self.cfg.LISTING_URL}?q%5Bmake%5D%5B%5D={make_id}"

        # Get total pages for this make
        html = await fetch(
            self.session, base_url,
            max_retries=self.cfg.MAX_RETRIES,
            timeout=self.cfg.REQUEST_TIMEOUT,
        )
        total_pages = parse_total_pages(html)

        # Process page 1 that we already have
        await self._process_listing_html(html)

        if total_pages <= 1:
            log.info(
                "%s: 1 page | Queued: %d | Skipped: %d",
                make_name, self.total_urls_queued, self.total_urls_skipped,
            )
            return

        # Update progress estimate
        if self.stats:
            self.stats.total_expected = self.total_urls_queued + (
                total_pages * 36  # remaining estimate for this make
            )

        # Fetch remaining pages in batches
        for batch_start in range(2, total_pages + 1, self.cfg.PAGE_BATCH_SIZE):
            batch_end = min(batch_start + self.cfg.PAGE_BATCH_SIZE, total_pages + 1)
            batch_pages = range(batch_start, batch_end)

            tasks = [
                fetch(
                    self.session,
                    f"{base_url}&page={page}",
                    max_retries=self.cfg.MAX_RETRIES,
                    timeout=self.cfg.REQUEST_TIMEOUT,
                )
                for page in batch_pages
            ]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            for i, result in enumerate(results):
                page_num = batch_start + i
                if isinstance(result, Exception):
                    log.warning("%s page %d failed: %s", make_name, page_num, result)
                    continue
                await self._process_listing_html(result)

        log.info(
            "%s: %d pages | Queued: %d | Skipped: %d",
            make_name, total_pages, self.total_urls_queued, self.total_urls_skipped,
        )

    async def _process_listing_html(self, html: str):
        """Extract URLs from a listing page, dedup, and push to queue."""
        urls = extract_listing_urls(html)
        if not urls:
            return

        ids = [extract_listing_id(u) for u in urls]
        already_scraped = await self.db.get_scraped_ids(ids)

        for url, lid in zip(urls, ids):
            if lid in already_scraped:
                self.total_urls_skipped += 1
                continue
            await self.queue.put(url)
            self.total_urls_queued += 1
