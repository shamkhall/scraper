import re
from lxml import html as lhtml


def parse_total_pages(raw_html: str) -> int:
    """Extract the last page number from pagination links."""
    tree = lhtml.fromstring(raw_html)
    page_links = tree.xpath('//a[contains(@href, "page=")]/@href')
    max_page = 1
    for link in page_links:
        match = re.search(r"page=(\d+)", link)
        if match:
            page_num = int(match.group(1))
            if page_num > max_page:
                max_page = page_num
    return max_page


def extract_listing_urls(raw_html: str) -> list[str]:
    """Extract detail page URLs from a listing page."""
    tree = lhtml.fromstring(raw_html)
    links = tree.xpath('//a[contains(@href, "/autos/")]/@href')
    urls = []
    seen = set()
    for href in links:
        if not href.startswith("/autos/"):
            continue
        slug = href.split("/autos/")[-1]
        parts = slug.split("-", 1)
        if not parts[0].isdigit():
            continue
        if "bookmark" in href:
            continue
        if href in seen:
            continue
        seen.add(href)
        urls.append("https://turbo.az" + href)
    return urls


def extract_listing_id(url: str) -> int:
    """Extract numeric listing ID from a detail URL."""
    match = re.search(r"/autos/(\d+)", url)
    if not match:
        raise ValueError(f"Cannot extract listing ID from URL: {url}")
    return int(match.group(1))
