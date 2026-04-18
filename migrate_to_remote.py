"""Migrate local turbo.az scraped data to remote cars-clean database.

1. Deletes old turbo.az records from remote listings
2. Transforms local records to match remote schema (with fuzzy carId matching)
3. Inserts into remote in batches

Usage: python migrate_to_remote.py
"""
import asyncio
import re
from motor.motor_asyncio import AsyncIOMotorClient
from logger import log, setup_logger

LOCAL_URI = "mongodb://localhost:27017"
LOCAL_DB = "scrape"
REMOTE_URI = "mongodb://root:x534Iwnq3VnkrCfVGLigA42P@10.156.0.2:27017/cars-clean?authSource=admin"
REMOTE_DB = "cars-clean"

BATCH_SIZE = 500

# turbo.az brand → cars collection brand
BRAND_ALIASES = {
    "mercedes": "mercedes-benz",
    "mercedes-maybach": "mercedes-benz",
    "lada (vaz)": "lada",
    "bmw alpina": "bmw",
    "gwm (great wall motor)": "great wall",
    "lynk & co": "lynk",
    "rox (polar stone)": "rox",
}


class CarIdMatcher:
    """Matches (brand, model) from turbo.az to carId in the cars collection.

    Matching strategy (in order):
    1. Exact (brand, model) match
    2. Brand alias + exact model
    3. Strip parenthesized suffixes: "fusion (north america)" → "fusion"
    4. Strip GAZ-style prefixes: "gazel (33021)" → "33021"
    5. Model contains a known car model (longest match wins)
    6. Known car model contains the turbo.az model
    """

    def __init__(self):
        # (brand, model) → carId
        self._exact: dict[tuple[str, str], str] = {}
        # brand → [(model, carId)] sorted by model length desc for longest match
        self._by_brand: dict[str, list[tuple[str, str]]] = {}

    def load(self, cars: list[dict]):
        for car in cars:
            brand = (car.get("brand") or "").lower().strip()
            model = (car.get("model") or "").lower().strip()
            car_id = car["_id"]
            if brand and model:
                self._exact[(brand, model)] = car_id
                self._by_brand.setdefault(brand, []).append((model, car_id))

        # Sort models by length desc (prefer longer/more specific matches)
        for brand in self._by_brand:
            self._by_brand[brand].sort(key=lambda x: len(x[0]), reverse=True)

    def match(self, brand: str, model: str) -> str | None:
        brand = brand.lower().strip()
        model = model.lower().strip()

        # 1. Exact match
        car_id = self._exact.get((brand, model))
        if car_id:
            return car_id

        # 2. Brand alias + exact model
        alias = BRAND_ALIASES.get(brand, brand)
        if alias != brand:
            car_id = self._exact.get((alias, model))
            if car_id:
                return car_id

        # Resolve brand for fuzzy matching
        resolved_brand = alias if alias in self._by_brand else brand
        brand_models = self._by_brand.get(resolved_brand, [])
        if not brand_models:
            return None

        # 3. Strip parenthesized suffixes: "fusion (north america)" → "fusion"
        cleaned = re.sub(r"\s*\(.*?\)\s*", " ", model).strip()
        if cleaned != model:
            car_id = self._exact.get((resolved_brand, cleaned))
            if car_id:
                return car_id

        # 4. Strip prefix names: "gazel (33021)" → extract "33021"
        paren_match = re.search(r"\(([^)]+)\)", model)
        if paren_match:
            inner = paren_match.group(1).strip()
            car_id = self._exact.get((resolved_brand, inner))
            if car_id:
                return car_id

        # 5. turbo.az model contains a known car model (longest match wins)
        for car_model, car_id in brand_models:
            if car_model in model:
                return car_id

        # 6. Known car model contains the turbo.az model
        for car_model, car_id in brand_models:
            if model in car_model:
                return car_id

        # 7. Try cleaned model for contains match
        if cleaned != model:
            for car_model, car_id in brand_models:
                if car_model in cleaned or cleaned in car_model:
                    return car_id

        return None


