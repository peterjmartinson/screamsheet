"""Per-subscriber news novelty filtering, story-development judging, and session tracking."""
from __future__ import annotations

import contextvars
import json
import logging
import math
import os
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Set, Tuple

import numpy as np

from ..base.errors import EmptyScreamsheetError
from ..db.news_history_db import (
    DEFAULT_LOOKBACK_DAYS,
    SeenNewsRecord,
    canonicalize_news_url,
    compute_story_fingerprint,
    get_subscriber_seen_stories,
    normalize_news_title,
    normalize_subscriber_id,
    record_subscriber_seen_stories,
)
from .clustering import TopicCluster

logger = logging.getLogger("screamsheet.news.novelty")

# Cosine similarity thresholds for semantic embeddings (e.g. gemini-embedding-001)
SEMANTIC_SAME_TOPIC_THRESHOLD: float = 0.68
SEMANTIC_NEAR_DUPLICATE_THRESHOLD: float = 0.94

# Calibrated thresholds for offline lexical token/bigram cosine fallback
LEXICAL_SAME_TOPIC_THRESHOLD: float = 0.48
LEXICAL_NEAR_DUPLICATE_THRESHOLD: float = 0.88

TITLE_EXACT_MATCH_RATIO: float = 0.90

_STOP_WORDS: frozenset[str] = frozenset(
    {
        "the", "and", "for", "with", "from", "that", "this", "are", "was", "were",
        "has", "have", "had", "not", "but", "into", "over", "after", "about", "amid",
        "will", "would", "could", "should", "their", "there", "they", "them", "been",
        "being", "more", "most", "some", "what", "when", "where", "which", "while",
        "who", "whom", "whose", "why", "how", "than", "then", "also", "just", "only",
        "very", "still", "continue", "continues", "continued", "report", "reports",
        "reported", "according", "says", "said", "news", "update", "updates", "story",
    }
)


class NoUnseenNewsError(EmptyScreamsheetError):
    """Raised when a news screamsheet has zero unseen or updated stories for a subscriber."""


