"""Unit tests for screamsheet.db.news_history_db."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from screamsheet.db.news_history_db import (
    canonicalize_news_url,
    clear_news_history,
    compute_story_fingerprint,
    deserialize_embedding,
    get_news_history_stats,
    get_subscriber_seen_stories,
    normalize_news_title,
    normalize_subscriber_id,
    purge_old_news_history,
    record_subscriber_seen_stories,
    serialize_embedding,
)


class TestUrlAndTitleNormalization:
    def test_canonicalize_url_strips_scheme_www_trailing_slash_and_tracking(self) -> None:
        u1 = "https://www.MLB.com/news/lockout-update/?utm_source=rss&utm_medium=feed&fbclid=abc#top"
        u2 = "http://mlb.com/news/lockout-update"
        assert canonicalize_news_url(u1) == "mlb.com/news/lockout-update"
        assert canonicalize_news_url(u1) == canonicalize_news_url(u2)

    def test_canonicalize_url_preserves_meaningful_query_parameters(self) -> None:
        u = "https://example.com/article?id=9912&utm_campaign=daily&page=2"
        assert canonicalize_news_url(u) == "example.com/article?id=9912&page=2"

    def test_normalize_news_title_strips_outlet_suffix_and_punctuation(self) -> None:
        t1 = "MLB Owners Impose Lockout as CBA Expires! - ESPN"
        t2 = "MLB owners impose lockout as CBA expires | MLB.com"
        assert normalize_news_title(t1) == "mlb owners impose lockout as cba expires"
        assert normalize_news_title(t1) == normalize_news_title(t2)

    def test_normalize_subscriber_id(self) -> None:
        assert normalize_subscriber_id("  Isaac ") == "isaac"
        assert normalize_subscriber_id("Peter Martinson") == "peter_martinson"
        assert normalize_subscriber_id(None) == ""

    def test_story_fingerprint_matches_canonical_equivalents(self) -> None:
        fp1 = compute_story_fingerprint("https://www.mlb.com/news/story-1/?utm_source=x", "Headline A")
        fp2 = compute_story_fingerprint("http://mlb.com/news/story-1", "Headline B")
        assert fp1 == fp2


class TestSubscriberNewsHistoryStorage:
    def test_record_and_load_seen_stories_with_embeddings(self, tmp_path: Path) -> None:
        db_file = tmp_path / "test_news.db"
        now = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
        raw_vec = np.array([3.0, 4.0, 0.0, 0.0], dtype=np.float32)

        inserted = record_subscriber_seen_stories(
            subscriber_id="isaac",
            sheet_type="mlb_news",
            category="mlb",
            shown_at=now,
            db_path=db_file,
            stories=[
                {
                    "title": "MLB Lockout Enters Week Two",
                    "primary_url": "https://www.mlb.com/news/lockout-week-2?utm_source=rss",
                    "member_urls": [
                        "https://www.mlb.com/news/lockout-week-2",
                        "https://www.espn.com/mlb/story/_/id/123/lockout",
                    ],
                    "member_titles": [
                        "MLB Lockout Enters Week Two",
                        "Owners and MLBPA remain apart in lockout - ESPN",
                    ],
                    "sources": ["MLB.com", "ESPN"],
                    "raw_summary": "Raw multi-source cluster text.",
                    "rendered_summary": "Final rendered article summary shown to Isaac.",
                    "embedding": raw_vec,
                    "embedding_model": "gemini-embedding-001",
                    "published_at": now - timedelta(hours=4),
                }
            ],
        )
        assert inserted == 1

        records = get_subscriber_seen_stories(
            subscriber_id="isaac",
            reference_time=now + timedelta(days=1),
            db_path=db_file,
        )
        assert len(records) == 1
        rec = records[0]
        assert rec.subscriber_id == "isaac"
        assert rec.sheet_type == "mlb_news"
        assert rec.category == "mlb"
        assert "mlb.com/news/lockout-week-2" in rec.canonical_urls
        assert "espn.com/mlb/story/_/id/123/lockout" in rec.canonical_urls
        assert "owners and mlbpa remain apart in lockout" in rec.normalized_titles
        assert rec.embedding is not None
        assert rec.embedding_model == "gemini-embedding-001"
        assert np.allclose(rec.embedding, np.array([0.6, 0.8, 0.0, 0.0], dtype=np.float32), atol=1e-5)

        # Other subscribers have empty history
        assert get_subscriber_seen_stories("asher", reference_time=now, db_path=db_file) == []

    def test_lookback_window_and_purge_retention(self, tmp_path: Path) -> None:
        db_file = tmp_path / "test_retention.db"
        now = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)

        record_subscriber_seen_stories(
            subscriber_id="isaac",
            shown_at=now - timedelta(days=70),
            db_path=db_file,
            stories=[{"title": "Ancient Story", "primary_url": "https://mlb.com/ancient"}],
        )
        record_subscriber_seen_stories(
            subscriber_id="isaac",
            shown_at=now - timedelta(days=50),
            db_path=db_file,
            stories=[{"title": "50 Day Story", "primary_url": "https://mlb.com/fifty"}],
        )
        record_subscriber_seen_stories(
            subscriber_id="isaac",
            shown_at=now - timedelta(days=5),
            db_path=db_file,
            stories=[{"title": "Recent Story", "primary_url": "https://mlb.com/recent"}],
        )

        # 45-day default lookback only sees the 5-day-old story
        seen_45 = get_subscriber_seen_stories("isaac", lookback_days=45, reference_time=now, db_path=db_file)
        assert [r.title for r in seen_45] == ["Recent Story"]

        # 60-day purge deletes only the 70-day-old row
        purged = purge_old_news_history(db_path=db_file, retention_days=60, reference_time=now)
        assert purged == 1

        stats = get_news_history_stats(db_path=db_file)
        assert stats["total_entries"] == 2
        assert stats["subscribers"]["isaac"]["count"] == 2

        cleared = clear_news_history(db_path=db_file, subscriber_id="isaac")
        assert cleared == 2
        assert get_news_history_stats(db_path=db_file)["total_entries"] == 0

    def test_embedding_serialization_handles_none_and_empty(self) -> None:
        assert serialize_embedding(None) is None
        assert serialize_embedding(np.array([], dtype=np.float32)) is None
        assert deserialize_embedding(None) is None
        assert deserialize_embedding(b"") is None
