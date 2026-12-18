"""SQLite storage and management for per-subscriber seen news stories and embeddings."""
from __future__ import annotations

import hashlib
import html
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import numpy as np
from sqlalchemy import Index, Integer, LargeBinary, String, Text, create_engine, text
from sqlalchemy.orm import Mapped, Session, mapped_column

from ._nhl_db_shared import _Base, get_db_path

logger = logging.getLogger("screamsheet.news.history_db")

DEFAULT_LOOKBACK_DAYS: int = 45
DEFAULT_RETENTION_DAYS: int = 60

_TRACKING_QUERY_PARAMS: frozenset[str] = frozenset(
    {
        "fbclid",
        "gclid",
        "mc_cid",
        "mc_eid",
        "ref",
        "ref_src",
        "ref_url",
        "rss",
        "source",
        "partner",
        "cmpid",
        "ncid",
        "s_cid",
        "taid",
        "ito",
        "at_medium",
        "at_campaign",
    }
)


def normalize_subscriber_id(subscriber_id: Optional[str]) -> str:
    """Normalize a subscriber identifier (e.g. YAML stem) to a canonical lowercase slug."""
    if not subscriber_id:
        return ""
    cleaned = str(subscriber_id).strip().lower()
    cleaned = re.sub(r"\s+", "_", cleaned)
    return cleaned[:100]


def canonicalize_news_url(url: Optional[str]) -> str:
    """Return a canonical URL string stripped of scheme, www., fragments, and tracking params."""
    if not url:
        return ""
    raw = str(url).strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
        host = (parsed.netloc or "").lower()
        if host.startswith("www."):
            host = host[4:]
        path = re.sub(r"/+", "/", parsed.path or "").rstrip("/")
        kept_params = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_QUERY_PARAMS
        ]
        kept_params.sort()
        query = urlencode(kept_params)
        if not host and not path:
            return raw.lower()
        return urlunparse(("", host, path, "", query, "")).lstrip("/")
    except Exception:
        return raw.lower().rstrip("/")


def normalize_news_title(title: Optional[str]) -> str:
    """Normalize an article headline for fuzzy and exact title comparisons."""
    if not title:
        return ""
    unescaped = html.unescape(str(title)).strip().lower()
    # Strip trailing " - Outlet" or " | Outlet" suffixes when main title is substantial
    parts = re.split(r"\s+(?:\||—|–|-)\s+", unescaped)
    if len(parts) > 1 and len(parts[0]) >= 20 and len(parts[-1]) <= 30:
        unescaped = " ".join(parts[:-1])
    norm = re.sub(r"[^a-z0-9]+", " ", unescaped).strip()
    return norm


def compute_story_fingerprint(primary_url: Optional[str], title: Optional[str]) -> str:
    """Compute a deterministic SHA-256 hex digest for a story's canonical URL or title."""
    canon_url = canonicalize_news_url(primary_url)
    norm_title = normalize_news_title(title)
    basis = f"url:{canon_url}" if canon_url else f"title:{norm_title}"
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()


def serialize_embedding(vec: Optional[np.ndarray]) -> Optional[bytes]:
    """Serialize a 1-D embedding vector as L2-normalized float32 bytes."""
    if vec is None:
        return None
    arr: np.ndarray = np.asarray(vec, dtype=np.float32).reshape(-1)
    if arr.size == 0:
        return None
    norm = float(np.linalg.norm(arr))
    if norm > 0.0:
        arr = np.asarray(arr / norm, dtype=np.float32)
    return arr.tobytes()


def deserialize_embedding(blob: Optional[bytes]) -> Optional[np.ndarray]:
    """Deserialize float32 bytes back into a 1-D NumPy float32 array."""
    if not blob:
        return None
    arr = np.frombuffer(blob, dtype=np.float32).copy()
    return arr if arr.size > 0 else None