class SubscriberNewsSession:
    """Tracks seen history, candidate metadata, and rendered stories for one sheet generation."""

    def __init__(
        self,
        subscriber_id: Optional[str] = None,
        sheet_type: str = "",
        reference_date: Optional[datetime] = None,
        lookback_days: int = DEFAULT_LOOKBACK_DAYS,
        db_path: Optional[Path] = None,
        auto_commit: bool = True,
    ) -> None:
        self.subscriber_id: str = normalize_subscriber_id(subscriber_id)
        self.sheet_type: str = sheet_type
        self.reference_date: Optional[datetime] = reference_date
        self.lookback_days: int = lookback_days
        self.db_path: Optional[Path] = db_path
        self.auto_commit: bool = auto_commit

        self._db_seen_loaded: bool = False
        self._db_seen_records: List[SeenNewsRecord] = []
        self._in_flight_seen: List[SeenNewsRecord] = []
        self._candidate_meta_by_fp: Dict[str, Dict[str, Any]] = {}
        self._candidate_meta_by_url: Dict[str, Dict[str, Any]] = {}
        self._pending_commits: Dict[str, Dict[str, Any]] = {}
        self._committed: bool = False

    @property
    def is_active(self) -> bool:
        """Return True when subscriber history filtering/logging is enabled."""
        return bool(self.subscriber_id)

    def get_seen_records(self) -> List[SeenNewsRecord]:
        """Return previously persisted seen stories plus any in-flight rendered stories."""
        if not self.is_active:
            return []
        if not self._db_seen_loaded:
            self._db_seen_records = get_subscriber_seen_stories(
                subscriber_id=self.subscriber_id,
                lookback_days=self.lookback_days,
                reference_time=self.reference_date,
                db_path=self.db_path,
            )
            self._db_seen_loaded = True
        return list(self._in_flight_seen) + list(self._db_seen_records)

    def register_candidate(self, meta: Dict[str, Any]) -> None:
        """Cache cluster metadata (embeddings, member URLs/titles) for post-render commit."""
        if not self.is_active:
            return
        primary_url = str(meta.get("primary_url") or meta.get("link") or "")
        title = str(meta.get("title") or "")
        fp = str(meta.get("story_fingerprint") or compute_story_fingerprint(primary_url, title))
        meta_copy = dict(meta)
        meta_copy["story_fingerprint"] = fp
        self._candidate_meta_by_fp[fp] = meta_copy

        canon_url = canonicalize_news_url(primary_url)
        if canon_url:
            self._candidate_meta_by_url[canon_url] = meta_copy
        for u in meta.get("member_urls") or []:
            cu = canonicalize_news_url(u)
            if cu and cu not in self._candidate_meta_by_url:
                self._candidate_meta_by_url[cu] = meta_copy

    def mark_rendered(
        self,
        article_or_entry: Dict[str, Any],
        rendered_summary: str = "",
        sheet_type: Optional[str] = None,
        category: Optional[str] = None,
    ) -> None:
        """Stage an actually-rendered article for DB commit when the sheet succeeds."""
        if not self.is_active:
            return

        entry = article_or_entry.get("entry", article_or_entry)
        title = str(entry.get("title") or article_or_entry.get("title") or "").strip()
        link = str(
            entry.get("link")
            or entry.get("url")
            or entry.get("id")
            or article_or_entry.get("link")
            or article_or_entry.get("url")
            or ""
        ).strip()
        if not title and not link:
            return

        fp = compute_story_fingerprint(link, title)
        canon_link = canonicalize_news_url(link)

        cached = self._candidate_meta_by_fp.get(fp) or (
            self._candidate_meta_by_url.get(canon_link) if canon_link else None
        )

        reports = entry.get("reports") or []
        report_urls = [str(r.get("link") or "") for r in reports if isinstance(r, dict) and r.get("link")]
        report_titles = [str(r.get("title") or "") for r in reports if isinstance(r, dict) and r.get("title")]

        base_meta: Dict[str, Any] = dict(cached) if cached else {}
        final_fp = str(base_meta.get("story_fingerprint") or fp)

        merged_urls = list(base_meta.get("member_urls") or []) + report_urls
        if link:
            merged_urls.append(link)

        merged_titles = list(base_meta.get("member_titles") or []) + report_titles
        if title:
            merged_titles.append(title)

        raw_sum = str(
            base_meta.get("raw_summary")
            or entry.get("summary")
            or entry.get("body")
            or ""
        )
        final_rendered = str(
            rendered_summary
            or article_or_entry.get("summary")
            or ""
        )

        payload: Dict[str, Any] = {
            "story_fingerprint": final_fp,
            "title": title or str(base_meta.get("title") or ""),
            "primary_url": link or str(base_meta.get("primary_url") or ""),
            "member_urls": merged_urls,
            "member_titles": merged_titles,
            "sources": entry.get("sources") or entry.get("source") or base_meta.get("sources") or "",
            "raw_summary": raw_sum,
            "rendered_summary": final_rendered,
            "embedding": base_meta.get("embedding"),
            "embedding_model": str(base_meta.get("embedding_model") or ""),
            "published_at": (
                base_meta.get("published_at")
                or entry.get("published")
                or entry.get("published_parsed")
            ),
            "sheet_type": sheet_type or self.sheet_type,
            "category": category or str(base_meta.get("category") or ""),
        }
        self._pending_commits[final_fp] = payload

        # Also add to in-flight seen list so subsequent components on the same custom sheet deduplicate
        if not any(r.story_fingerprint == final_fp for r in self._in_flight_seen):
            c_urls = {canonicalize_news_url(u) for u in merged_urls if canonicalize_news_url(u)}
            n_titles = {normalize_news_title(t) for t in merged_titles if normalize_news_title(t)}
            self._in_flight_seen.append(
                SeenNewsRecord(
                    id=-len(self._in_flight_seen) - 1,
                    subscriber_id=self.subscriber_id,
                    sheet_type=str(payload["sheet_type"] or ""),
                    category=str(payload["category"] or ""),
                    story_fingerprint=final_fp,
                    title=str(payload["title"]),
                    primary_url=canonicalize_news_url(str(payload["primary_url"])),
                    canonical_urls=c_urls,
                    normalized_titles=n_titles,
                    sources=str(payload["sources"]),
                    raw_summary=raw_sum,
                    rendered_summary=final_rendered,
                    embedding=payload["embedding"],
                    embedding_model=str(payload["embedding_model"]),
                    published_at=None,
                    shown_at=(self.reference_date or datetime.now(timezone.utc)).isoformat(),
                )
            )

    def commit(self) -> int:
        """Persist all staged rendered stories for this sheet to SQLite."""
        if not self.is_active or self._committed or not self._pending_commits:
            return 0
        stories = list(self._pending_commits.values())
        count = record_subscriber_seen_stories(
            subscriber_id=self.subscriber_id,
            stories=stories,
            sheet_type=self.sheet_type,
            shown_at=self.reference_date,
            db_path=self.db_path,
        )
        self._committed = True
        return count


