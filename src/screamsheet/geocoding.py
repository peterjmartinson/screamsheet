"""Forward and reverse location geocoding with SQLite and in-memory caching.

Allows Screamsheet and subscriber configurations to specify *either* a human-readable
location name (e.g. ``"Stowe, VT"``) *or* coordinates (``lat`` + ``lon``/``long``),
resolving whichever half is omitted and caching results in ``weather_data_cache``.
"""
from __future__ import annotations

import logging
import math
import time
from pathlib import Path
from typing import Any, Optional

import requests  # type: ignore[import-untyped]

from .db._nhl_db_shared import get_db_path
from .db.weather_cache_db import get_weather_cache, save_weather_cache

logger = logging.getLogger(__name__)

_USER_AGENT = "DailyScreamSheet (peter.j.martinson@gmail.com)"
_NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"
_NOMINATIM_REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"
_OPEN_METEO_SEARCH_URL = "https://geocoding-api.open-meteo.com/v1/search"
_NWS_POINTS_BASE = "https://api.weather.gov/points"

_JSON_HEADERS: dict[str, str] = {
    "User-Agent": _USER_AGENT,
    "Accept": "application/json",
}
_NWS_GEOJSON_HEADERS: dict[str, str] = {
    "User-Agent": _USER_AGENT,
    "Accept": "application/geo+json",
}

# Locations change on geological timescales: 1 year fresh TTL, 10 years stale fallback.
_GEOCODE_FRESH_HOURS = 24.0 * 365.0
_GEOCODE_STALE_HOURS = 24.0 * 3650.0
_HTTP_TIMEOUT_SECONDS = 10

_US_STATE_NAMES: dict[str, str] = {
    "AL": "Alabama",
    "AK": "Alaska",
    "AZ": "Arizona",
    "AR": "Arkansas",
    "CA": "California",
    "CO": "Colorado",
    "CT": "Connecticut",
    "DE": "Delaware",
    "DC": "District of Columbia",
    "FL": "Florida",
    "GA": "Georgia",
    "HI": "Hawaii",
    "ID": "Idaho",
    "IL": "Illinois",
    "IN": "Indiana",
    "IA": "Iowa",
    "KS": "Kansas",
    "KY": "Kentucky",
    "LA": "Louisiana",
    "ME": "Maine",
    "MD": "Maryland",
    "MA": "Massachusetts",
    "MI": "Michigan",
    "MN": "Minnesota",
    "MS": "Mississippi",
    "MO": "Missouri",
    "MT": "Montana",
    "NE": "Nebraska",
    "NV": "Nevada",
    "NH": "New Hampshire",
    "NJ": "New Jersey",
    "NM": "New Mexico",
    "NY": "New York",
    "NC": "North Carolina",
    "ND": "North Dakota",
    "OH": "Ohio",
    "OK": "Oklahoma",
    "OR": "Oregon",
    "PA": "Pennsylvania",
    "PR": "Puerto Rico",
    "RI": "Rhode Island",
    "SC": "South Carolina",
    "SD": "South Dakota",
    "TN": "Tennessee",
    "TX": "Texas",
    "UT": "Utah",
    "VT": "Vermont",
    "VA": "Virginia",
    "VI": "U.S. Virgin Islands",
    "WA": "Washington",
    "WV": "West Virginia",
    "WI": "Wisconsin",
    "WY": "Wyoming",
}
_US_STATE_ABBREVS: dict[str, str] = {
    full.lower(): abbr for abbr, full in _US_STATE_NAMES.items()
}

# Scoped by resolved DB path so test runs using temporary SCREAMSHEET_DB stay isolated.
_FWD_MEM_CACHE: dict[tuple[str, str], tuple[float, float]] = {}
_REV_MEM_CACHE: dict[tuple[str, str], str] = {}
_LAST_NOMINATIM_TS: float = 0.0
_NOMINATIM_MIN_INTERVAL_SEC: float = 1.05


