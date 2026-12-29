"""Wrong Hands comic strip provider backed by wronghands1.com RSS feeds.

Note: comicsrss.com halted GoComics-syndicated feeds (including wrong-hands.rss)
in June 2025. John Atkinson publishes Wrong Hands directly on WordPress at
https://wronghands1.com/feed/ (with archive pagination via ``?paged=N``).

This provider:
  - Fetches the official Wrong Hands RSS feed (and supports standard ComicRSS
    ``<description><img .../></description>`` feeds if a custom ``feed_url`` is given).
  - Always prioritizes the newest unseen strip so brand-new posts appear the
    next morning, while walking back through unseen archive strips on days
    between new publications (tracked in ``screamsheet.db`` via ``comics_db``).
  - Reuses the selected strip when regenerated on the same calendar day.
"""
from __future__ import annotations

import html
import json
import logging
import re
from datetime import date as dt_date, datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import feedparser  # type: ignore[import-untyped]
import requests  # type: ignore[import-untyped]
from bs4 import BeautifulSoup
from PIL import Image as PILImage

from ..db.comics_db import get_seen_strip_dates, record_strip
from .gocomics_provider import DEFAULT_COMICS_CACHE_DIR

logger = logging.getLogger("screamsheet.comics.wronghands")

WRONG_HANDS_FEED_URL = "https://wronghands1.com/feed/"
WRONG_HANDS_USER_AGENT = "screamsheet/1.0 (+https://github.com/peterjmartinson/screamsheet)"

_IGNORED_IMAGE_SUBSTRINGS = (
    "gravatar.com",
    "wp-includes/images/smilies",
    "s.w.org/images/core/emoji",
    "pixel.wp.com",
    "feeds.feedburner.com",
)

_URL_DATE_RE = re.compile(r"/(\d{4})/(\d{2})/(\d{2})(?:/|$)")


def _is_candidate_comic_image(url: str) -> bool:
    if not url or not url.startswith(("http://", "https://")):
        return False
    low = url.lower()
    return not any(bad in low for bad in _IGNORED_IMAGE_SUBSTRINGS)


def _clean_comic_image_url(url: str) -> str:
    """Strip WordPress width-downscaling query params (e.g. ``?w=604``) for full-res originals."""
    if "/wp-content/uploads/" in url and "?" in url:
        return url.split("?", 1)[0]
    return url


def extract_comic_image_url(entry: Any) -> Optional[str]:
    """Extract the primary comic image URL from a WordPress or ComicRSS feed entry."""
    html_blobs: List[str] = []
    content_list = entry.get("content") if hasattr(entry, "get") else getattr(entry, "content", None)
    if isinstance(content_list, list):
        for item in content_list:
            val = item.get("value", "") if isinstance(item, dict) else getattr(item, "value", "")
            if val:
                html_blobs.append(str(val))

    for field in ("summary", "description"):
        val = entry.get(field, "") if hasattr(entry, "get") else getattr(entry, field, "")
        if val:
            html_blobs.append(str(val))

    for blob in html_blobs:
        soup = BeautifulSoup(blob, "html.parser")
        for img in soup.find_all("img"):
            src = str(img.get("src") or "").strip()
            if _is_candidate_comic_image(src):
                return _clean_comic_image_url(src)

    media_list = (
        entry.get("media_content")
        if hasattr(entry, "get")
        else getattr(entry, "media_content", None)
    )
    if isinstance(media_list, list):
        for media in media_list:
            m_url = str(
                (media.get("url") if isinstance(media, dict) else getattr(media, "url", "")) or ""
            ).strip()
            if _is_candidate_comic_image(m_url):
                return _clean_comic_image_url(m_url)

    return None


def extract_entry_strip_date(entry: Any, used_dates_on_feed: Optional[Set[str]] = None) -> Optional[str]:
    """Derive a stable <=20-char strip date key (``YYYY-MM-DD``) for DB seen-tracking."""
    base_date = ""
    link = str((entry.get("link") if hasattr(entry, "get") else getattr(entry, "link", "")) or "")
    m = _URL_DATE_RE.search(link)
    if m:
        base_date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"

    if not base_date:
        pub_parsed = (
            entry.get("published_parsed") or entry.get("updated_parsed")
            if hasattr(entry, "get")
            else getattr(entry, "published_parsed", None)
        )
        if pub_parsed and len(pub_parsed) >= 3:
            base_date = f"{int(pub_parsed[0]):04d}-{int(pub_parsed[1]):02d}-{int(pub_parsed[2]):02d}"

    if not base_date:
        return None

    key = base_date
    if used_dates_on_feed is not None:
        suffix = 2
        while key in used_dates_on_feed:
            key = f"{base_date}_{suffix}"
            suffix += 1
        used_dates_on_feed.add(key)

    return key[:20]