def transform(doc: dict, matcher: CarIdMatcher) -> dict:
    """Transform a local scraper doc to the remote schema."""
    brand = (doc.get("make") or "").lower().strip()
    model = (doc.get("model") or "").lower().strip()

    car_id = matcher.match(brand, model)

    # Resolve brand alias for storage
    stored_brand = BRAND_ALIASES.get(brand, brand)

    # Engine volume: local is liters (2.0), remote is cc (2000)
    engine_cc = None
    if doc.get("engine_volume_l") is not None:
        engine_cc = int(doc["engine_volume_l"] * 1000)

    # Original price/currency
    currency = doc.get("currency") or "AZN"
    if currency == "USD":
        original_price = doc.get("price_usd")
    elif currency == "EUR":
        original_price = doc.get("price_eur")
    else:
        original_price = doc.get("price_azn")
        currency = "AZN"

    # Drive mapping
    drive_map = {
        "Ön": "FWD",
        "Arxa": "RWD",
        "Tam": "AWD",
    }
    drive = drive_map.get(doc.get("drivetrain"), doc.get("drivetrain"))

    # Transmission mapping
    trans = (doc.get("transmission") or "").lower()
    if "avtomat" in trans or "at" in trans or "robot" in trans:
        transmission = "automatic"
    elif "mexaniki" in trans or "mt" in trans:
        transmission = "manual"
    elif "variator" in trans or "cvt" in trans:
        transmission = "cvt"
    else:
        transmission = trans or None

    # Fuel type mapping
    fuel_map = {
        "benzin": "petrol",
        "dizel": "diesel",
        "elektrik": "electric",
        "hibrid": "hybrid",
        "qaz": "gas",
    }
    fuel = (doc.get("fuel_type") or "").lower().strip()
    fuel_type = fuel_map.get(fuel, fuel or None)

    return {
        "carId": car_id,
        "brand": stored_brand or None,
        "model": model or None,
        "source": "turbo.az",
        "year": doc.get("year"),
        "originalPrice": original_price,
        "originalCurrency": currency,
        "priceAZN": doc.get("price_azn"),
        "mileage": doc.get("mileage_km"),
        "engineVolume": engine_cc,
        "horsepower": doc.get("engine_power_hp"),
        "fuelType": fuel_type,
        "transmission": transmission,
        "drive": drive,
        "bodyType": (doc.get("body_type") or "").lower() or None,
        "color": (doc.get("color") or "").lower() or None,
        "condition": (doc.get("condition") or "").lower() or None,
        "city": (doc.get("city") or "").lower() or None,
        "country": "Azerbaijan",
        "link": doc.get("url"),
        "listingDate": doc.get("updated_date"),
    }


async def main():
    setup_logger()

    local_client = AsyncIOMotorClient(LOCAL_URI)
    remote_client = AsyncIOMotorClient(REMOTE_URI)

    local_db = local_client[LOCAL_DB]
    remote_db = remote_client[REMOTE_DB]

    local_coll = local_db["listings"]
    remote_coll = remote_db["listings"]

    local_count = await local_coll.count_documents({})
    log.info("Local records: %d", local_count)

    # Build matcher from cars collection
    log.info("Building carId matcher from remote cars collection...")
    cars_cursor = remote_db["cars"].find({}, {"_id": 1, "brand": 1, "model": 1})
    cars_list = await cars_cursor.to_list(length=10000)
    matcher = CarIdMatcher()
    matcher.load(cars_list)
    log.info("Loaded %d cars for matching", len(cars_list))

    # Delete old turbo.az records from remote
    log.info("Deleting old turbo.az records from remote...")
    result = await remote_coll.delete_many({"source": "turbo.az"})
    log.info("Deleted %d old turbo.az records", result.deleted_count)

    # Transform and insert in batches
    log.info("Migrating %d records...", local_count)
    batch = []
    migrated = 0
    matched = 0
    unmatched_pairs = {}

    cursor = local_coll.find({"make": {"$ne": None}})
    async for doc in cursor:
        transformed = transform(doc, matcher)
        if transformed["carId"]:
            matched += 1
        else:
            key = (transformed["brand"], transformed["model"])
            unmatched_pairs[key] = unmatched_pairs.get(key, 0) + 1
        batch.append(transformed)

        if len(batch) >= BATCH_SIZE:
            await remote_coll.insert_many(batch)
            migrated += len(batch)
            if migrated % 5000 == 0:
                log.info("Migrated %d/%d (matched: %d)", migrated, local_count, matched)
            batch = []

    if batch:
        await remote_coll.insert_many(batch)
        migrated += len(batch)

    log.info("Done. Migrated %d records (%d matched, %d unmatched)",
             migrated, matched, migrated - matched)

    # Report top unmatched
    if unmatched_pairs:
        top = sorted(unmatched_pairs.items(), key=lambda x: x[1], reverse=True)[:20]
        log.info("Top unmatched brand/model pairs:")
        for (brand, model), count in top:
            log.info("  %s / %s: %d", brand, model, count)

    # Verify
    new_count = await remote_coll.count_documents({"source": "turbo.az"})
    log.info("Remote now has %d turbo.az records", new_count)

    local_client.close()
    remote_client.close()


if __name__ == "__main__":
    asyncio.run(main())