def clear_geocode_cache() -> None:
    """Clear in-process forward and reverse geocoding caches."""
    global _LAST_NOMINATIM_TS
    _FWD_MEM_CACHE.clear()
    _REV_MEM_CACHE.clear()
    _LAST_NOMINATIM_TS = 0.0


def _throttle_nominatim() -> None:
    """Respect Nominatim's 1 req/sec policy across consecutive uncached live lookups."""
    global _LAST_NOMINATIM_TS
    if hasattr(requests.get, "mock_calls"):
        return
    now = time.monotonic()
    if _LAST_NOMINATIM_TS > 0.0:
        elapsed = now - _LAST_NOMINATIM_TS
        if elapsed < _NOMINATIM_MIN_INTERVAL_SEC:
            time.sleep(_NOMINATIM_MIN_INTERVAL_SEC - elapsed)
    _LAST_NOMINATIM_TS = time.monotonic()


def _cache_scope(db_path: Optional[Path]) -> str:
    try:
        return str(db_path or get_db_path())
    except Exception:
        return ""


def _normalize_query(location_name: str) -> str:
    return " ".join(location_name.strip().lower().split())


def _is_valid_lat_lon(lat: float, lon: float) -> bool:
    return (
        math.isfinite(lat)
        and math.isfinite(lon)
        and -90.0 <= lat <= 90.0
        and -180.0 <= lon <= 180.0
    )


