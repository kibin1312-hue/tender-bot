"""
Main entry point for the tender-bot.

- Initializes DB
- Starts APScheduler (daily fetch + notify)
- Starts aiogram bot polling (concurrently)

Usage:
    python -m main
    or
    docker-compose up

# ДОПУЩЕНИЕ: Оба компонента (бот + шедулер) живут в одном процессе для простоты.
# При необходимости можно разделить на два контейнера.
"""

import asyncio
import sys

from loguru import logger

from app.config import get_settings
from app.database import init_db
from app.scheduler import start_scheduler
from app.bot import start_bot

settings = get_settings()


def setup_logging():
    logger.remove()
    logger.add(
        sys.stderr,
        level=settings.LOG_LEVEL,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan> - <level>{message}</level>",
        colorize=True,
    )
    # Optional file log (never secrets)
    logger.add("logs/tender-bot.log", rotation="10 MB", level="INFO", enqueue=True)


async def main():
    setup_logging()
    logger.info("=== Tender Bot starting ===")
    logger.info(f"Source mode: {settings.TENDER_SOURCE_MODE}")
    logger.info(f"LLM: {'configured' if settings.LLM_API_KEY else 'fallback mode'}")

    # Ensure tables
    init_db()

    # Start scheduler (background jobs)
    scheduler = start_scheduler()

    # Run bot polling (blocks until stopped)
    try:
        await start_bot()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Shutting down...")
    finally:
        scheduler.shutdown(wait=False)
        logger.info("Shutdown complete.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        logger.exception(f"Fatal error: {e}")
        sys.exit(1)
