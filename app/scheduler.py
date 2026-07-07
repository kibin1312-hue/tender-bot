"""
Daily scheduler using APScheduler.

- Fetches new tenders via configured source
- Applies filters
- Persists new tenders with status 'new'
- Sends notifications for brand new matching ones
- Never auto-sends KP

Run inside the same process as bot for simple deployment.
"""

import asyncio
from datetime import datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from loguru import logger

from app.config import get_settings
from app.database import get_db
from app.filters import filter_tenders, get_active_filter_from_db
from app.models import TenderModel
from app.notifier import send_telegram_notification
from app.sources import get_tender_source, Tender

settings = get_settings()


async def fetch_and_notify():
    """Core job: fetch -> filter -> persist -> notify."""
    logger.info("=== Starting scheduled tender fetch ===")
    source = get_tender_source()
    since = datetime.utcnow() - timedelta(days=2)  # ДОПУЩЕНИЕ: ищем за последние 2 дня (перекрывает ежедневный запуск)

    try:
        raw_tenders: list[Tender] = await source.fetch_new_tenders(since)
    except Exception as exc:
        logger.exception(f"Source fetch failed: {exc}")
        return

    logger.info(f"Fetched {len(raw_tenders)} tenders from source")

    # Apply DB or default filter
    db_filter = get_active_filter_from_db()
    kws = db_filter.get("keywords") or settings.get_keywords()
    pmin = db_filter.get("price_min")
    pmax = db_filter.get("price_max")
    reg = db_filter.get("region")

    filtered = filter_tenders(raw_tenders, keywords=kws, price_min=pmin, price_max=pmax, region=reg)
    logger.info(f"{len(filtered)} tenders passed filters")

    new_to_notify = []

    with get_db() as db:
        for t in filtered[: settings.MAX_TENDERS_PER_RUN]:
            existing = db.query(TenderModel).filter_by(external_id=t.external_id).first()
            if existing:
                # Update some fields if needed (price/deadline can change)
                if t.price and (existing.price is None or t.price != existing.price):
                    existing.price = t.price
                continue

            # New tender
            db_t = TenderModel(
                source=t.source,
                external_id=t.external_id,
                title=t.title,
                description=t.description,
                customer=t.customer,
                price=t.price,
                region=t.region,
                okpd_code=t.okpd_code,
                deadline=t.deadline,
                url=t.url,
                contact_email=t.contact_email,
                status="new",
            )
            db.add(db_t)
            db.flush()  # get id
            new_to_notify.append((db_t, t))

    # Notify outside transaction (network)
    for db_t, src_t in new_to_notify:
        # Mark as notified even if send fails (to avoid spam)
        with get_db() as db:
            fresh = db.get(TenderModel, db_t.id)
            if fresh:
                fresh.status = "notified"
                db.add(fresh)

        await send_telegram_notification(src_t, db_t.id)

        # Optional email
        if settings.is_email_configured():
            from app.notifier import send_email_notification
            send_email_notification(src_t)

    logger.info(f"Job complete. New notified: {len(new_to_notify)}")


def start_scheduler():
    """Start APScheduler. Call from main."""
    scheduler = AsyncIOScheduler(timezone="Europe/Moscow")  # ДОПУЩЕНИЕ: МСК для клиента (можно поменять)

    # Daily at FETCH_TIME
    hour, minute = map(int, settings.FETCH_TIME.split(":"))
    trigger = CronTrigger(hour=hour, minute=minute)
    scheduler.add_job(fetch_and_notify, trigger, id="daily_fetch", replace_existing=True, misfire_grace_time=3600)

    # Also allow immediate test run on start
    scheduler.add_job(fetch_and_notify, "date", run_date=datetime.utcnow() + timedelta(seconds=15), id="initial_fetch")

    scheduler.start()
    logger.info(f"Scheduler started. Daily run at {settings.FETCH_TIME} MSK")
    return scheduler
