import os
from parser import extract_listing_urls, parse_total_pages, parse_car_detail, parse_engine, parse_price, safe_int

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


def test_parse_engine_full():
    vol, hp, fuel = parse_engine("4.8 L / 420 a.g. / Benzin")
    assert vol == 4.8
    assert hp == 420
    assert fuel == "Benzin"


def test_parse_engine_no_hp():
    vol, hp, fuel = parse_engine("2.0 L / Benzin")
    assert vol == 2.0
    assert hp is None
    assert fuel == "Benzin"


def test_parse_engine_empty():
    vol, hp, fuel = parse_engine("")
    assert vol is None
    assert hp is None
    assert fuel is None


def test_parse_engine_elektrik():
    vol, hp, fuel = parse_engine("Elektrik")
    assert vol is None
    assert hp is None
    assert fuel == "Elektrik"


def test_parse_price():
    assert parse_price("135 163 ₼") == 135163
    assert parse_price("68 000 EUR") == 68000
    assert parse_price("25000") == 25000
    assert parse_price("") is None


def test_safe_int():
    assert safe_int("5") == 5
    assert safe_int("0") == 0
    assert safe_int(None) is None
    assert safe_int("abc") is None
    assert safe_int("") is None


def test_parse_car_detail():
    html = _read_fixture("detail_page.html")
    car = parse_car_detail(html, "https://turbo.az/autos/12345-test")
    assert car.listing_id == 12345
    assert car.url == "https://turbo.az/autos/12345-test"
    assert car.make is not None, "make should be parsed"
    assert car.year is not None, "year should be parsed"
    assert car.price_azn is not None or car.price_eur is not None or car.price_usd is not None, "at least one price"
    assert car.scraped_at is not None


def test_parse_car_detail_fields():
    """Test specific field values from the fixture."""
    html = _read_fixture("detail_page.html")
    car = parse_car_detail(html, "https://turbo.az/autos/9767596-mercedes-sl-43-amg")
    assert car.listing_id == 9767596
    assert car.make == "Mercedes"
    assert car.model == "SL 43 AMG"
    assert car.year == 2023
    assert car.body_type == "Rodster"
    assert car.color == "Göy"
    assert car.engine_volume_l == 2.0
    assert car.engine_power_hp == 421
    assert car.fuel_type == "Benzin"
    assert car.transmission == "Avtomat (AT)"
    assert car.drivetrain == "Arxa"
    assert car.mileage_km == 5000
    assert car.city == "Bakı"
    assert car.condition == "Vuruğu yoxdur, rənglənməyib"
    assert car.price_usd == 134000
    assert car.price_azn == 227800
    assert car.credit_available is True
    assert car.barter_available is False
    assert car.seller_name == "Mercedes-Benz AutoStar Kaukasus GmbH"
    assert car.view_count == 10805
    assert car.updated_date == "11.04.2026"
    assert car.listing_number == 9767596
    assert len(car.image_urls) == 25
    assert car.description is not None and len(car.description) > 10
