"""Calvin and Hobbes comic strip provider backed by hobbes.com.

Fetches archival book pages on demand from hobbes.com's public JSON endpoint, splits each
page along horizontal white gutters into individual comic strips using Pillow + NumPy,
caches the split strips locally, and serves one unseen strip per morning in chronological
storyline order (tracked in screamsheet.db via comics_db).
"""
from __future__ import annotations

import json
import logging
import time
from datetime import date as dt_date, datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import requests  # type: ignore[import-untyped]
from PIL import Image as PILImage

from ..db.comics_db import get_seen_strip_dates, record_strip
from .gocomics_provider import DEFAULT_COMICS_CACHE_DIR

logger = logging.getLogger("screamsheet.comics.calvin_hobbes")

HOBBES_ENTITIES_URL = (
    "https://hobbes.com/api/apps/69d9623030b0c68783dea4b7/entities/Comic"
)
HOBBES_USER_AGENT = "screamsheet/1.0 (+https://github.com/peterjmartinson/screamsheet)"
CATALOG_TTL_SECONDS = 7 * 24 * 3600


def split_page_into_strips(
    pil_img: PILImage.Image,
    max_gap: int = 22,
    min_band_height: int = 150,
    min_width_ratio: float = 0.45,
    pad_px: int = 6,
) -> List[PILImage.Image]:
    """Split a book-page scan into 1..3 cropped grayscale comic strip images.

    Separates stacked daily strips along horizontal white gutters while discarding
    small page numbers or headers outside the strip bands.
    """
    gray = pil_img.convert("L")
    arr = np.asarray(gray)
    h, w = arr.shape
    if h < min_band_height or w < 200:
        return [gray]

    x_margin = min(50, w // 12)
    interior = arr[:, x_margin : w - x_margin] if w > 2 * x_margin else arr
    dark_row = (interior < 200).mean(axis=1) > 0.01

    raw_bands: List[Tuple[int, int]] = []
    in_band = False
    band_start = 0
    gap = 0
    for y, has_ink in enumerate(dark_row):
        if bool(has_ink):
            if not in_band:
                band_start = y
                in_band = True
            gap = 0
        elif in_band:
            gap += 1
            if gap > max_gap:
                raw_bands.append((band_start, y - gap))
                in_band = False
    if in_band:
        raw_bands.append((band_start, h - 1))

    crops: List[PILImage.Image] = []
    for y0, y1 in raw_bands:
        bh = y1 - y0 + 1
        if bh < min_band_height:
            continue
        sub = arr[y0 : y1 + 1, :]
        dark_cols = np.where((sub < 200).mean(axis=0) > 0.015)[0]
        if len(dark_cols) == 0:
            continue
        x0 = int(dark_cols[0])
        x1 = int(dark_cols[-1])
        bw = x1 - x0 + 1
        if bw < int(w * min_width_ratio):
            continue

        crop_box = (
            max(0, x0 - pad_px),
            max(0, y0 - pad_px),
            min(w, x1 + 1 + pad_px),
            min(h, y1 + 1 + pad_px),
        )
        crops.append(gray.crop(crop_box))

    return crops if crops else [gray]


class CalvinHobbesProvider:
    """Fetches and splits unseen Calvin and Hobbes strips on demand from hobbes.com."""

    def __init__(
        self,
        date: Optional[datetime] = None,
        db_path: Optional[Path] = None,
        cache_dir: Optional[Path] = None,
        timeout: int = 15,
    ) -> None:
        self.endpoint = "calvinandhobbes"
        self.display_title = "Calvin and Hobbes"
        self.date = date
        self.db_path = db_path
        self.cache_dir = cache_dir or DEFAULT_COMICS_CACHE_DIR
        self.timeout = timeout

    def _catalog_cache_path(self) -> Path:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        return self.cache_dir / "hobbes_catalog.json"

    def _daily_manifest_path(self, run_day: dt_date) -> Path:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        return self.cache_dir / f"calvinandhobbes_daily_{run_day.strftime('%Y-%m-%d')}.json"

    def _page_manifest_path(self, page_num: int) -> Path:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        return self.cache_dir / f"calvinandhobbes_p{page_num:03d}_strips.json"

    def _fetch_catalog(self) -> List[Dict[str, Any]]:
        """Load the sorted page catalog from disk cache or hobbes.com."""
        cat_path = self._catalog_cache_path()
        if cat_path.exists():
            age = time.time() - cat_path.stat().st_mtime
            if age < CATALOG_TTL_SECONDS and cat_path.stat().st_size > 0:
                try:
                    cached = json.loads(cat_path.read_text(encoding="utf-8"))
                    if isinstance(cached, list) and cached:
                        return cached
                except Exception:
                    pass

        try:
            resp = requests.get(
                HOBBES_ENTITIES_URL,
                params={
                    "sort": "strip_number",
                    "limit": 1000,
                    "fields": "id,strip_number,title,collection,image_url",
                },
                headers={"User-Agent": HOBBES_USER_AGENT},
                timeout=self.timeout,
            )
            resp.raise_for_status()
            raw_items = resp.json()
            if not isinstance(raw_items, list):
                return []

            cleaned: List[Dict[str, Any]] = []
            for idx, item in enumerate(raw_items, start=1):
                if not isinstance(item, dict):
                    continue
                img_url = str(item.get("image_url") or "").strip()
                if not img_url:
                    continue
                raw_num = item.get("strip_number")
                try:
                    page_num = int(float(raw_num)) if raw_num is not None else idx
                except (ValueError, TypeError):
                    page_num = idx
                cleaned.append(
                    {
                        "id": str(item.get("id") or f"p{page_num}"),
                        "page_num": page_num,
                        "image_url": img_url,
                    }
                )
            cleaned.sort(key=lambda x: x["page_num"])
            if cleaned:
                try:
                    cat_path.write_text(json.dumps(cleaned, indent=2), encoding="utf-8")
                except Exception:
                    pass
            return cleaned
        except Exception as exc:
            logger.warning("Failed to fetch Calvin and Hobbes catalog from hobbes.com: %s", exc)
            if cat_path.exists():
                try:
                    fallback = json.loads(cat_path.read_text(encoding="utf-8"))
                    if isinstance(fallback, list):
                        return fallback
                except Exception:
                    pass
            return []

    def _ensure_page_splits(self, page_entry: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Download and split a single book page into cached strip PNGs if not yet split."""
        page_num = int(page_entry["page_num"])
        img_url = str(page_entry["image_url"])
        manifest_file = self._page_manifest_path(page_num)

        if manifest_file.exists():
            try:
                entries = json.loads(manifest_file.read_text(encoding="utf-8"))
                if (
                    isinstance(entries, list)
                    and entries
                    and all(Path(e["local_path"]).exists() for e in entries)
                ):
                    return entries
            except Exception:
                pass

        resp = requests.get(
            img_url,
            headers={"User-Agent": HOBBES_USER_AGENT},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        with PILImage.open(BytesIO(resp.content)) as page_img:
            strip_imgs = split_page_into_strips(page_img)

        entries = []
        for s_idx, crop in enumerate(strip_imgs, start=1):
            strip_key = f"p{page_num:03d}_s{s_idx}"
            out_png = self.cache_dir / f"calvinandhobbes_{strip_key}.png"
            crop.save(out_png, format="PNG")
            entries.append(
                {
                    "endpoint": self.endpoint,
                    "title": self.display_title,
                    "date": strip_key,
                    "img": img_url,
                    "url": "https://hobbes.com/comics",
                    "local_path": str(out_png),
                }
            )

        try:
            manifest_file.write_text(json.dumps(entries, indent=2), encoding="utf-8")
        except Exception:
            pass
        return entries

    def get_comic(self, date: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
        """Return the next unseen Calvin and Hobbes strip, splitting at most 1 book page on demand."""
        ref_dt = date or self.date or datetime.now()
        run_day = ref_dt.date() if isinstance(ref_dt, datetime) else ref_dt

        # 1. Reuse today's selected strip if re-running on the same calendar day
        daily_manifest = self._daily_manifest_path(run_day)
        if daily_manifest.exists():
            try:
                cached_meta = json.loads(daily_manifest.read_text(encoding="utf-8"))
                lp = cached_meta.get("local_path")
                if lp and Path(lp).exists() and Path(lp).stat().st_size > 0:
                    return cached_meta
            except Exception:
                pass

        catalog = self._fetch_catalog()
        if not catalog:
            return None

        try:
            seen_keys = get_seen_strip_dates(self.endpoint, db_path=self.db_path)
        except Exception:
            seen_keys = set()

        # 2. Walk pages in chronological order; skip pages where all strips are already seen
        for page_entry in catalog:
            page_num = int(page_entry["page_num"])
            prefix = f"p{page_num:03d}_s"

            # Fast check if we already split this page previously
            page_manifest = self._page_manifest_path(page_num)
            if page_manifest.exists():
                try:
                    cached_entries = json.loads(page_manifest.read_text(encoding="utf-8"))
                    if isinstance(cached_entries, list) and cached_entries:
                        if all(e.get("date") in seen_keys for e in cached_entries):
                            continue
                except Exception:
                    pass
            else:
                # Even without a local page manifest (e.g. fresh cache dir with existing DB),
                # a page has at most 3 strips (s1..s3); if s1, s2, s3 are all seen, skip!
                if all(f"{prefix}{i}" in seen_keys for i in (1, 2, 3)):
                    continue

            try:
                page_strips = self._ensure_page_splits(page_entry)
            except Exception as exc:
                logger.warning("Failed to download/split Calvin and Hobbes page %d: %s", page_num, exc)
                continue

            for strip_data in page_strips:
                if strip_data["date"] not in seen_keys:
                    try:
                        record_strip(strip_data, db_path=self.db_path)
                    except Exception as exc:
                        logger.warning("Failed to record Calvin and Hobbes strip in DB: %s", exc)
                    try:
                        daily_manifest.write_text(
                            json.dumps(strip_data, indent=2), encoding="utf-8"
                        )
                    except Exception:
                        pass
                    return strip_data

        # 3. Fallback if all ~700+ strips have been seen: wrap around to first page
        try:
            first_strips = self._ensure_page_splits(catalog[0])
            return first_strips[0] if first_strips else None
        except Exception:
            return None
