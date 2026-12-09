"""Peanuts comic strip provider backed by peanuts-search.com.

Fetches 1 archival Peanuts strip (1950-10-02 through 2000-02-13) per day over plain
HTTPS without bulk-scraping:
  - Prefers "On This Day" historical years matching today's month/day and matching
    weekday vs. Sunday format (horizontal 4-panel strip on Mon-Sat; multi-tier Sunday
    page on Sundays).
  - Tracks seen historical strip dates in screamsheet.db (via comics_db) so strips
    do not repeat across years.
  - Reuses the same strip if generated multiple times on the same calendar day.
"""
from __future__ import annotations

import json
import logging
import random
from datetime import date as dt_date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests  # type: ignore[import-untyped]

from ..db.comics_db import get_seen_strip_dates, record_strip
from .gocomics_provider import DEFAULT_COMICS_CACHE_DIR

logger = logging.getLogger("screamsheet.comics.peanuts")

PEANUTS_SEARCH_IMAGE_URL = "https://peanuts-search.com/I/{ymd}"
PEANUTS_START_DATE = dt_date(1950, 10, 2)
PEANUTS_END_DATE = dt_date(2000, 2, 13)
PEANUTS_USER_AGENT = "screamsheet/1.0 (+https://github.com/peterjmartinson/screamsheet)"


def build_on_this_day_candidates(target: dt_date) -> List[dt_date]:
    """Return historical Peanuts dates matching *target*'s month/day, ordered so
    matching Sunday-vs-weekday format comes first."""
    is_sunday = target.weekday() == 6
    same_format: List[dt_date] = []
    other_format: List[dt_date] = []

    months_days = [(target.month, target.day)]
    if target.month == 2 and target.day == 29:
        months_days.append((2, 28))

    for m, d in months_days:
        years = list(range(PEANUTS_START_DATE.year, PEANUTS_END_DATE.year + 1))
        for yr in years:
            try:
                cand = dt_date(yr, m, d)
            except ValueError:
                continue
            if cand < PEANUTS_START_DATE or cand > PEANUTS_END_DATE:
                continue
            if (cand.weekday() == 6) == is_sunday:
                same_format.append(cand)
            else:
                other_format.append(cand)

    return same_format + other_format


class PeanutsSearchProvider:
    """Fetches a daily unseen classic Peanuts strip from peanuts-search.com."""

    def __init__(
        self,
        date: Optional[datetime] = None,
        db_path: Optional[Path] = None,
        cache_dir: Optional[Path] = None,
        timeout: int = 15,
        rng_seed: Optional[int] = None,
    ) -> None:
        self.endpoint = "peanuts"
        self.display_title = "Peanuts"
        self.date = date
        self.db_path = db_path
        self.cache_dir = cache_dir or DEFAULT_COMICS_CACHE_DIR
        self.timeout = timeout
        self._rng = random.Random(rng_seed)

    def _daily_manifest_path(self, run_day: dt_date) -> Path:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        return self.cache_dir / f"peanuts_daily_{run_day.strftime('%Y-%m-%d')}.json"

    def _strip_cache_path(self, strip_day: dt_date) -> Path:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        return self.cache_dir / f"peanuts_{strip_day.strftime('%Y-%m-%d')}.png"

    def _download_strip(self, strip_day: dt_date) -> Optional[Dict[str, Any]]:
        ymd = strip_day.strftime("%Y%m%d")
        iso_str = strip_day.strftime("%Y-%m-%d")
        pretty_date = f"{strip_day.strftime('%B')} {strip_day.day}, {strip_day.year}"
        img_url = PEANUTS_SEARCH_IMAGE_URL.format(ymd=ymd)
        local_path = self._strip_cache_path(strip_day)

        if not (local_path.exists() and local_path.stat().st_size > 0):
            try:
                resp = requests.get(
                    img_url,
                    headers={"User-Agent": PEANUTS_USER_AGENT},
                    timeout=self.timeout,
                )
                if resp.status_code != 200:
                    return None
                ctype = resp.headers.get("Content-Type", "")
                if "image" not in ctype.lower() or not resp.content:
                    return None
                local_path.write_bytes(resp.content)
            except Exception as exc:
                logger.warning("Failed to download Peanuts strip %s from %s: %s", iso_str, img_url, exc)
                return None

        return {
            "endpoint": self.endpoint,
            "title": f"Peanuts \u2014 {pretty_date}",
            "strip_title": "Peanuts",
            "date": iso_str,
            "pretty_date": pretty_date,
            "img": img_url,
            "url": img_url,
            "local_path": str(local_path),
        }

    def get_comic(self, date: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
        """Select, download, cache, and record one unseen classic Peanuts strip for *date*."""
        ref_dt = date or self.date or datetime.now()
        run_day = ref_dt.date() if isinstance(ref_dt, datetime) else ref_dt

        # 1. Reuse today's already-selected strip if re-running on the same day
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

        # 2. Build "On This Day" candidates, preferring matching weekday/Sunday format
        all_otd = build_on_this_day_candidates(run_day)
        is_sunday = run_day.weekday() == 6
        unseen_same_fmt = [
            d for d in all_otd
            if d.strftime("%Y-%m-%d") not in seen_dates and ((d.weekday() == 6) == is_sunday)
        ]
        unseen_other_fmt = [
            d for d in all_otd
            if d.strftime("%Y-%m-%d") not in seen_dates and ((d.weekday() == 6) != is_sunday)
        ]
        self._rng.shuffle(unseen_same_fmt)
        self._rng.shuffle(unseen_other_fmt)

        candidate_queue: List[dt_date] = unseen_same_fmt + unseen_other_fmt

        # 3. Fallback if all ~50 "On This Day" years have been seen: pick random unseen dates
        if not candidate_queue:
            total_days = (PEANUTS_END_DATE - PEANUTS_START_DATE).days
            for _ in range(15):
                rand_day = PEANUTS_START_DATE + timedelta(days=self._rng.randint(0, total_days))
                if rand_day.strftime("%Y-%m-%d") not in seen_dates:
                    candidate_queue.append(rand_day)
            if not candidate_queue:
                candidate_queue.extend(all_otd[:3])

        # Try up to 4 candidates in case a rare historical date had no strip
        for candidate in candidate_queue[:4]:
            strip_data = self._download_strip(candidate)
            if strip_data:
                try:
                    record_strip(strip_data, db_path=self.db_path)
                except Exception as exc:
                    logger.warning("Failed to record Peanuts strip in DB: %s", exc)
                try:
                    manifest_path.write_text(json.dumps(strip_data, indent=2), encoding="utf-8")
                except Exception:
                    pass
                return strip_data

        return None
