"""
TenderSource abstraction layer for fetching tenders from EIS (zakupki.gov.ru).

Defines the common Tender model and abstract base class.
Extensible via source registry in __init__.py.
"""

import os
from abc import ABC, abstractmethod
from datetime import datetime
from typing import List, Optional

try:
    from pydantic import BaseModel, Field
except ImportError:
    # ДОПУЩЕНИЕ: Pydantic не установлен; fallback на dataclass-подобную реализацию.
    # В реальном проекте pydantic обязателен (указано в requirements).
    from dataclasses import dataclass, field as dc_field
    from datetime import datetime as dt

    @dataclass
    class Tender:
        id: Optional[int] = None
        source: str = ""
        external_id: str = ""
        title: str = ""
        description: Optional[str] = None
        customer: Optional[str] = None
        price: Optional[float] = None
        region: Optional[str] = None
        okpd_code: Optional[str] = None
        deadline: Optional[dt] = None
        url: str = ""
        contact_email: Optional[str] = None
        fetched_at: dt = dc_field(default_factory=dt.utcnow)

        def model_dump(self):
            return {k: getattr(self, k) for k in self.__dataclass_fields__}
else:
    class Tender(BaseModel):
        """Pydantic model for unified tender representation across sources.

        Fields per spec:
        - id: internal (set by consumer/DB)
        - source: origin identifier e.g. 'eis_api'
        - external_id: EIS regNumber / purchase number
        - title, description, customer, price, region, okpd_code, deadline, url, contact_email
        - fetched_at
        """
        id: Optional[int] = None
        source: str
        external_id: str
        title: str
        description: Optional[str] = None
        customer: Optional[str] = None
        price: Optional[float] = None
        region: Optional[str] = None
        okpd_code: Optional[str] = None
        deadline: Optional[datetime] = None
        url: str
        contact_email: Optional[str] = None
        fetched_at: datetime = Field(default_factory=datetime.utcnow)

        class Config:
            arbitrary_types_allowed = True


class TenderSource(ABC):
    """Abstract base class for all tender sources.

    Implementations must be async and return list of Tender objects (or compatible).
    Registry in package __init__.py allows selecting via TENDER_SOURCE_MODE.
    """

    source_name: str = "base"

    @abstractmethod
    async def fetch_new_tenders(self, since: datetime) -> List[Tender]:
        """Fetch new or updated tenders published since the given datetime.

        Args:
            since: UTC datetime to fetch tenders after (inclusive).

        Returns:
            List of Tender instances. May be empty.
        """
        raise NotImplementedError("Subclasses must implement fetch_new_tenders")

    def __repr__(self):
        return f"<{self.__class__.__name__} source_name={self.source_name}>"