def _nominatim_forward(query: str) -> Optional[tuple[float, float]]:
    try:
        _throttle_nominatim()
        resp = requests.get(
            _NOMINATIM_SEARCH_URL,
            params={"q": query, "format": "jsonv2", "limit": 1},
            headers=_JSON_HEADERS,
            timeout=_HTTP_TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        results = resp.json()
        if isinstance(results, list) and results:
            first = results[0]
            lat = round(float(first["lat"]), 4)
            lon = round(float(first["lon"]), 4)
            if _is_valid_lat_lon(lat, lon):
                return (lat, lon)
    except Exception as exc:
        logger.debug("Nominatim forward geocoding failed for %r: %s", query, exc)
    return None


def _open_meteo_forward(query: str) -> Optional[tuple[float, float]]:
    """Secondary fallback forward geocoder via Open-Meteo's public geocoding API."""
    try:
        search_name = query
        region_hint = ""
        if "," in query:
            parts = [p.strip() for p in query.split(",", 1)]
            if parts[0]:
                search_name = parts[0]
                region_hint = parts[1]

        resp = requests.get(
            _OPEN_METEO_SEARCH_URL,
            params={
                "name": search_name,
                "count": 10,
                "language": "en",
                "format": "json",
            },
            headers=_JSON_HEADERS,
            timeout=_HTTP_TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        payload = resp.json()
        results = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(results, list) or not results:
            return None

        chosen = results[0]
        if region_hint:
            hint_clean = region_hint.split(",")[0].strip()
            hint_upper = hint_clean.upper()
            hint_lower = hint_clean.lower()
            us_full_state = _US_STATE_NAMES.get(hint_upper, "").lower()

            for candidate in results:
                if not isinstance(candidate, dict):
                    continue
                admin1 = str(candidate.get("admin1") or "").strip().lower()
                cc = str(candidate.get("country_code") or "").strip().upper()
                country = str(candidate.get("country") or "").strip().lower()
                if us_full_state and admin1 == us_full_state and cc == "US":
                    chosen = candidate
                    break
                if hint_lower and (
                    admin1 == hint_lower
                    or country == hint_lower
                    or cc == hint_upper
                ):
                    chosen = candidate
                    break

        lat = round(float(chosen["latitude"]), 4)
        lon = round(float(chosen["longitude"]), 4)
        if _is_valid_lat_lon(lat, lon):
            return (lat, lon)
    except Exception as exc:
        logger.debug("Open-Meteo forward geocoding failed for %r: %s", query, exc)
    return None


def geocode_location_name(
    location_name: str,
    *,
    use_cache: bool = True,
    db_path: Optional[Path] = None,
) -> Optional[tuple[float, float]]:
    """Resolve a place name (e.g. ``'Stowe, VT'``) to ``(lat, lon)``.

    Checks in-memory cache -> SQLite ``weather_data_cache`` -> OpenStreetMap
    Nominatim -> Open-Meteo Geocoding -> stale SQLite cache fallback.
    """
    norm = _normalize_query(location_name)
    if not norm:
        return None

    scope = _cache_scope(db_path) if use_cache else ""
    mem_key = (scope, norm)
    cache_key = f"geocode:fwd:{norm}"

    coords: Optional[tuple[float, float]] = None
    if use_cache:
        mem_hit = _FWD_MEM_CACHE.get(mem_key)
        if mem_hit is not None:
            return mem_hit

        db_hit = get_weather_cache(cache_key, allow_stale=False, db_path=db_path)
        if db_hit is not None and isinstance(db_hit.data, dict):
            try:
                lat = float(db_hit.data["lat"])
                lon = float(db_hit.data["lon"])
                if _is_valid_lat_lon(lat, lon):
                    coords = (lat, lon)
                    _FWD_MEM_CACHE[mem_key] = coords
                    return coords
            except (KeyError, TypeError, ValueError):
                pass

    coords = _nominatim_forward(location_name.strip())
    source_url = _NOMINATIM_SEARCH_URL
    if coords is None:
        coords = _open_meteo_forward(location_name.strip())
        source_url = _OPEN_METEO_SEARCH_URL

    if coords is not None:
        if use_cache:
            save_weather_cache(
                cache_key=cache_key,
                source_url=source_url,
                data={"lat": coords[0], "lon": coords[1], "query": location_name.strip()},
                fresh_hours=_GEOCODE_FRESH_HOURS,
                max_stale_hours=_GEOCODE_STALE_HOURS,
                db_path=db_path,
            )
            _FWD_MEM_CACHE[mem_key] = coords
        return coords

    if use_cache:
        stale_hit = get_weather_cache(cache_key, allow_stale=True, db_path=db_path)
        if stale_hit is not None and isinstance(stale_hit.data, dict):
            try:
                lat = float(stale_hit.data["lat"])
                lon = float(stale_hit.data["lon"])
                if _is_valid_lat_lon(lat, lon):
                    coords = (lat, lon)
                    _FWD_MEM_CACHE[mem_key] = coords
                    return coords
            except (KeyError, TypeError, ValueError):
                pass

    return None


def _nws_reverse(lat: float, lon: float) -> Optional[str]:
    try:
        url = f"{_NWS_POINTS_BASE}/{lat:.4f},{lon:.4f}"
        resp = requests.get(
            url,
            headers=_NWS_GEOJSON_HEADERS,
            timeout=_HTTP_TIMEOUT_SECONDS,
        )
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload, dict):
            return None

        rel = (
            payload.get("properties", {}).get("relativeLocation")
            if isinstance(payload.get("properties"), dict)
            else None
        ) or payload.get("relativeLocation")

        if isinstance(rel, dict):
            raw_rel_props = rel.get("properties")
            rel_props: dict[str, Any] = raw_rel_props if isinstance(raw_rel_props, dict) else rel
            city = str(rel_props.get("city") or "").strip()
            state = str(rel_props.get("state") or "").strip()
            if city and state:
                return f"{city}, {state}"
            if city:
                return city
    except Exception as exc:
        logger.debug("NWS reverse geocoding failed for (%s, %s): %s", lat, lon, exc)
    return None


def _nominatim_reverse(lat: float, lon: float) -> Optional[str]:
    try:
        _throttle_nominatim()
        resp = requests.get(
            _NOMINATIM_REVERSE_URL,
            params={
                "lat": f"{lat:.4f}",
                "lon": f"{lon:.4f}",
                "format": "jsonv2",
                "zoom": 10,
            },
            headers=_JSON_HEADERS,
            timeout=_HTTP_TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload, dict):
            return None

        raw_addr = payload.get("address")
        addr: dict[str, Any] = raw_addr if isinstance(raw_addr, dict) else {}
        locality = ""
        for key in ("city", "town", "village", "municipality", "hamlet", "suburb", "county"):
            val = str(addr.get(key) or "").strip()
            if val:
                locality = val
                break
        if not locality:
            locality = str(payload.get("name") or "").strip()

        country_code = str(addr.get("country_code") or "").strip().lower()
        if country_code == "us":
            iso_sub = str(addr.get("ISO3166-2-lvl4") or "").strip().upper()
            state_abbr = iso_sub.split("-", 1)[1] if iso_sub.startswith("US-") else ""
            if not state_abbr:
                raw_state = str(addr.get("state") or "").strip()
                state_abbr = _US_STATE_ABBREVS.get(raw_state.lower(), raw_state)
            if locality and state_abbr:
                return f"{locality}, {state_abbr}"
            return locality or state_abbr or None

        region = str(addr.get("country") or addr.get("state") or "").strip()
        if locality and region and locality.lower() != region.lower():
            return f"{locality}, {region}"
        return locality or region or None
    except Exception as exc:
        logger.debug("Nominatim reverse geocoding failed for (%s, %s): %s", lat, lon, exc)
    return None


def reverse_geocode_coords(
    lat: float,
    lon: float,
    *,
    use_cache: bool = True,
    db_path: Optional[Path] = None,
) -> Optional[str]:
    """Resolve ``(lat, lon)`` coordinates to a human-readable ``'City, ST'`` label.

    Queries NWS ``/points/{lat},{lon}`` first (fast and authoritative for US locations),
    falling back to OpenStreetMap Nominatim ``/reverse`` for non-US locations.
    """
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError):
        return None

    if not _is_valid_lat_lon(lat_f, lon_f):
        return None

    lat_r = round(lat_f, 4)
    lon_r = round(lon_f, 4)
    coord_key = f"{lat_r:.4f},{lon_r:.4f}"
    scope = _cache_scope(db_path) if use_cache else ""
    mem_key = (scope, coord_key)
    cache_key = f"geocode:rev:{coord_key}"

    if use_cache:
        mem_hit = _REV_MEM_CACHE.get(mem_key)
        if mem_hit is not None:
            return mem_hit

        db_hit = get_weather_cache(cache_key, allow_stale=False, db_path=db_path)
        if db_hit is not None and isinstance(db_hit.data, dict):
            cached_name = str(db_hit.data.get("name") or "").strip()
            if cached_name:
                _REV_MEM_CACHE[mem_key] = cached_name
                return cached_name

    resolved = _nws_reverse(lat_r, lon_r)
    source_url = f"{_NWS_POINTS_BASE}/{coord_key}"
    if not resolved:
        resolved = _nominatim_reverse(lat_r, lon_r)
        source_url = _NOMINATIM_REVERSE_URL

    if resolved:
        if use_cache:
            save_weather_cache(
                cache_key=cache_key,
                source_url=source_url,
                data={"name": resolved, "lat": lat_r, "lon": lon_r},
                fresh_hours=_GEOCODE_FRESH_HOURS,
                max_stale_hours=_GEOCODE_STALE_HOURS,
                db_path=db_path,
            )
            _REV_MEM_CACHE[mem_key] = resolved
        return resolved

    if use_cache:
        stale_hit = get_weather_cache(cache_key, allow_stale=True, db_path=db_path)
        if stale_hit is not None and isinstance(stale_hit.data, dict):
            cached_name = str(stale_hit.data.get("name") or "").strip()
            if cached_name:
                _REV_MEM_CACHE[mem_key] = cached_name
                return cached_name

    return None


