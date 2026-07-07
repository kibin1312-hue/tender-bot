"""
Tender filtering logic.

Criteria stored in config (DEFAULT_*) or FilterModel in DB.
Logic:
- OR match on keywords (title OR description)
- AND price range (if set)
- AND region (if set)

# ДОПУЩЕНИЕ: Регистронезависимый поиск подстроки. Ключевые слова можно расширять в .env или БД.
"""

import re
from typing import Iterable, List, Optional

from loguru import logger

from app.config import get_settings
from app.models import TenderModel
from app.sources.base import Tender


def _normalize(text: Optional[str]) -> str:
    if not text:
        return ""
    return text.lower().strip()


def matches_keywords(tender: Tender | TenderModel, keywords: Iterable[str]) -> bool:
    """True if any keyword appears in title or description."""
    if not keywords:
        return True  # no keywords = match all (but we always have defaults)
    hay = _normalize(tender.title) + " " + _normalize(getattr(tender, "description", None) or "")
    for kw in keywords:
        if not kw:
            continue
        # Support simple substring; allow partial like "интерактивн"
        if kw.lower() in hay:
            return True
    return False


def matches_price(tender: Tender | TenderModel, price_min: Optional[float], price_max: Optional[float]) -> bool:
    """AND filter. If tender has no price, accept unless both bounds set (conservative)."""
    price = getattr(tender, "price", None)
    if price is None:
        # ДОПУЩЕНИЕ: Если цена не указана в тендере, не отфильтровываем по цене (важно для госзакупок).
        return True
    if price_min is not None and price < price_min:
        return False
    if price_max is not None and price > price_max:
        return False
    return True


def matches_region(tender: Tender | TenderModel, region: Optional[str]) -> bool:
    if not region:
        return True
    t_region = _normalize(getattr(tender, "region", None))
    return region.lower() in t_region


def filter_tenders(
    tenders: List[Tender] | List[TenderModel],
    keywords: Optional[List[str]] = None,
    price_min: Optional[float] = None,
    price_max: Optional[float] = None,
    region: Optional[str] = None,
) -> List[Tender | TenderModel]:
    """Apply filter rules. Returns only matching."""
    settings = get_settings()
    kws = keywords or settings.get_keywords()
    pmin = price_min if price_min is not None else settings.DEFAULT_PRICE_MIN
    pmax = price_max if price_max is not None else settings.DEFAULT_PRICE_MAX
    reg = region if region is not None else settings.DEFAULT_REGION

    filtered = []
    for t in tenders:
        if matches_keywords(t, kws) and matches_price(t, pmin, pmax) and matches_region(t, reg):
            filtered.append(t)
    logger.info(f"Filtered {len(filtered)} / {len(tenders)} tenders (kws={len(kws)}, region={reg})")
    return filtered


def get_active_filter_from_db() -> dict:
    """Load active filter row from DB if present (override defaults)."""
    from app.database import get_db_session
    from app.models import Filter

    db = get_db_session()
    try:
        f = db.query(Filter).filter(Filter.is_active == True).first()  # noqa: E712
        if f:
            return {
                "keywords": f.get_keywords(),
                "price_min": f.price_min,
                "price_max": f.price_max,
                "region": f.region,
            }
    finally:
        db.close()
    return {}
