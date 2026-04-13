# turbo.az Car Scraper

High-speed async scraper for all ~42,500 active car listings on [turbo.az](https://turbo.az), stored in MongoDB.

## Results

43,862 listings scraped in a single run. Every detail — make, model, year, engine, mileage, price (AZN/USD/EUR), color, condition, city, seller, images, VIN, views, and description.

## Stack

| Layer | Library |
|---|---|
| Async runtime | `asyncio` |
| HTTP | `aiohttp` |
| HTML parsing | `lxml` + `cssselect` |
| Data validation | `pydantic` v2 |
| Database | `motor` (async MongoDB) |
| Config | `python-dotenv` |

## Architecture

```
Coordinator ──▶ asyncio.Queue ──▶ Workers (N)
   │             (backpressure)       │
   │                                  │
   │  crawls listings by make         │  fetches detail pages
   │  (bypasses pagination cap)       │  parses with lxml
   │  dedups via MongoDB _id          │  upserts to MongoDB
   │                                  │
   └── run concurrently via asyncio.gather()
```

**Key insight:** turbo.az caps unfiltered pagination at 417 pages × 36 listings = ~15k results. Filtering by car make bypasses this — we iterate through all 206 makes to reach the full ~42k catalogue.

**Dedup via `_id`:** MongoDB `_id` is set to `listing_id`. Re-running the scraper skips already-scraped listings and resumes where it left off — no checkpoint files needed.

## Project Layout

```
scraper/
├── main.py              # Entry point — python main.py [--workers N]
├── config.py            # Config from .env
├── coordinator.py       # Crawls listing pages by make, feeds URLs to queue
├── worker.py            # Consumes URLs, fetches + parses + upserts
├── http_client.py       # aiohttp fetch with retries, UA rotation, 403 cooldown
├── parser.py            # lxml parsing for listing + detail pages
├── models.py            # Pydantic CarListing model
├── db.py                # MongoDB via motor (upsert, dedup, batch check)
├── logger.py            # Stdout logger
├── fix_data.py          # Utility: rescrape broken/missing records
├── probe_rate.py        # Utility: find turbo.az rate limit
└── tests/               # Unit tests (parser, models) + HTML fixtures
```

## Data Model

Each listing is stored as a MongoDB document:

```json
{
    "_id": 9919199,
    "url": "https://turbo.az/autos/9919199-audi-a6",
    "slug": "9919199-audi-a6",
    "vin": "1G1JF5SB7L4113657",
    "make": "Audi",
    "model": "A6",
    "year": 2025,
    "body_type": "Sedan",
    "color": "Ağ",
    "engine_volume_l": 2.0,
    "engine_power_hp": 195,
    "fuel_type": "Benzin",
    "transmission": "Avtomat (Robot)",
    "drivetrain": "Ön",
    "mileage_km": 0,
    "is_new": true,
    "seats": 5,
    "previous_owners": 0,
    "condition": "Vuruğu yoxdur, rənglənməyib",
    "market": "Rəsmi diler",
    "price_azn": 135163,
    "price_eur": 68000,
    "currency": "EUR",
    "credit_available": true,
    "barter_available": true,
    "city": "Bakı",
    "seller_name": "Audi Azərbaycan",
    "seller_type": "salon",
    "description": "Tam Yeni Audi A6...",
    "image_urls": ["https://turbo.azstatic.com/uploads/..."],
    "view_count": 41272,
    "updated_date": "11.04.2026",
    "listing_number": 9919199,
    "scraped_at": "2026-04-12T20:00:00Z"
}
```

## Setup

**Requirements:** Python 3.11+, MongoDB running locally (Docker recommended).

```bash
git clone https://github.com/shamkhall/scraper.git
cd scraper

# Virtual env + deps
python -m venv .venv
.venv\Scripts\activate         # Windows
# source .venv/bin/activate    # Linux/Mac
pip install -r requirements.txt

# MongoDB via Docker
docker run -d --name mongo-scraper -p 27017:27017 mongo:7
```

Create `.env`:

```env
MONGO_URI=mongodb://localhost:27017
MONGO_DB=scrape
MAX_WORKERS=10
PAGE_BATCH_SIZE=10
REQUEST_TIMEOUT=15
MAX_RETRIES=3
LOG_LEVEL=INFO
```

## Running

```bash
# Standard run (uses MAX_WORKERS from .env)
python main.py

# Override worker count
python main.py --workers 10

# Resume after a crash (skips already-scraped listings automatically)
python main.py --workers 10
```

At 10 workers, full scrape (~42k listings) takes ~30–40 min. Progress is logged every 15 seconds:

```
[12:03:15] INFO scraper: Found 206 car makes to iterate
[12:03:28] INFO scraper: 500/42566 (1.2%) | 145/min | Failed: 2
[12:03:43] INFO scraper: 1000/42566 (2.3%) | 152/min | Failed: 3
```

## Cloudflare

turbo.az is behind Cloudflare. The default aiohttp configuration works most of the time, but if you run from a VPN or cloud IP, you'll likely get 403 blocks. The scraper retries 403s with exponential backoff (30s, 60s, 90s) and keeps going.

If Cloudflare starts actively challenging (stuck 403s), stop the scraper, wait a few minutes, and restart. The `_id` dedup means no work is lost.

## Utility Scripts

### `fix_data.py`

Rescrape specific subsets of broken or incomplete records.

```bash
# Rescrape records where make is null (pages that failed to parse)
python fix_data.py broken --workers 10

# Backfill the VIN field on records missing it
python fix_data.py vin --workers 10
```

### `probe_rate.py`

Discover turbo.az's rate limit empirically. Ramps from 1 req/s up to 50 req/s, stops and reports the threshold as soon as a 403 appears.

```bash
python probe_rate.py
```

## Testing

```bash
python -m pytest tests/ -v
```

13 unit tests — parser (engine, price, mileage, safe_int, detail page, listing page), model validation, MongoDB doc conversion.

## Configuration

| Env Var | Default | Description |
|---|---|---|
| `MONGO_URI` | `mongodb://localhost:27017` | MongoDB connection string |
| `MONGO_DB` | `scrape` | Database name |
| `MAX_WORKERS` | `30` | Concurrent detail page scrapers |
| `PAGE_BATCH_SIZE` | `10` | Listing pages fetched in parallel |
| `REQUEST_TIMEOUT` | `15` | HTTP timeout (seconds) |
| `MAX_RETRIES` | `3` | Retries per request |
| `LOG_LEVEL` | `INFO` | `DEBUG`/`INFO`/`WARNING`/`ERROR` |

## Exporting Data

```bash
# To JSON
docker exec mongo-scraper mongoexport --db scrape --collection listings --out /tmp/listings.json
docker cp mongo-scraper:/tmp/listings.json ./listings.json

# To CSV
docker exec mongo-scraper mongoexport --db scrape --collection listings \
    --type csv --fields make,model,year,price_azn,mileage_km,city,url \
    --out /tmp/listings.csv
```

## Notes

- **Respects `robots.txt`** — only `/bookmarks` is disallowed; we don't touch those.
- **No phone number extraction** — phone numbers are JS-rendered and behind a click; skipped by design.
- **No image downloading** — image URLs are stored; downloading is out of scope.
- **Incremental runs** — re-running the scraper only scrapes new/missing listings, never duplicates existing ones.

## License

MIT