def _extract_coord(
    raw: dict[str, Any],
    keys: tuple[str, ...],
    min_val: float,
    max_val: float,
) -> tuple[bool, Optional[float]]:
    """Extract a numeric coordinate from *raw* under any of *keys*.

    Returns ``(was_present, parsed_float_or_None)``.
    """
    for k in keys:
        if k in raw and raw[k] is not None:
            val = raw[k]
            if isinstance(val, bool):
                return (True, None)
            try:
                f_val = float(val)
            except (TypeError, ValueError):
                return (True, None)
            if math.isfinite(f_val) and min_val <= f_val <= max_val:
                return (True, f_val)
            return (True, None)
    return (False, None)


def resolve_location_tuple(
    raw: Any,
    default: Optional[tuple[float, float, str]] = None,
    *,
    allow_name_key: bool = True,
    use_cache: bool = True,
    db_path: Optional[Path] = None,
) -> Optional[tuple[float, float, str]]:
    """Resolve a flexible YAML/config location spec into ``(lat, lon, location_name)``.

    Accepted forms:
      - Plain string: ``"Stowe, VT"`` (forward geocoded)
      - Mapping with name only: ``{"name": "Stowe, VT"}`` or ``{"location_name": "Stowe, VT"}``
      - Mapping with coordinates only: ``{"lat": 44.4654, "lon": -72.6874}`` (or ``long``)
      - Mapping with both name and coordinates (no network call required)
      - Mapping containing nested ``location:`` or ``weather:`` key
    """
    if raw is None or isinstance(raw, bool):
        return default

    if isinstance(raw, str):
        name = raw.strip()
        if not name:
            return default
        coords = geocode_location_name(name, use_cache=use_cache, db_path=db_path)
        if coords is not None:
            return (coords[0], coords[1], name)
        logger.warning("Could not geocode location %r; falling back to default", name)
        return default

    if not isinstance(raw, dict) or not raw:
        return default

    if "location" in raw and raw["location"] is not None and not isinstance(raw["location"], bool):
        return resolve_location_tuple(
            raw["location"],
            default=default,
            allow_name_key=True,
            use_cache=use_cache,
            db_path=db_path,
        )

    if "weather" in raw and raw["weather"] is not None and not isinstance(raw["weather"], bool):
        return resolve_location_tuple(
            raw["weather"],
            default=default,
            allow_name_key=True,
            use_cache=use_cache,
            db_path=db_path,
        )

    name_keys = ("name", "location_name") if allow_name_key else ("location_name",)
    name_str: Optional[str] = None
    for nk in name_keys:
        raw_val = raw.get(nk)
        if raw_val is not None and not isinstance(raw_val, bool):
            candidate = str(raw_val).strip()
            if candidate:
                name_str = candidate
                break

    has_lat, lat_val = _extract_coord(raw, ("lat", "latitude"), -90.0, 90.0)
    has_lon, lon_val = _extract_coord(raw, ("lon", "long", "lng", "longitude"), -180.0, 180.0)

    if lat_val is not None and lon_val is not None:
        if name_str:
            return (lat_val, lon_val, name_str)
        rev_name = reverse_geocode_coords(
            lat_val,
            lon_val,
            use_cache=use_cache,
            db_path=db_path,
        )
        display_name = rev_name if rev_name else f"{lat_val:.4f}, {lon_val:.4f}"
        return (lat_val, lon_val, display_name)

    if name_str is not None:
        if has_lat or has_lon:
            logger.warning(
                "Incomplete or invalid coordinates for location %r; geocoding by name instead",
                name_str,
            )
        coords = geocode_location_name(name_str, use_cache=use_cache, db_path=db_path)
        if coords is not None:
            return (coords[0], coords[1], name_str)
        logger.warning("Could not geocode location %r; falling back to default", name_str)
        return default

    if has_lat or has_lon:
        logger.warning(
            "Invalid or incomplete coordinates in location block %r; falling back to default",
            raw,
        )
        return default

    return default
