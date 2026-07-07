"""
Tender monitoring bot application package.
"""
from app.config import settings
from app.sources import get_tender_source

__all__ = ["settings", "get_tender_source"]