@dataclass
class SeenNewsRecord:
    """In-memory representation of a previously delivered news story for a subscriber."""

    id: int
    subscriber_id: str
    sheet_type: str
    category: str
    story_fingerprint: str
    title: str
    primary_url: str
    canonical_urls: Set[str] = field(default_factory=set)
    normalized_titles: Set[str] = field(default_factory=set)
    sources: str = ""
    raw_summary: str = ""
    rendered_summary: str = ""
    embedding: Optional[np.ndarray] = None
    embedding_model: str = ""
    published_at: Optional[str] = None
    shown_at: str = ""

    @property
    def comparison_summary(self) -> str:
        """Best available summary text representing what the subscriber saw."""
        if self.rendered_summary and self.rendered_summary.strip():
            if self.raw_summary and self.raw_summary.strip():
                return f"{self.rendered_summary.strip()}\n\nSource notes: {self.raw_summary.strip()[:1200]}"
            return self.rendered_summary.strip()
        return (self.raw_summary or "").strip()


class _SubscriberNewsHistory(_Base):
    __tablename__ = "subscriber_news_history"
    __table_args__ = (
        Index("ix_sub_news_sub_shown", "subscriber_id", "shown_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    subscriber_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    sheet_type: Mapped[str] = mapped_column(String(60), nullable=False, default="")
    category: Mapped[str] = mapped_column(String(40), nullable=False, default="", index=True)
    story_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    primary_url: Mapped[str] = mapped_column(String(1000), nullable=False, default="")
    member_urls_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    member_titles_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    sources: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    raw_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    rendered_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    embedding: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)
    embedding_model: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    published_at: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    shown_at: Mapped[str] = mapped_column(String(30), nullable=False, index=True)


def _get_engine(db_path: Optional[Path] = None):
    """Return a SQLAlchemy engine, ensuring subscriber_news_history table exists."""
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}", echo=False)
    _Base.metadata.create_all(engine)
    return engine


def init_news_history_db(db_path: Optional[Path] = None):
    """Create the subscriber_news_history table if it does not exist."""
    return _get_engine(db_path)


def _coerce_utc_iso(dt_or_str: Any) -> Optional[str]:
    """Convert a datetime, struct_time, or ISO string into a UTC ISO-8601 string."""
    if dt_or_str is None:
        return None
    if isinstance(dt_or_str, datetime):
        dt = dt_or_str if dt_or_str.tzinfo is not None else dt_or_str.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    if hasattr(dt_or_str, "tm_year"):
        try:
            dt = datetime(
                int(dt_or_str[0]),
                int(dt_or_str[1]),
                int(dt_or_str[2]),
                int(dt_or_str[3]),
                int(dt_or_str[4]),
                int(dt_or_str[5]),
                tzinfo=timezone.utc,
            )
            return dt.isoformat()
        except Exception:
            return None
    if isinstance(dt_or_str, str) and dt_or_str.strip():
        s = dt_or_str.strip()
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).isoformat()
        except ValueError:
            return s[:30]
    return None


def get_subscriber_seen_stories(
    subscriber_id: str,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    reference_time: Optional[datetime] = None,
    db_path: Optional[Path] = None,
) -> List[SeenNewsRecord]:
    """Load all news stories shown to *subscriber_id* within *lookback_days*."""
    sub = normalize_subscriber_id(subscriber_id)
    if not sub:
        return []

    ref = reference_time or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    else:
        ref = ref.astimezone(timezone.utc)

    cutoff_iso = (ref - timedelta(days=max(1, lookback_days))).isoformat()
    engine = _get_engine(db_path)

    records: List[SeenNewsRecord] = []
    with Session(engine) as session:
        rows = (
            session.query(_SubscriberNewsHistory)
            .filter(
                _SubscriberNewsHistory.subscriber_id == sub,
                _SubscriberNewsHistory.shown_at >= cutoff_iso,
            )
            .order_by(_SubscriberNewsHistory.shown_at.desc())
            .all()
        )
        for row in rows:
            urls: Set[str] = set()
            if row.primary_url:
                c_primary = canonicalize_news_url(row.primary_url)
                if c_primary:
                    urls.add(c_primary)
            try:
                for u in json.loads(row.member_urls_json or "[]"):
                    cu = canonicalize_news_url(u)
                    if cu:
                        urls.add(cu)
            except Exception:
                pass

            titles: Set[str] = set()
            if row.title:
                nt = normalize_news_title(row.title)
                if nt:
                    titles.add(nt)
            try:
                for t in json.loads(row.member_titles_json or "[]"):
                    nt = normalize_news_title(t)
                    if nt:
                        titles.add(nt)
            except Exception:
                pass

            records.append(
                SeenNewsRecord(
                    id=int(row.id),
                    subscriber_id=row.subscriber_id,
                    sheet_type=row.sheet_type or "",
                    category=row.category or "",
                    story_fingerprint=row.story_fingerprint,
                    title=row.title,
                    primary_url=row.primary_url or "",
                    canonical_urls=urls,
                    normalized_titles=titles,
                    sources=row.sources or "",
                    raw_summary=row.raw_summary or "",
                    rendered_summary=row.rendered_summary or "",
                    embedding=deserialize_embedding(row.embedding),
                    embedding_model=row.embedding_model or "",
                    published_at=row.published_at,
                    shown_at=row.shown_at,
                )
            )
    return records


