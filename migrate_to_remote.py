"""Migrate local turbo.az scraped data to remote cars-clean database.

1. Deletes old turbo.az records from remote listings
2. Transforms local records to match remote schema
3. Inserts into remote in batches

Usage: python migrate_to_remote.py
"""
import asyncio
from motor.motor_asyncio import AsyncIOMotorClient
from logger import log, setup_logger

LOCAL_URI = "mongodb://localhost:27017"
LOCAL_DB = "scrape"
REMOTE_URI = "mongodb://root:x534Iwnq3VnkrCfVGLigA42P@10.156.0.2:27017/cars-clean?authSource=admin"
REMOTE_DB = "cars-clean"

BATCH_SIZE = 500


def transform(doc: dict, car_id_map: dict) -> dict:
    """Transform a local scraper doc to the remote schema."""
    brand = (doc.get("make") or "").lower().strip()
    model = (doc.get("model") or "").lower().strip()

    # Find carId from the cars collection
    car_id = car_id_map.get((brand, model))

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
        "brand": brand or None,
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


async def build_car_id_map(remote_db) -> dict:
    """Build a (brand, model) -> carId mapping from the cars collection."""
    car_map = {}
    cursor = remote_db["cars"].find({}, {"_id": 1, "brand": 1, "model": 1})
    async for car in cursor:
        brand = (car.get("brand") or "").lower().strip()
        model = (car.get("model") or "").lower().strip()
        if brand and model:
            car_map[(brand, model)] = car["_id"]
    return car_map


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

    # Build carId mapping
    log.info("Building carId map from remote cars collection...")
    car_id_map = await build_car_id_map(remote_db)
    log.info("Car map: %d brand/model pairs", len(car_id_map))

    # Delete old turbo.az records from remote
    log.info("Deleting old turbo.az records from remote...")
    result = await remote_coll.delete_many({"source": "turbo.az"})
    log.info("Deleted %d old turbo.az records", result.deleted_count)

    # Transform and insert in batches
    log.info("Migrating %d records...", local_count)
    batch = []
    migrated = 0
    matched_car_ids = 0

    cursor = local_coll.find({"make": {"$ne": None}})
    async for doc in cursor:
        transformed = transform(doc, car_id_map)
        if transformed["carId"]:
            matched_car_ids += 1
        batch.append(transformed)

        if len(batch) >= BATCH_SIZE:
            await remote_coll.insert_many(batch)
            migrated += len(batch)
            if migrated % 5000 == 0:
                log.info("Migrated %d/%d (carId matched: %d)", migrated, local_count, matched_car_ids)
            batch = []

    if batch:
        await remote_coll.insert_many(batch)
        migrated += len(batch)

    log.info("Done. Migrated %d records (%d with carId matched)", migrated, matched_car_ids)

    # Verify
    new_count = await remote_coll.count_documents({"source": "turbo.az"})
    log.info("Remote now has %d turbo.az records", new_count)

    local_client.close()
    remote_client.close()


if __name__ == "__main__":
    asyncio.run(main())