_ACTIVE_NEWS_SESSION: contextvars.ContextVar[Optional[SubscriberNewsSession]] = (
    contextvars.ContextVar("screamsheet_active_news_session", default=None)
)


def get_active_news_session() -> Optional[SubscriberNewsSession]:
    """Return the active :class:`SubscriberNewsSession` for the current execution context, if any."""
    return _ACTIVE_NEWS_SESSION.get()


@contextmanager
def subscriber_news_session(
    subscriber_id: Optional[str],
    sheet_type: str = "",
    reference_date: Optional[datetime] = None,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    db_path: Optional[Path] = None,
    auto_commit: bool = True,
) -> Iterator[SubscriberNewsSession]:
    """Context manager binding a per-subscriber news session to a sheet run.

    Commits rendered stories automatically when the block exits without raising an exception.
    """
    session = SubscriberNewsSession(
        subscriber_id=subscriber_id,
        sheet_type=sheet_type,
        reference_date=reference_date,
        lookback_days=lookback_days,
        db_path=db_path,
        auto_commit=auto_commit,
    )
    token = _ACTIVE_NEWS_SESSION.set(session)
    try:
        yield session
    except Exception:
        raise
    else:
        if auto_commit:
            session.commit()
    finally:
        _ACTIVE_NEWS_SESSION.reset(token)


# ---------------------------------------------------------------------------
# Lexical & Timestamp Helpers
# ---------------------------------------------------------------------------


def _extract_content_features(text: str) -> Dict[str, float]:
    """Extract TF-weighted content tokens and bigrams for offline similarity fallback."""
    lowered = re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()
    if not lowered:
        return {}
    raw_words = [
        w
        for w in lowered.split()
        if (len(w) >= 3 or w.isdigit()) and w not in _STOP_WORDS
    ]
    if not raw_words:
        return {}
    counts: Dict[str, float] = {}
    for w in raw_words:
        counts[w] = counts.get(w, 0.0) + 1.0
    for i in range(len(raw_words) - 1):
        bg = f"{raw_words[i]}_{raw_words[i + 1]}"
        counts[bg] = counts.get(bg, 0.0) + 1.2
    return {k: 1.0 + math.log(v) for k, v in counts.items()}


def _lexical_topic_similarity(
    cand_title: str,
    cand_summary: str,
    rec: SeenNewsRecord,
) -> float:
    """Compute a [0, 1] lexical topic similarity score between a candidate and a SeenNewsRecord."""
    cand_feats = _extract_content_features(f"{cand_title} {cand_title} {cand_summary}")
    rec_text = f"{rec.title} {rec.title} {rec.raw_summary or rec.rendered_summary}"
    rec_feats = _extract_content_features(rec_text)

    cosine = 0.0
    if cand_feats and rec_feats:
        shared = set(cand_feats.keys()) & set(rec_feats.keys())
        if shared:
            dot = sum(cand_feats[k] * rec_feats[k] for k in shared)
            norm_a = math.sqrt(sum(v * v for v in cand_feats.values()))
            norm_b = math.sqrt(sum(v * v for v in rec_feats.values()))
            if norm_a > 0.0 and norm_b > 0.0:
                cosine = dot / (norm_a * norm_b)

    norm_cand_title = normalize_news_title(cand_title)
    title_sim = 0.0
    if norm_cand_title and rec.normalized_titles:
        title_sim = max(
            SequenceMatcher(None, norm_cand_title, t).ratio()
            for t in rec.normalized_titles
        )

    return max(cosine, 0.65 * cosine + 0.35 * title_sim)