def record_subscriber_seen_stories(
    subscriber_id: str,
    stories: Sequence[Dict[str, Any]],
    sheet_type: str = "",
    category: str = "",
    shown_at: Optional[datetime] = None,
    db_path: Optional[Path] = None,
) -> int:
    """Persist one or more delivered stories for *subscriber_id* into SQLite.

    Returns:
        Number of newly inserted rows.
    """
    sub = normalize_subscriber_id(subscriber_id)
    if not sub or not stories:
        return 0

    now = shown_at or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    else:
        now = now.astimezone(timezone.utc)
    shown_iso = now.isoformat()

    engine = _get_engine(db_path)
    inserted = 0

    with Session(engine) as session:
        for story in stories:
            title = str(story.get("title") or "").strip()
            primary_url = str(story.get("primary_url") or story.get("link") or "").strip()
            if not title and not primary_url:
                continue

            canon_primary = canonicalize_news_url(primary_url)
            fingerprint = str(
                story.get("story_fingerprint")
                or compute_story_fingerprint(primary_url, title)
            )

            raw_member_urls = story.get("member_urls") or []
            member_urls = sorted(
                {
                    cu
                    for cu in (
                        [canon_primary]
                        + [canonicalize_news_url(u) for u in raw_member_urls]
                    )
                    if cu
                }
            )

            raw_member_titles = story.get("member_titles") or []
            norm_main_title = normalize_news_title(title)
            member_titles = sorted(
                {
                    nt
                    for nt in (
                        [norm_main_title]
                        + [normalize_news_title(t) for t in raw_member_titles]
                    )
                    if nt
                }
            )

            emb_val = story.get("embedding")
            if isinstance(emb_val, (bytes, bytearray)):
                emb_bytes: Optional[bytes] = bytes(emb_val)
            else:
                emb_bytes = serialize_embedding(emb_val)

            emb_model = str(story.get("embedding_model") or "")[:80] if emb_bytes else ""
            row_sheet = str(story.get("sheet_type") or sheet_type or "")[:60]
            row_cat = str(story.get("category") or category or "")[:40]
            sources_val = story.get("sources") or story.get("source") or ""
            if isinstance(sources_val, list):
                sources_str = ", ".join(str(s) for s in sources_val if s)
            else:
                sources_str = str(sources_val)

            pub_iso = _coerce_utc_iso(
                story.get("published_at")
                or story.get("published")
                or story.get("published_parsed")
            )

            session.add(
                _SubscriberNewsHistory(
                    subscriber_id=sub,
                    sheet_type=row_sheet,
                    category=row_cat,
                    story_fingerprint=fingerprint[:64],
                    title=(title or canon_primary)[:500],
                    primary_url=(canon_primary or primary_url)[:1000],
                    member_urls_json=json.dumps(member_urls, ensure_ascii=False),
                    member_titles_json=json.dumps(member_titles, ensure_ascii=False),
                    sources=sources_str[:300],
                    raw_summary=str(story.get("raw_summary") or "")[:8000],
                    rendered_summary=str(story.get("rendered_summary") or "")[:8000],
                    embedding=emb_bytes,
                    embedding_model=emb_model,
                    published_at=pub_iso,
                    shown_at=shown_iso,
                )
            )
            inserted += 1

        if inserted:
            session.commit()
            logger.info(
                "Recorded %d seen news stor%s for subscriber '%s' (sheet=%s)",
                inserted,
                "y" if inserted == 1 else "ies",
                sub,
                sheet_type or "unknown",
            )
    return inserted