def _build_paged_feed_url(feed_url: str, page: int) -> str:
    if page <= 1:
        return feed_url
    parsed = urlparse(feed_url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query["paged"] = str(page)
    return urlunparse(parsed._replace(query=urlencode(query)))


class WrongHandsProvider:
    """Fetches unseen Wrong Hands comics by John Atkinson via RSS."""

    def __init__(
        self,
        date: Optional[datetime] = None,
        db_path: Optional[Path] = None,
        cache_dir: Optional[Path] = None,
        feed_url: str = WRONG_HANDS_FEED_URL,
        max_pages: int = 15,
        timeout: int = 15,
    ) -> None:
        self.endpoint = "wronghands"
        self.display_title = "Wrong Hands"
        self.date = date
        self.db_path = db_path
        self.cache_dir = cache_dir or DEFAULT_COMICS_CACHE_DIR
        self.feed_url = feed_url
        self.max_pages = max(1, max_pages)
        self.timeout = timeout

    def _daily_manifest_path(self, run_day: dt_date) -> Path:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        return self.cache_dir / f"wronghands_daily_{run_day.strftime('%Y-%m-%d')}.json"

    def _strip_cache_path(self, strip_key: str) -> Path:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        safe_key = re.sub(r"[^a-zA-Z0-9_-]", "_", strip_key)
        return self.cache_dir / f"wronghands_{safe_key}.png"

    def _fetch_feed_entries(self, page: int) -> List[Any]:
        url = _build_paged_feed_url(self.feed_url, page)
        try:
            resp = requests.get(
                url,
                headers={"User-Agent": WRONG_HANDS_USER_AGENT},
                timeout=self.timeout,
            )
            if resp.status_code != 200 or not resp.text:
                return []
            parsed = feedparser.parse(resp.text)
            return list(getattr(parsed, "entries", []) or [])
        except Exception as exc:
            logger.warning("Failed to fetch Wrong Hands RSS page %d (%s): %s", page, url, exc)
            return []

    def _download_strip(
        self,
        strip_key: str,
        img_url: str,
        page_url: str,
        post_title: str,
    ) -> Optional[Dict[str, Any]]:
        local_path = self._strip_cache_path(strip_key)
        if not (local_path.exists() and local_path.stat().st_size > 0):
            try:
                resp = requests.get(
                    img_url,
                    headers={"User-Agent": WRONG_HANDS_USER_AGENT},
                    timeout=self.timeout,
                )
                if resp.status_code != 200 or not resp.content:
                    return None
                with PILImage.open(BytesIO(resp.content)) as pil_img:
                    if pil_img.size[0] <= 0 or pil_img.size[1] <= 0:
                        return None
                    pil_img.save(local_path, format="PNG")
            except Exception as exc:
                logger.warning("Failed to download Wrong Hands image %s: %s", img_url, exc)
                return None

        clean_post_title = html.unescape(post_title or "").strip()
        if clean_post_title and not clean_post_title.lower().startswith("wrong hands"):
            full_title = f"Wrong Hands \u2014 {clean_post_title}"
        else:
            full_title = clean_post_title or self.display_title

        return {
            "endpoint": self.endpoint,
            "title": full_title,
            "strip_title": clean_post_title or self.display_title,
            "date": strip_key,
            "img": img_url,
            "url": page_url or img_url,
            "local_path": str(local_path),
        }

    def get_comic(self, date: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
        """Select, download, cache, and record the newest unseen Wrong Hands comic."""
        ref_dt = date or self.date or datetime.now()
        run_day = ref_dt.date() if isinstance(ref_dt, datetime) else ref_dt

        # 1. Reuse today's already-selected strip if re-running on the same calendar day
        manifest_path = self._daily_manifest_path(run_day)
        if manifest_path.exists():
            try:
                cached_meta = json.loads(manifest_path.read_text(encoding="utf-8"))
                lp = cached_meta.get("local_path")
                if lp and Path(lp).exists() and Path(lp).stat().st_size > 0:
                    return cached_meta
            except Exception:
                pass

        try:
            seen_dates = get_seen_strip_dates(self.endpoint, db_path=self.db_path)
        except Exception:
            seen_dates = set()

        used_keys: Set[str] = set()
        first_valid_fallback: Optional[tuple[str, str, str, str]] = None

        # 2. Walk RSS pages newest-first; serve the freshest unseen strip
        for page in range(1, self.max_pages + 1):
            entries = self._fetch_feed_entries(page)
            if not entries:
                break

            for entry in entries:
                raw_title = str(
                    (entry.get("title") if hasattr(entry, "get") else getattr(entry, "title", "")) or ""
                ).strip()
                if "no more comics from gocomics" in raw_title.lower():
                    continue

                img_url = extract_comic_image_url(entry)
                if not img_url:
                    continue

                strip_key = extract_entry_strip_date(entry, used_dates_on_feed=used_keys)
                if not strip_key:
                    continue

                page_url = str(
                    (entry.get("link") if hasattr(entry, "get") else getattr(entry, "link", "")) or ""
                ).strip()

                if first_valid_fallback is None:
                    first_valid_fallback = (strip_key, img_url, page_url, raw_title)

                if strip_key in seen_dates:
                    continue

                strip_data = self._download_strip(strip_key, img_url, page_url, raw_title)
                if strip_data:
                    try:
                        record_strip(strip_data, db_path=self.db_path)
                    except Exception as exc:
                        logger.warning("Failed to record Wrong Hands strip in DB: %s", exc)
                    try:
                        manifest_path.write_text(json.dumps(strip_data, indent=2), encoding="utf-8")
                    except Exception:
                        pass
                    return strip_data

        # 3. Fallback if every reachable archive page has been seen
        if first_valid_fallback is not None:
            return self._download_strip(*first_valid_fallback)

        return None