def _article_datetime_utc(article: Dict[str, Any]) -> Optional[datetime]:
    """Extract a UTC-aware publication datetime from an article dict if present."""
    pub = article.get("published")
    if isinstance(pub, datetime):
        return pub.astimezone(timezone.utc) if pub.tzinfo else pub.replace(tzinfo=timezone.utc)
    if isinstance(pub, str) and pub.strip():
        try:
            dt = datetime.fromisoformat(pub.strip().replace("Z", "+00:00"))
            return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    pub_parsed = article.get("published_parsed")
    if pub_parsed is not None and hasattr(pub_parsed, "__getitem__"):
        try:
            return datetime(
                int(pub_parsed[0]),
                int(pub_parsed[1]),
                int(pub_parsed[2]),
                int(pub_parsed[3]),
                int(pub_parsed[4]),
                int(pub_parsed[5]),
                tzinfo=timezone.utc,
            )
        except Exception:
            pass
    return None


def _parse_iso_utc(iso_str: Optional[str]) -> Optional[datetime]:
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _has_newer_publication(articles: Sequence[Dict[str, Any]], rec: SeenNewsRecord) -> bool:
    """Return True if any candidate article was published strictly after the prior story was shown/published."""
    ref_dt = _parse_iso_utc(rec.shown_at) or _parse_iso_utc(rec.published_at)
    if ref_dt is None:
        return False
    for a in articles:
        adt = _article_datetime_utc(a)
        if adt is not None and adt > ref_dt:
            return True
    return False


def _parse_judge_json(raw_response: str) -> Optional[Tuple[bool, str]]:
    """Parse ``{"is_development": bool, "reason": str}`` from an LLM response string."""
    if not raw_response:
        return None
    cleaned = raw_response.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        parsed = json.loads(cleaned[start : end + 1])
        if not isinstance(parsed, dict) or "is_development" not in parsed:
            return None
        val = parsed["is_development"]
        if isinstance(val, str):
            is_dev = val.strip().lower() in ("true", "yes", "1")
        else:
            is_dev = bool(val)
        reason = str(parsed.get("reason") or "").strip()
        return is_dev, reason
    except Exception:
        return None


def _heuristic_development_check(
    prior_records: Sequence[SeenNewsRecord],
    candidate_articles: Sequence[Dict[str, Any]],
    similarity: float,
) -> Tuple[bool, str]:
    """Deterministic offline fallback when no LLM credentials are configured."""
    prior_tokens: Set[str] = set()
    prior_numbers: Set[str] = set()
    for rec in prior_records:
        combined = f"{rec.title} {rec.raw_summary} {rec.rendered_summary}".lower()
        words = [
            w
            for w in re.findall(r"\b[a-z0-9]{3,}\b|\b\d+\b", combined)
            if w not in _STOP_WORDS
        ]
        prior_tokens.update(words)
        prior_numbers.update(re.findall(r"\b\d+\b", combined))

    cand_text = " ".join(
        f"{a.get('title', '')} {a.get('summary', '') or a.get('body', '')}"
        for a in candidate_articles
    ).lower()
    cand_words = {
        w
        for w in re.findall(r"\b[a-z0-9]{3,}\b|\b\d+\b", cand_text)
        if w not in _STOP_WORDS
    }
    cand_numbers = set(re.findall(r"\b\d+\b", cand_text))

    if not cand_words:
        return False, "Offline heuristic: candidate lacks substantive content tokens."

    novel_words = cand_words - prior_tokens
    novel_ratio = len(novel_words) / max(1, len(cand_words))
    novel_numbers = cand_numbers - prior_numbers

    if similarity >= 0.85 and novel_ratio < 0.45:
        return False, f"Offline heuristic: high overlap (sim={similarity:.2f}, novel={novel_ratio:.2f})."
    if novel_ratio >= 0.50 and (len(novel_words) >= 8 or len(novel_numbers) >= 2):
        return True, f"Offline heuristic: substantial new facts (novel_ratio={novel_ratio:.2f})."
    return False, f"Offline heuristic: insufficient novel facts (novel_ratio={novel_ratio:.2f})."


# ---------------------------------------------------------------------------
# 3-Stage SubscriberNewsFilter
# ---------------------------------------------------------------------------


