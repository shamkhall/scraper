from motor.motor_asyncio import AsyncIOMotorClient
from config import Config


class MongoDB:
    def __init__(self, cfg: Config):
        self.client = AsyncIOMotorClient(cfg.MONGO_URI)
        self.db = self.client[cfg.MONGO_DB]
        self.listings = self.db["listings"]

    async def upsert_listing(self, doc: dict) -> None:
        """Insert or update a listing document. Uses _id for dedup."""
        await self.listings.replace_one(
            {"_id": doc["_id"]},
            doc,
            upsert=True,
        )

    async def is_scraped(self, listing_id: int) -> bool:
        """Check if a listing has already been scraped."""
        result = await self.listings.find_one(
            {"_id": listing_id},
            projection={"_id": 1},
        )
        return result is not None

    async def get_scraped_ids(self, listing_ids: list[int]) -> set[int]:
        """Batch check which listing IDs already exist."""
        cursor = self.listings.find(
            {"_id": {"$in": listing_ids}},
            projection={"_id": 1},
        )
        return {doc["_id"] async for doc in cursor}

    async def count_listings(self) -> int:
        """Return total number of scraped listings."""
        return await self.listings.count_documents({})

    def close(self):
        """Close the MongoDB connection."""
        self.client.close()
