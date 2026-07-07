"""
Tender sources package.

Provides:
- Tender pydantic/dataclass model
- TenderSource ABC
- Registry of concrete sources loaded by TENDER_SOURCE_MODE env var ('api' | 'scraper')
- get_tender_source() factory

Extensible: add new source class and register it in REGISTRY.
"""

import os
from typing import Dict, Optional, Type

from .base import Tender, TenderSource
from .eis_api import EISApiSource
from .eis_scraper import EISScraperSource

# ДОПУЩЕНИЕ: Регистр источников. Ключ = значение TENDER_SOURCE_MODE.
# 'api' приоритетен когда есть EIS_API_TOKEN и требуется официальный канал.
# 'scraper' — надёжный fallback на публичный HTML (рекомендуется по умолчанию).
REGISTRY: Dict[str, Type[TenderSource]] = {
    "api": EISApiSource,
    "scraper": EISScraperSource,
}

# Aliases for convenience / future
REGISTRY["eis_api"] = EISApiSource
REGISTRY["eis_scraper"] = EISScraperSource


def get_tender_source(mode: Optional[str] = None) -> TenderSource:
    """Factory returning configured TenderSource.

    Selection priority:
    1. Explicit mode arg
    2. TENDER_SOURCE_MODE env
    3. Default: 'scraper'

    ДОПУЩЕНИЕ: Неизвестный mode -> переключаемся на 'scraper' без исключения.
    """
    if mode is None:
        mode = os.getenv("TENDER_SOURCE_MODE", "scraper").strip().lower()

    if mode not in REGISTRY:
        # ДОПУЩЕНИЕ: fallback на scraper (публичный, не требует токена).
        # Можно логировать предупреждение в вызывающем коде.
        mode = "scraper"

    cls = REGISTRY[mode]
    instance: TenderSource = cls()
    return instance


def list_available_sources() -> list[str]:
    """Return registered source mode names."""
    # dedup
    return sorted(set(REGISTRY.keys()))


# Convenience re-exports
__all__ = [
    "Tender",
    "TenderSource",
    "get_tender_source",
    "REGISTRY",
    "list_available_sources",
    "EISApiSource",
    "EISScraperSource",
]
