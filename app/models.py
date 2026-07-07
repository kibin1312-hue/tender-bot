"""
SQLAlchemy ORM models.

Tables:
- tenders
- filters
- actions_log

Status for tenders: new / notified / kp_generated / sent / ignored

# ДОПУЩЕНИЕ: Используем JSON для keyword_list и details (совместимо с Postgres и SQLite).
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import JSON, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class TenderModel(Base):
    __tablename__ = "tenders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    external_id: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    customer: Mapped[Optional[str]] = mapped_column(String(300))
    price: Mapped[Optional[float]] = mapped_column(Float)
    region: Mapped[Optional[str]] = mapped_column(String(200))
    okpd_code: Mapped[Optional[str]] = mapped_column(String(50))
    deadline: Mapped[Optional[datetime]] = mapped_column(DateTime)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    contact_email: Mapped[Optional[str]] = mapped_column(String(200))
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    status: Mapped[str] = mapped_column(String(30), default="new", index=True)  # new, notified, kp_generated, sent, ignored

    actions: Mapped[List["ActionLog"]] = relationship("ActionLog", back_populates="tender", cascade="all, delete-orphan")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "source": self.source,
            "external_id": self.external_id,
            "title": self.title,
            "description": self.description,
            "customer": self.customer,
            "price": self.price,
            "region": self.region,
            "okpd_code": self.okpd_code,
            "deadline": self.deadline.isoformat() if self.deadline else None,
            "url": self.url,
            "contact_email": self.contact_email,
            "fetched_at": self.fetched_at.isoformat(),
            "status": self.status,
        }


class FilterModel(Base):
    __tablename__ = "filters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    keyword_list: Mapped[List[str]] = mapped_column(JSON, default=list)
    price_min: Mapped[Optional[float]] = mapped_column(Float)
    price_max: Mapped[Optional[float]] = mapped_column(Float)
    region: Mapped[Optional[str]] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(default=True)

    def get_keywords(self) -> List[str]:
        return self.keyword_list or []


class ActionLog(Base):
    __tablename__ = "actions_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tender_id: Mapped[Optional[int]] = mapped_column(ForeignKey("tenders.id", ondelete="SET NULL"))
    action_type: Mapped[str] = mapped_column(String(50))  # fetch, notify, generate_kp, approve, send_email, ignore
    status: Mapped[str] = mapped_column(String(30))  # success, failed, skipped
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    details: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON)

    tender: Mapped[Optional["TenderModel"]] = relationship("TenderModel", back_populates="actions")


# Convenience for typing
Tender = TenderModel
Filter = FilterModel
ActionLogModel = ActionLog
