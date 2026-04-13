import re
from lxml import html as lhtml
from models import CarListing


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


def safe_int(value: str | None) -> int | None:
    """Safely convert a string to int, returning None on failure."""
    if not value:
        return None
    try:
        return int(value.strip().replace(" ", ""))
    except (ValueError, AttributeError):
        return None


def parse_engine(engine_raw: str) -> tuple[float | None, int | None, str | None]:
    """Parse '4.8 L / 420 a.g. / Benzin' -> (volume, hp, fuel_type)."""
    if not engine_raw or not engine_raw.strip():
        return None, None, None
    parts = [p.strip() for p in engine_raw.split("/")]
    volume = None
    hp = None
    fuel = None
    for part in parts:
        vol_match = re.match(r"([\d.]+)\s*L", part, re.IGNORECASE)
        if vol_match:
            volume = float(vol_match.group(1))
            continue
        hp_match = re.match(r"(\d+)\s*a\.?g\.?", part, re.IGNORECASE)
        if hp_match:
            hp = int(hp_match.group(1))
            continue
        if part:
            fuel = part
    if volume is None and hp is None and fuel is None and engine_raw.strip():
        fuel = engine_raw.strip()
    return volume, hp, fuel


def parse_price(price_raw: str) -> float | None:
    """Extract numeric value from a price string like '135 163 ₼'."""
    if not price_raw or not price_raw.strip():
        return None
    digits = re.sub(r"[^\d]", "", price_raw)
    return float(digits) if digits else None


def parse_mileage(mileage_raw: str) -> int | None:
    """Extract numeric km from a mileage string like '5 000 km'."""
    if not mileage_raw:
        return None
    digits = re.sub(r"[^\d]", "", mileage_raw)
    return int(digits) if digits else None


def parse_car_detail(raw_html: str, url: str) -> CarListing:
    """Parse a turbo.az car detail page into a CarListing."""
    tree = lhtml.fromstring(raw_html)

    # 1. Parse properties table into label -> value dict
    props: dict[str, str] = {}
    prop_items = tree.xpath('//div[contains(@class, "product-properties__i")]')
    for item in prop_items:
        label_els = item.xpath(
            './/label[contains(@class, "product-properties__i-name")]'
        )
        value_els = item.xpath(
            './/span[contains(@class, "product-properties__i-value")]'
        )
        if label_els and value_els:
            label = label_els[0].text_content().strip()
            value = value_els[0].text_content().strip()
            props[label] = value

    # 2. Parse engine from "Mühərrik" label
    engine_raw = props.get("Mühərrik", "")
    engine_volume, engine_hp, fuel_type = parse_engine(engine_raw)

    # 3. Extract listing_id from URL
    listing_id = extract_listing_id(url)

    # 4. Extract images from product-photos slider
    image_urls = tree.xpath(
        '//div[contains(@class, "product-photos__slider-top-i")]//img/@src'
    )

    # 5. Parse prices
    # Look for the main product-price section
    price_azn = None
    price_usd = None
    price_eur = None

    price_items = tree.xpath('//div[contains(@class, "product-price__i")]')
    for pi in price_items:
        txt = pi.text_content().strip()
        if "₼" in txt or "AZN" in txt:
            # Remove the approximate sign
            cleaned = txt.replace("≈", "").strip()
            price_azn = parse_price(cleaned)
        elif "USD" in txt:
            price_usd = parse_price(txt)
        elif "EUR" in txt:
            price_eur = parse_price(txt)

    # Determine primary currency
    currency = None
    if price_usd is not None:
        currency = "USD"
    elif price_eur is not None:
        currency = "EUR"
    elif price_azn is not None:
        currency = "AZN"

    # 6. Check credit/barter availability
    # Credit: product-labels__i-icon--loan
    credit_available = len(
        tree.xpath(
            '//div[contains(@class, "product-labels")]'
            '//*[contains(@class, "product-labels__i-icon--loan")]'
        )
    ) > 0
    # Barter: product-labels__i-icon--barter
    barter_available = len(
        tree.xpath(
            '//div[contains(@class, "product-labels")]'
            '//*[contains(@class, "product-labels__i-icon--barter")]'
        )
    ) > 0

    # 7. Description
    desc_els = tree.xpath(
        '//div[contains(@class, "product-description__content")]'
    )
    description = desc_els[0].text_content().strip() if desc_els else None

    # 8. Seller info
    seller_name_els = tree.xpath(
        '//div[contains(@class, "product-shop__owner-name")]'
    )
    seller_name = (
        seller_name_els[0].text_content().strip() if seller_name_els else None
    )

    seller_type_els = tree.xpath(
        '//div[contains(@class, "product-shop__owner-featured")]'
    )
    seller_type = (
        seller_type_els[0].text_content().strip() if seller_type_els else None
    )

    # 9. View count, updated date, listing number
    view_count = None
    updated_date = None

    stat_items = tree.xpath(
        '//span[contains(@class, "product-statistics__i-text")]'
    )
    for si in stat_items:
        txt = si.text_content().strip()
        if "Baxışların sayı" in txt:
            # Extract number after colon
            match = re.search(r":\s*([\d\s]+)", txt)
            if match:
                view_count = safe_int(match.group(1))
        elif "Yeniləndi" in txt:
            match = re.search(r":\s*(.+)", txt)
            if match:
                updated_date = match.group(1).strip()

    # Listing number from product-actions__id
    listing_number = None
    action_id_els = tree.xpath(
        '//div[contains(@class, "product-actions__id")]'
    )
    if action_id_els:
        txt = action_id_els[0].text_content().strip()
        match = re.search(r"(\d+)", txt)
        if match:
            listing_number = int(match.group(1))

    # 10. Mileage
    mileage_km = parse_mileage(props.get("Yürüş", ""))

    # 11. Year
    year = safe_int(props.get("Buraxılış ili"))

    # 12. Is new
    is_new_raw = props.get("Yeni", "")
    is_new = True if is_new_raw.lower() == "bəli" else False if is_new_raw else None

    # 13. Seats, owners
    seats = safe_int(props.get("Yerlərin sayı"))
    previous_owners = safe_int(props.get("Sahiblər"))

    # 14. VIN
    # VIN is in its own section, not in the properties table
    vin = None
    vin_els = tree.xpath('//div[contains(@class, "product-vin__title")]//span[contains(@class, "js-copy-text")]')
    if vin_els:
        vin = vin_els[0].text_content().strip()
    else:
        vin = props.get("VIN-kod")  # fallback

    return CarListing(
        listing_id=listing_id,
        url=url,
        slug=url.split("/autos/")[-1] if "/autos/" in url else None,
        vin=vin,
        make=props.get("Marka"),
        model=props.get("Model"),
        year=year,
        body_type=props.get("Ban növü"),
        color=props.get("Rəng"),
        engine_volume_l=engine_volume,
        engine_power_hp=engine_hp,
        fuel_type=fuel_type,
        transmission=props.get("Sürətlər qutusu"),
        drivetrain=props.get("Ötürücü"),
        mileage_km=mileage_km,
        is_new=is_new,
        seats=seats,
        previous_owners=previous_owners,
        condition=props.get("Vəziyyəti"),
        market=props.get("Hansı bazar üçün yığılıb"),
        price_azn=price_azn,
        price_usd=price_usd,
        price_eur=price_eur,
        currency=currency,
        credit_available=credit_available,
        barter_available=barter_available,
        city=props.get("Şəhər"),
        seller_name=seller_name,
        seller_type=seller_type,
        description=description,
        image_urls=image_urls,
        view_count=view_count,
        updated_date=updated_date,
        listing_number=listing_number,
    )
