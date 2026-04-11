import os
from parser import extract_listing_urls, parse_total_pages

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")


def _read_fixture(name: str) -> str:
    with open(os.path.join(FIXTURES_DIR, name), encoding="utf-8") as f:
        return f.read()


def test_extract_listing_urls():
    html = _read_fixture("listing_page.html")
    urls = extract_listing_urls(html)
    assert len(urls) > 0, "Should extract at least one URL"
    assert len(urls) <= 50, "Should not extract more than 50 per page"
    for url in urls:
        assert "/autos/" in url
        slug = url.split("/autos/")[-1]
        listing_id = slug.split("-")[0]
        assert listing_id.isdigit(), f"Expected numeric ID, got: {listing_id}"


def test_parse_total_pages():
    html = _read_fixture("listing_page.html")
    total = parse_total_pages(html)
    assert total > 100, f"Expected 400+ pages, got {total}"
