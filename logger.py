import logging
import sys
from pathlib import Path


def setup_logger(
    name: str = "scraper",
    level: str = "INFO",
    log_dir: str = "logs",
) -> logging.Logger:
    """Configure logger with stdout + file handlers.

    - stdout: INFO+ (configurable via level)
    - logs/scraper.log: everything
    - logs/errors.log: only WARNING and above
    """
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)

    if logger.handlers:
        return logger

    fmt = logging.Formatter(
        "[%(asctime)s] %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # stdout handler
    console = logging.StreamHandler(sys.stdout)
    console.setLevel(getattr(logging, level.upper(), logging.INFO))
    console.setFormatter(fmt)
    logger.addHandler(console)

    # File handlers
    Path(log_dir).mkdir(exist_ok=True)

    # All logs
    full_file = logging.FileHandler(Path(log_dir) / "scraper.log", encoding="utf-8")
    full_file.setLevel(logging.DEBUG)
    full_file.setFormatter(fmt)
    logger.addHandler(full_file)

    # Errors/warnings only
    error_file = logging.FileHandler(Path(log_dir) / "errors.log", encoding="utf-8")
    error_file.setLevel(logging.WARNING)
    error_file.setFormatter(fmt)
    logger.addHandler(error_file)

    return logger


log = setup_logger()
