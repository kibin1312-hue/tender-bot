"""
Database setup: SQLAlchemy engine, session, base.

Supports SQLite (default for MVP) and PostgreSQL via DATABASE_URL.

# ДОПУЩЕНИЕ: Используем синхронный SQLAlchemy для простоты MVP и миграций.
# Для высоконагруженного можно легко перевести на async (asyncpg + async sessions).
# Alembic используется для миграций.
"""

import os
from contextlib import contextmanager
from typing import Generator

from loguru import logger
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import get_settings

settings = get_settings()


class Base(DeclarativeBase):
    pass


def _get_engine():
    db_url = settings.DATABASE_URL
    # ДОПУЩЕНИЕ: Для sqlite добавляем check_same_thread=False для работы в одном процессе.
    connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
    engine = create_engine(
        db_url,
        echo=False,
        pool_pre_ping=True,
        connect_args=connect_args,
    )
    logger.info(f"Database engine created: {db_url.split('://')[0]}://...")
    return engine


engine = _get_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@contextmanager
def get_db() -> Generator:
    """Context manager for DB session (sync)."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db():
    """Create tables if not exist (for dev; use alembic in prod)."""
    # Import models to register them
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    logger.info("Database tables initialized (create_all).")


def get_db_session():
    """Return a new session (caller must close)."""
    return SessionLocal()