def purge_old_news_history(
    db_path: Optional[Path] = None,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    reference_time: Optional[datetime] = None,
) -> int:
    """Delete subscriber_news_history rows older than *retention_days*."""
    ref = reference_time or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    else:
        ref = ref.astimezone(timezone.utc)

    cutoff_iso = (ref - timedelta(days=max(1, retention_days))).isoformat()
    engine = _get_engine(db_path)
    with Session(engine) as session:
        result = session.execute(
            text("DELETE FROM subscriber_news_history WHERE shown_at < :cutoff"),
            {"cutoff": cutoff_iso},
        )
        count = int(getattr(result, "rowcount", 0) or 0)
        session.commit()
    logger.info("Purged %d expired subscriber_news_history rows (>%dd)", count, retention_days)
    return count


def clear_news_history(
    db_path: Optional[Path] = None,
    subscriber_id: Optional[str] = None,
) -> int:
    """Delete recorded news history rows, optionally scoped to one *subscriber_id*."""
    engine = _get_engine(db_path)
    with Session(engine) as session:
        if subscriber_id:
            sub = normalize_subscriber_id(subscriber_id)
            result = session.execute(
                text("DELETE FROM subscriber_news_history WHERE subscriber_id = :sub"),
                {"sub": sub},
            )
        else:
            result = session.execute(text("DELETE FROM subscriber_news_history"))
        count = int(getattr(result, "rowcount", 0) or 0)
        session.commit()
    logger.info("Cleared %d subscriber_news_history rows", count)
    return count


def get_news_history_stats(db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Return summary counts per subscriber and total rows in subscriber_news_history."""
    engine = _get_engine(db_path)
    with Session(engine) as session:
        total = session.query(_SubscriberNewsHistory).count()
        rows = session.execute(
            text(
                "SELECT subscriber_id, COUNT(*) AS cnt, MAX(shown_at) AS last_shown "
                "FROM subscriber_news_history GROUP BY subscriber_id ORDER BY subscriber_id"
            )
        ).fetchall()
    per_sub = {
        str(r[0]): {"count": int(r[1]), "last_shown": str(r[2] or "")}
        for r in rows
    }
    return {
        "total_entries": total,
        "subscribers": per_sub,
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Inspect and manage per-subscriber Screamsheet news history."
    )
    parser.add_argument("--stats", action="store_true", help="Display per-subscriber counts")
    parser.add_argument("--subscriber", type=str, default=None, help="Filter/inspect one subscriber ID")
    parser.add_argument("--purge", action="store_true", help="Purge entries older than retention window")
    parser.add_argument("--clear", action="store_true", help="Clear entries (all or --subscriber)")
    args = parser.parse_args()

    if args.purge:
        purged = purge_old_news_history()
        print(f"Purged {purged} news history entries older than {DEFAULT_RETENTION_DAYS} days.")
    elif args.clear:
        cleared = clear_news_history(subscriber_id=args.subscriber)
        target = f" for subscriber '{args.subscriber}'" if args.subscriber else ""
        print(f"Cleared {cleared} news history entries{target}.")
    elif args.subscriber and not args.stats:
        records = get_subscriber_seen_stories(args.subscriber)
        print(f"Seen stories for '{args.subscriber}' (last {DEFAULT_LOOKBACK_DAYS}d): {len(records)}")
        for rec in records[:25]:
            print(f"  [{rec.shown_at[:10]}] ({rec.sheet_type}) {rec.title}")
    else:
        stats = get_news_history_stats()
        print(f"Subscriber News History Stats (Database: {get_db_path()}):")
        print(f"  Total entries: {stats['total_entries']}")
        for sub_key, info in stats["subscribers"].items():
            print(f"  - {sub_key}: {info['count']} stories (last: {info['last_shown'][:19]})")
