from dataclasses import dataclass, field
from dotenv import load_dotenv
import os

load_dotenv()


@dataclass
class Config:
    BASE_URL: str = "https://turbo.az"
    LISTING_URL: str = "https://turbo.az/autos"

    MONGO_URI: str = field(default_factory=lambda: os.getenv("MONGO_URI", "mongodb://localhost:27017"))
    MONGO_DB: str = field(default_factory=lambda: os.getenv("MONGO_DB", "turbo_az"))

    MAX_WORKERS: int = field(default_factory=lambda: int(os.getenv("MAX_WORKERS", "30")))
    PAGE_BATCH_SIZE: int = field(default_factory=lambda: int(os.getenv("PAGE_BATCH_SIZE", "10")))
    REQUEST_TIMEOUT: int = field(default_factory=lambda: int(os.getenv("REQUEST_TIMEOUT", "15")))
    MAX_RETRIES: int = field(default_factory=lambda: int(os.getenv("MAX_RETRIES", "3")))
    RETRY_BACKOFF: float = 1.5
    RATE_LIMIT_RPS: float = field(default_factory=lambda: float(os.getenv("RATE_LIMIT_RPS", "2.0")))

    QUEUE_MAXSIZE_MULTIPLIER: int = 4
    LOG_LEVEL: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))
