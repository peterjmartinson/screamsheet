"""SQLite storage and management for tracking seen syndicated comic strips."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Set

from sqlalchemy import Column, Integer, String, UniqueConstraint, create_engine
from sqlalchemy.orm import Session

from ._nhl_db_shared import _Base, get_db_path

logger = logging.getLogger("screamsheet.comics.db")


class _ComicStrip(_Base):
    __tablename__ = "comic_strips"
    __table_args__ = (
        UniqueConstraint("endpoint", "strip_date", name="uq_comic_endpoint_date"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    endpoint = Column(String(100), nullable=False)
    strip_date = Column(String(20), nullable=False)
    title = Column(String(300), nullable=False)
    image_url = Column(String(1000), nullable=False)
    page_url = Column(String(1000), nullable=True)
    fetched_at = Column(String(30), nullable=False)


def _get_engine(db_path: Optional[Path] = None):
    """Return a SQLAlchemy engine, ensuring comic_strips table exists."""
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}", echo=False)
    _Base.metadata.create_all(engine)
    return engine


def init_comics_db(db_path: Optional[Path] = None):
    """Create the comic_strips table if it does not exist."""
    return _get_engine(db_path)


def is_strip_seen(
    endpoint: str,
    strip_date: str,
    db_path: Optional[Path] = None,
) -> bool:
    """Return True if (endpoint, strip_date) is already recorded in the database."""
    norm_ep = endpoint.strip().lower()
    engine = _get_engine(db_path)
    with Session(engine) as session:
        row = (
            session.query(_ComicStrip.id)
            .filter(
                _ComicStrip.endpoint == norm_ep,
                _ComicStrip.strip_date == strip_date,
            )
            .first()
        )
        return row is not None


def get_seen_strip_dates(
    endpoint: str,
    db_path: Optional[Path] = None,
) -> Set[str]:
    """Return the set of all strip_date values recorded for *endpoint*."""
    norm_ep = endpoint.strip().lower()
    engine = _get_engine(db_path)
    with Session(engine) as session:
        rows = (
            session.query(_ComicStrip.strip_date)
            .filter(_ComicStrip.endpoint == norm_ep)
            .all()
        )
        return {r[0] for r in rows}


def get_recorded_strip(
    endpoint: str,
    strip_date: str,
    db_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Retrieve recorded strip metadata for *(endpoint, strip_date)*."""
    norm_ep = endpoint.strip().lower()
    engine = _get_engine(db_path)
    with Session(engine) as session:
        row = (
            session.query(_ComicStrip)
            .filter(
                _ComicStrip.endpoint == norm_ep,
                _ComicStrip.strip_date == strip_date,
            )
            .first()
        )
        if not row:
            return None
        return {
            "endpoint": row.endpoint,
            "date": row.strip_date,
            "title": row.title,
            "img": row.image_url,
            "url": row.page_url or "",
            "fetched_at": row.fetched_at,
        }


def record_strip(
    strip_data: Dict[str, Any],
    db_path: Optional[Path] = None,
) -> None:
    """Record comic strip metadata in the database if not already present."""
    endpoint = str(strip_data["endpoint"]).strip().lower()
    strip_date = str(strip_data["date"]).strip()
    if not endpoint or not strip_date:
        return

    engine = _get_engine(db_path)
    now_iso = datetime.now(timezone.utc).isoformat()

    with Session(engine) as session:
        existing = (
            session.query(_ComicStrip)
            .filter(
                _ComicStrip.endpoint == endpoint,
                _ComicStrip.strip_date == strip_date,
            )
            .first()
        )
        if existing:
            return

        row = _ComicStrip(
            endpoint=endpoint,
            strip_date=strip_date,
            title=str(strip_data.get("title", endpoint)),
            image_url=str(strip_data.get("img", "")),
            page_url=str(strip_data.get("url", "")),
            fetched_at=now_iso,
        )
        session.add(row)
        session.commit()
        logger.info("Recorded comic strip %s (%s)", endpoint, strip_date)
