"""GoComics data provider using the `comics` Python package (with HTTP fallback).

Supports syndicated comic strips such as "Calvin and Hobbes" (`calvinandhobbes`)
and "Peanuts" (`peanuts`), caching downloaded strips locally and tracking seen
dates in screamsheet.db.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import requests  # type: ignore[import-untyped]
from bs4 import BeautifulSoup

from ..db.comics_db import get_seen_strip_dates, record_strip

logger = logging.getLogger("screamsheet.comics.provider")

DEFAULT_COMICS_CACHE_DIR = Path.home() / ".cache" / "screamsheet" / "comics"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

# Friendly names / aliases -> (GoComics endpoint slug, canonical display title)
KNOWN_COMICS: Dict[str, Tuple[str, str]] = {
    "calvinandhobbes": ("calvinandhobbes", "Calvin and Hobbes"),
    "calvin and hobbes": ("calvinandhobbes", "Calvin and Hobbes"),
    "calvin & hobbes": ("calvinandhobbes", "Calvin and Hobbes"),
    "calvin_and_hobbes": ("calvinandhobbes", "Calvin and Hobbes"),
    "calvin-and-hobbes": ("calvinandhobbes", "Calvin and Hobbes"),
    "peanuts": ("peanuts", "Peanuts"),
    "peanutsclassics": ("peanuts-classics", "Peanuts Classics"),
    "peanuts classics": ("peanuts-classics", "Peanuts Classics"),
    "peanuts-classics": ("peanuts-classics", "Peanuts Classics"),
    "peanuts_classics": ("peanuts-classics", "Peanuts Classics"),
    "garfield": ("garfield", "Garfield"),
    "foxtrot": ("foxtrot", "FoxTrot"),
    "pearlsbeforeswine": ("pearlsbeforeswine", "Pearls Before Swine"),
    "pearls before swine": ("pearlsbeforeswine", "Pearls Before Swine"),
    "wronghands": ("wronghands", "Wrong Hands"),
    "wrong hands": ("wronghands", "Wrong Hands"),
    "wrong-hands": ("wronghands", "Wrong Hands"),
    "wrong_hands": ("wronghands", "Wrong Hands"),
}


def resolve_comic_spec(comic: str) -> Tuple[str, str]:
    """Normalize a friendly comic name or GoComics slug into ``(endpoint, display_title)``."""
    raw = (comic or "").strip()
    if not raw:
        return ("calvinandhobbes", "Calvin and Hobbes")

    key = raw.lower()
    if key in KNOWN_COMICS:
        return KNOWN_COMICS[key]

    compact = re.sub(r"[^a-z0-9]", "", key)
    if compact in KNOWN_COMICS:
        return KNOWN_COMICS[compact]

    slug = re.sub(r"[^a-z0-9-]", "", key.replace("_", "-").replace(" ", ""))
    if not slug:
        slug = "calvinandhobbes"
    display = raw if any(ch.isupper() for ch in raw) or " " in raw else raw.replace("-", " ").title()
    return (slug, display)


class GoComicsProvider:
    """Provider for fetching daily syndicated comic strips from GoComics."""

    def __init__(
        self,
        comic: str = "calvinandhobbes",
        date: Optional[datetime] = None,
        db_path: Optional[Path] = None,
        cache_dir: Optional[Path] = None,
        fallback_lookback_days: int = 7,
        timeout: int = 15,
    ) -> None:
        self.endpoint, self.display_title = resolve_comic_spec(comic)
        self.date = date
        self.db_path = db_path
        self.cache_dir = cache_dir or DEFAULT_COMICS_CACHE_DIR
        self.fallback_lookback_days = max(0, fallback_lookback_days)
        self.timeout = timeout
        self._blocked = False

    def _cache_file_for_date(self, date_str: str) -> Path:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        return self.cache_dir / f"{self.endpoint}_{date_str}.png"

    def _fetch_via_comics_package(self, date_str: str) -> Optional[Dict[str, Any]]:
        """Fetch strip metadata (and download image) via the `comics` Python package."""
        import comics  # type: ignore[import-not-found, import-untyped]

        strip = comics.search(self.endpoint, date=date_str)
        img_url = str(getattr(strip, "image_url", "") or "")
        page_url = str(getattr(strip, "url", "") or f"https://www.gocomics.com/{self.endpoint}/{date_str.replace('-', '/')}")
        title = str(getattr(strip, "title", "") or self.display_title)

        local_path = self._cache_file_for_date(date_str)
        if not local_path.exists() and hasattr(strip, "download"):
            strip.download(str(local_path))

        if not img_url and not local_path.exists():
            return None

        return {
            "endpoint": self.endpoint,
            "title": title or self.display_title,
            "date": date_str,
            "img": img_url,
            "url": page_url,
            "local_path": str(local_path) if local_path.exists() else None,
        }

    def _fetch_via_direct_http(self, date_str: str) -> Optional[Dict[str, Any]]:
        """Fallback GoComics HTML parser used only when the `comics` package is not installed."""
        yyyy, mm, dd = date_str.split("-")
        page_url = f"https://www.gocomics.com/{self.endpoint}/{yyyy}/{mm}/{dd}"
        resp = requests.get(
            page_url,
            headers={"User-Agent": DEFAULT_USER_AGENT},
            timeout=self.timeout,
        )
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "html.parser")
        img_url = ""

        pic_img = soup.select_one("picture.item-comic-image img")
        if pic_img and pic_img.get("src"):
            img_url = str(pic_img["src"])

        if not img_url:
            og_img = soup.find("meta", attrs={"property": "og:image"})
            if og_img and og_img.get("content"):
                candidate = str(og_img["content"])
                if "gocomics" in candidate or "amuniversal" in candidate or candidate.startswith("http"):
                    img_url = candidate

        if not img_url:
            return None

        local_path = self._cache_file_for_date(date_str)
        if not local_path.exists():
            img_resp = requests.get(
                img_url,
                headers={"User-Agent": DEFAULT_USER_AGENT},
                timeout=self.timeout,
            )
            img_resp.raise_for_status()
            local_path.write_bytes(img_resp.content)

        return {
            "endpoint": self.endpoint,
            "title": self.display_title,
            "date": date_str,
            "img": img_url,
            "url": page_url,
            "local_path": str(local_path) if local_path.exists() else None,
        }

    def fetch_strip_for_date(self, target_date: datetime) -> Optional[Dict[str, Any]]:
        """Fetch comic strip metadata and cached file for a single *target_date*."""
        date_str = target_date.strftime("%Y-%m-%d")
        local_path = self._cache_file_for_date(date_str)
        if local_path.exists() and local_path.stat().st_size > 0:
            page_url = f"https://www.gocomics.com/{self.endpoint}/{target_date.strftime('%Y/%m/%d')}"
            return {
                "endpoint": self.endpoint,
                "title": self.display_title,
                "date": date_str,
                "img": page_url,
                "url": page_url,
                "local_path": str(local_path),
            }

        try:
            return self._fetch_via_comics_package(date_str)
        except ImportError:
            logger.info("`comics` package not installed; falling back to direct GoComics HTTP fetch")
            try:
                return self._fetch_via_direct_http(date_str)
            except Exception as exc:
                logger.warning(
                    "Direct GoComics fetch failed for %s on %s: %s",
                    self.endpoint,
                    date_str,
                    exc,
                )
                return None
        except Exception as exc:
            msg = str(exc)
            if (
                exc.__class__.__name__ == "ComicsBlockedError"
                or "403" in msg
                or "429" in msg
                or "Bunny Shield" in msg
                or "anti-bot" in msg.lower()
            ):
                self._blocked = True
            logger.warning(
                "Failed to fetch comic '%s' for %s via `comics`: %s",
                self.endpoint,
                date_str,
                exc,
            )
            return None

    def get_comic(self, date: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
        """Get the comic strip for *date* (defaults to ``self.date`` or today).

        Tries the target date first; if unavailable (e.g. early morning before
        today's syndication strip is published), walks back within the recent
        rolling window preferring unseen strip dates.
        """
        self._blocked = False
        ref_date = date or self.date or datetime.now()

        # 1. Primary attempt: today's strip
        primary = self.fetch_strip_for_date(ref_date)
        if primary:
            try:
                record_strip(primary, db_path=self.db_path)
            except Exception as exc:
                logger.warning("Failed to record comic strip in DB: %s", exc)
            return primary

        if self._blocked:
            return None

        # 2. Fallback within recent rolling window: prefer unseen dates first
        try:
            seen_dates = get_seen_strip_dates(self.endpoint, db_path=self.db_path)
        except Exception:
            seen_dates = set()

        unseen_offsets = []
        seen_offsets = []
        for offset in range(1, self.fallback_lookback_days + 1):
            candidate_dt = ref_date - timedelta(days=offset)
            d_str = candidate_dt.strftime("%Y-%m-%d")
            if d_str not in seen_dates:
                unseen_offsets.append(candidate_dt)
            else:
                seen_offsets.append(candidate_dt)

        for candidate_dt in unseen_offsets + seen_offsets:
            strip_data = self.fetch_strip_for_date(candidate_dt)
            if strip_data:
                try:
                    record_strip(strip_data, db_path=self.db_path)
                except Exception as exc:
                    logger.warning("Failed to record fallback comic strip in DB: %s", exc)
                return strip_data

        return None
