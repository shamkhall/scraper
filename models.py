from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime, timezone


class CarListing(BaseModel):
    # Identity
    listing_id: int
    url: str
    slug: Optional[str] = None
    vin: Optional[str] = None

    # Core
    make: Optional[str] = None
    model: Optional[str] = None
    year: Optional[int] = None
    body_type: Optional[str] = None
    color: Optional[str] = None

    # Engine
    engine_volume_l: Optional[float] = None
    engine_power_hp: Optional[int] = None
    fuel_type: Optional[str] = None
    transmission: Optional[str] = None
    drivetrain: Optional[str] = None

    # Condition
    mileage_km: Optional[int] = None
    is_new: Optional[bool] = None
    seats: Optional[int] = None
    previous_owners: Optional[int] = None
    condition: Optional[str] = None
    market: Optional[str] = None

    # Price
    price_azn: Optional[float] = None
    price_usd: Optional[float] = None
    price_eur: Optional[float] = None
    currency: Optional[str] = None
    credit_available: bool = False
    barter_available: bool = False

    # Location & Seller
    city: Optional[str] = None
    seller_name: Optional[str] = None
    seller_type: Optional[str] = None
    phone_number: Optional[str] = None

    # Content
    description: Optional[str] = None
    image_urls: list[str] = Field(default_factory=list)

    # Meta
    view_count: Optional[int] = None
    updated_date: Optional[str] = None
    listing_number: Optional[int] = None
    scraped_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def to_mongo_doc(self) -> dict:
        """Convert to MongoDB document with _id = listing_id."""
        doc = self.model_dump()
        doc["_id"] = doc.pop("listing_id")
        return doc