class SubscriberNewsFilter:
    """Filters ranked TopicClusters against a subscriber's seen news history.

    Stages:
      1. Exact canonical URL and normalized-title match across cluster member reports.
      2. Semantic vector cosine similarity (with lexical fallback when offline).
      3. Cached LLM Story-Development Judge for candidates in the same-topic band.
    """

    def __init__(
        self,
        session: Optional[SubscriberNewsSession] = None,
        judge_summarizer: Optional[Any] = None,
        same_topic_threshold: float = SEMANTIC_SAME_TOPIC_THRESHOLD,
        near_duplicate_threshold: float = SEMANTIC_NEAR_DUPLICATE_THRESHOLD,
    ) -> None:
        self.session = session if session is not None else get_active_news_session()
        self._judge_summarizer = judge_summarizer
        self.same_topic_threshold = same_topic_threshold
        self.near_duplicate_threshold = near_duplicate_threshold
        self._scrape_cache: Dict[str, str] = {}

    def _get_judge(self) -> Any:
        if self._judge_summarizer is not None:
            return self._judge_summarizer
        from ..llm.summarizers import NewsDevelopmentJudgeSummarizer

        self._judge_summarizer = NewsDevelopmentJudgeSummarizer(
            gemini_api_key=os.getenv("GEMINI_API_KEY"),
            grok_api_key=os.getenv("GROK_API_KEY"),
        )
        return self._judge_summarizer

    def _is_article_seen(
        self,
        article: Dict[str, Any],
        url_index: Dict[str, List[SeenNewsRecord]],
        title_index: List[Tuple[str, SeenNewsRecord]],
    ) -> List[SeenNewsRecord]:
        """Return matching SeenNewsRecords if *article* matches an already-seen URL or title."""
        matches: List[SeenNewsRecord] = []
        seen_ids: Set[int] = set()

        raw_url = str(article.get("link") or article.get("url") or article.get("id") or "")
        canon_url = canonicalize_news_url(raw_url)
        if canon_url and canon_url in url_index:
            for rec in url_index[canon_url]:
                if rec.id not in seen_ids:
                    seen_ids.add(rec.id)
                    matches.append(rec)

        norm_title = normalize_news_title(article.get("title"))
        if norm_title:
            for seen_t, rec in title_index:
                if rec.id in seen_ids:
                    continue
                if norm_title == seen_t or (
                    len(norm_title) >= 12
                    and len(seen_t) >= 12
                    and SequenceMatcher(None, norm_title, seen_t).ratio() >= TITLE_EXACT_MATCH_RATIO
                ):
                    seen_ids.add(rec.id)
                    matches.append(rec)

        return matches

    def _rank_similar_records(
        self,
        cluster: TopicCluster,
        seen_records: Sequence[SeenNewsRecord],
    ) -> Tuple[float, List[SeenNewsRecord], bool]:
        """Find the highest-similarity prior stories for *cluster*.

        Returns:
            ``(best_similarity, top_matching_records, used_semantic_vectors)``
        """
        if not seen_records:
            return 0.0, [], False

        scored: List[Tuple[float, SeenNewsRecord, bool]] = []

        # Batch NumPy dot product for records sharing the same embedding model & dimension
        c_vec = cluster.embedding
        c_model = cluster.embedding_model
        vec_indices: List[int] = []
        if c_vec is not None and c_model:
            c_vec_1d = np.asarray(c_vec, dtype=np.float32).reshape(-1)
            dim = c_vec_1d.shape[0]
            for idx, rec in enumerate(seen_records):
                if (
                    rec.embedding is not None
                    and rec.embedding_model == c_model
                    and rec.embedding.shape[0] == dim
                ):
                    vec_indices.append(idx)

        vec_sims: Dict[int, float] = {}
        if vec_indices and c_vec is not None:
            mat = np.vstack([seen_records[idx].embedding for idx in vec_indices])  # type: ignore[misc]
            dots = mat @ np.asarray(c_vec, dtype=np.float32).reshape(-1)
            for pos, idx in enumerate(vec_indices):
                vec_sims[idx] = float(dots[pos])

        for idx, rec in enumerate(seen_records):
            if idx in vec_sims:
                scored.append((vec_sims[idx], rec, True))
            else:
                lex_sim = _lexical_topic_similarity(
                    cluster.topic,
                    cluster.combined_summary,
                    rec,
                )
                scored.append((lex_sim, rec, False))

        scored.sort(key=lambda item: item[0], reverse=True)
        best_sim, _, best_used_vec = scored[0]
        threshold = (
            self.same_topic_threshold if best_used_vec else LEXICAL_SAME_TOPIC_THRESHOLD
        )
        top_matches = [rec for sim, rec, _ in scored if sim >= threshold][:2]
        if not top_matches:
            top_matches = [scored[0][1]]
        return best_sim, top_matches, best_used_vec

    def _enrich_for_judge(
        self,
        articles: List[Dict[str, Any]],
        body_scraper: Optional[Callable[[str], str]],
    ) -> None:
        """Scrape article body paragraphs for thin teasers before calling the LLM Judge."""
        if body_scraper is None:
            return
        scraped_count = 0
        for art in articles:
            if scraped_count >= 3:
                break
            summary = str(art.get("summary") or art.get("body") or "").strip()
            if len(summary.split()) >= 45:
                continue
            url = str(art.get("link") or art.get("url") or "").strip()
            if not url:
                continue
            if url not in self._scrape_cache:
                try:
                    self._scrape_cache[url] = body_scraper(url) or ""
                except Exception:
                    self._scrape_cache[url] = ""
            scraped_text = self._scrape_cache[url]
            if scraped_text:
                if "body" in art and "summary" not in art:
                    art["body"] = scraped_text
                else:
                    art["summary"] = scraped_text
                scraped_count += 1

    def _judge_story_development(
        self,
        prior_records: Sequence[SeenNewsRecord],
        candidate_articles: List[Dict[str, Any]],
        similarity: float,
        body_scraper: Optional[Callable[[str], str]] = None,
    ) -> Tuple[bool, str]:
        """Ask the cached LLM Story-Development Judge whether candidate_articles advance the story."""
        self._enrich_for_judge(candidate_articles, body_scraper)

        judge = self._get_judge()
        has_llm = (
            getattr(judge, "llm_gemini", None) is not None
            or getattr(judge, "llm_grok", None) is not None
        )
        if not has_llm:
            return _heuristic_development_check(prior_records, candidate_articles, similarity)

        prior_payload = [
            {
                "shown_at": (rec.shown_at or "")[:19],
                "title": rec.title,
                "summary": rec.comparison_summary[:1800],
            }
            for rec in prior_records[:2]
        ]
        cand_payload = []
        for a in candidate_articles[:4]:
            pub_dt = _article_datetime_utc(a)
            cand_payload.append(
                {
                    "source": str(a.get("source") or ""),
                    "published": pub_dt.isoformat() if pub_dt else "",
                    "title": str(a.get("title") or ""),
                    "summary": str(a.get("summary") or a.get("body") or "")[:1800],
                }
            )

        llm_choice = "gemini" if getattr(judge, "llm_gemini", None) is not None else "grok"
        try:
            raw_resp = judge.generate_summary(
                llm_choice=llm_choice,
                data={
                    "title": cand_payload[0]["title"] if cand_payload else "story_check",
                    "prior_stories": prior_payload,
                    "candidate_reports": cand_payload,
                },
            )
            parsed = _parse_judge_json(str(raw_resp))
            if parsed is not None:
                return parsed
            logger.warning("Unparseable judge response (%r); falling back to heuristic.", str(raw_resp)[:120])
        except Exception as exc:
            logger.warning("Story-development judge failed (%s); falling back to heuristic.", exc)

        return _heuristic_development_check(prior_records, candidate_articles, similarity)

    def _register_cluster_in_session(
        self,
        cluster: TopicCluster,
        category: str = "",
    ) -> None:
        if self.session is None or not self.session.is_active:
            return
        member_urls = [
            str(a.get("link") or a.get("url") or "")
            for a in cluster.articles
            if a.get("link") or a.get("url")
        ]
        member_titles = [
            str(a.get("title") or "")
            for a in cluster.articles
            if a.get("title")
        ]
        pub_val: Any = cluster.published
        if pub_val is None and cluster.articles:
            pub_val = cluster.articles[0].get("published") or cluster.articles[0].get("published_parsed")

        self.session.register_candidate(
            {
                "story_fingerprint": compute_story_fingerprint(cluster.primary_link, cluster.topic),
                "title": cluster.topic,
                "primary_url": cluster.primary_link,
                "member_urls": member_urls,
                "member_titles": member_titles,
                "sources": cluster.sources,
                "raw_summary": cluster.combined_summary,
                "embedding": cluster.embedding,
                "embedding_model": cluster.embedding_model,
                "published_at": pub_val,
                "category": category,
            }
        )

    def select_novel_clusters(
        self,
        clusters: Sequence[TopicCluster],
        max_articles: int,
        category: str = "",
        body_scraper: Optional[Callable[[str], str]] = None,
    ) -> List[TopicCluster]:
        """Return up to *max_articles* unseen or genuinely updated clusters for the active subscriber."""
        if max_articles <= 0 or not clusters:
            return []

        if self.session is None or not self.session.is_active:
            return list(clusters[:max_articles])

        seen_records = self.session.get_seen_records()
        if not seen_records:
            selected = list(clusters[:max_articles])
            for c in selected:
                self._register_cluster_in_session(c, category=category)
            return selected

        # Build Stage 1 indexes
        url_index: Dict[str, List[SeenNewsRecord]] = {}
        title_index: List[Tuple[str, SeenNewsRecord]] = []
        for rec in seen_records:
            for cu in rec.canonical_urls:
                url_index.setdefault(cu, []).append(rec)
            for nt in rec.normalized_titles:
                title_index.append((nt, rec))

        sub_id = self.session.subscriber_id
        accepted: List[TopicCluster] = []

        for cluster in clusters:
            if len(accepted) >= max_articles:
                break

            unseen_articles: List[Dict[str, Any]] = []
            direct_prior_matches: List[SeenNewsRecord] = []
            direct_prior_ids: Set[int] = set()

            for art in cluster.articles:
                art_copy = dict(art)
                matched_recs = self._is_article_seen(art_copy, url_index, title_index)
                if matched_recs:
                    for mr in matched_recs:
                        if mr.id not in direct_prior_ids:
                            direct_prior_ids.add(mr.id)
                            direct_prior_matches.append(mr)
                else:
                    unseen_articles.append(art_copy)

            # Stage 1a: Every report in the cluster has already been shown to this subscriber
            if not unseen_articles:
                logger.info(
                    "Suppressed seen story for '%s': '%s' (all %d report(s) already seen)",
                    sub_id,
                    cluster.topic[:70],
                    len(cluster.articles),
                )
                continue

            # Stage 1b: Mixed cluster (contains old seen URLs + new unseen URLs on the same topic)
            if direct_prior_matches:
                is_dev, reason = self._judge_story_development(
                    prior_records=direct_prior_matches,
                    candidate_articles=unseen_articles,
                    similarity=0.90,
                    body_scraper=body_scraper,
                )
                if not is_dev:
                    logger.info(
                        "Suppressed mixed-cluster repeat for '%s': '%s' (%s)",
                        sub_id,
                        cluster.topic[:70],
                        reason,
                    )
                    continue

                # Promote freshest unseen report headline/link while keeping full report context
                lead = unseen_articles[0]
                promoted = TopicCluster(
                    topic=str(lead.get("title") or cluster.topic),
                    articles=unseen_articles + [a for a in cluster.articles if a not in unseen_articles],
                    score=cluster.score,
                    primary_link=str(lead.get("link") or cluster.primary_link),
                    published=lead.get("published") if isinstance(lead.get("published"), datetime) else cluster.published,
                    embedding=cluster.embedding,
                    embedding_model=cluster.embedding_model,
                )
                logger.info(
                    "Accepted story development for '%s': '%s' (%s)",
                    sub_id,
                    promoted.topic[:70],
                    reason,
                )
                self._register_cluster_in_session(promoted, category=category)
                accepted.append(promoted)
                continue

            # Stage 2: Vector cosine similarity (or offline lexical similarity)
            best_sim, top_priors, used_vec = self._rank_similar_records(cluster, seen_records)
            same_thresh = self.same_topic_threshold if used_vec else LEXICAL_SAME_TOPIC_THRESHOLD
            dup_thresh = self.near_duplicate_threshold if used_vec else LEXICAL_NEAR_DUPLICATE_THRESHOLD

            if best_sim < same_thresh:
                self._register_cluster_in_session(cluster, category=category)
                accepted.append(cluster)
                continue

            if best_sim >= dup_thresh and not _has_newer_publication(unseen_articles, top_priors[0]):
                logger.info(
                    "Suppressed near-duplicate story for '%s': '%s' (sim=%.2f vs '%s')",
                    sub_id,
                    cluster.topic[:70],
                    best_sim,
                    top_priors[0].title[:60],
                )
                continue

            # Stage 3: Same ongoing topic — invoke cached LLM Story-Development Judge
            is_dev, reason = self._judge_story_development(
                prior_records=top_priors,
                candidate_articles=unseen_articles,
                similarity=best_sim,
                body_scraper=body_scraper,
            )
            if not is_dev:
                logger.info(
                    "Suppressed repeat topic for '%s': '%s' (sim=%.2f; %s)",
                    sub_id,
                    cluster.topic[:70],
                    best_sim,
                    reason,
                )
                continue

            updated_cluster = TopicCluster(
                topic=cluster.topic,
                articles=unseen_articles,
                score=cluster.score,
                primary_link=cluster.primary_link,
                published=cluster.published,
                embedding=cluster.embedding,
                embedding_model=cluster.embedding_model,
            )
            logger.info(
                "Accepted story development for '%s': '%s' (sim=%.2f; %s)",
                sub_id,
                updated_cluster.topic[:70],
                best_sim,
                reason,
            )
            self._register_cluster_in_session(updated_cluster, category=category)
            accepted.append(updated_cluster)

        return accepted

    def filter_french_articles(
        self,
        articles: Sequence[Dict[str, str]],
    ) -> List[Dict[str, str]]:
        """Filter scraped French MLB articles against the active subscriber's seen history."""
        if not articles:
            return []
        if self.session is None or not self.session.is_active:
            return list(articles)

        seen_records = self.session.get_seen_records()
        if not seen_records:
            for art in articles:
                self.session.register_candidate(
                    {
                        "title": art.get("title", ""),
                        "primary_url": art.get("url", ""),
                        "member_urls": [art.get("url", "")] if art.get("url") else [],
                        "member_titles": [art.get("title", "")] if art.get("title") else [],
                        "sources": art.get("source", ""),
                        "raw_summary": art.get("body", ""),
                        "category": "mlb",
                    }
                )
            return list(articles)

        url_index: Dict[str, List[SeenNewsRecord]] = {}
        title_index: List[Tuple[str, SeenNewsRecord]] = []
        for rec in seen_records:
            for cu in rec.canonical_urls:
                url_index.setdefault(cu, []).append(rec)
            for nt in rec.normalized_titles:
                title_index.append((nt, rec))

        novel: List[Dict[str, str]] = []
        for art in articles:
            if self._is_article_seen(art, url_index, title_index):
                logger.info(
                    "Suppressed seen French MLB article for '%s': '%s'",
                    self.session.subscriber_id,
                    (art.get("title") or "")[:70],
                )
                continue
            lex_matches = [
                (
                    _lexical_topic_similarity(art.get("title", ""), art.get("body", ""), rec),
                    rec,
                )
                for rec in seen_records
            ]
            lex_matches.sort(key=lambda x: x[0], reverse=True)
            best_sim, best_rec = lex_matches[0]
            if best_sim >= LEXICAL_SAME_TOPIC_THRESHOLD:
                is_dev, reason = self._judge_story_development(
                    prior_records=[best_rec],
                    candidate_articles=[dict(art)],
                    similarity=best_sim,
                )
                if not is_dev:
                    logger.info(
                        "Suppressed repeat French MLB topic for '%s': '%s' (%s)",
                        self.session.subscriber_id,
                        (art.get("title") or "")[:70],
                        reason,
                    )
                    continue

            self.session.register_candidate(
                {
                    "title": art.get("title", ""),
                    "primary_url": art.get("url", ""),
                    "member_urls": [art.get("url", "")] if art.get("url") else [],
                    "member_titles": [art.get("title", "")] if art.get("title") else [],
                    "sources": art.get("source", ""),
                    "raw_summary": art.get("body", ""),
                    "category": "mlb",
                }
            )
            novel.append(art)

        return novel
