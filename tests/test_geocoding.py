"""Unit tests for forward/reverse geocoding and flexible location resolution."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml

from screamsheet.config import load_config
from screamsheet.geocoding import (
    clear_geocode_cache,
    geocode_location_name,
    reverse_geocode_coords,
)
from screamsheet.order import (
    WeatherLocationOptions,
    build_custom_sheet_options_from_dict,
    parse_weather_location,
)


@pytest.fixture(autouse=True)
def _isolated_geocode_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SCREAMSHEET_DB", str(tmp_path / "geocode_test.db"))
    clear_geocode_cache()
    yield
    clear_geocode_cache()


def _mock_response(json_data: object, status_code: int = 200) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data
    if status_code >= 400:
        resp.raise_for_status.side_effect = RuntimeError(f"HTTP {status_code}")
    return resp


def test_forward_geocode_nominatim_and_sqlite_cache() -> None:
    nominatim_payload = [{"lat": "44.4643768", "lon": "-72.6856197"}]
    with patch("screamsheet.geocoding.requests.get", return_value=_mock_response(nominatim_payload)) as mock_get:
        coords1 = geocode_location_name("Stowe, VT")
        assert coords1 == pytest.approx((44.4644, -72.6856))
        assert mock_get.call_count == 1

        # Second call hits in-memory cache with zero HTTP calls
        coords2 = geocode_location_name("  stowe,   vt ")
        assert coords2 == pytest.approx((44.4644, -72.6856))
        assert mock_get.call_count == 1

        # Clearing in-memory cache still hits SQLite cache with zero HTTP calls
        clear_geocode_cache()
        coords3 = geocode_location_name("Stowe, VT")
        assert coords3 == pytest.approx((44.4644, -72.6856))
        assert mock_get.call_count == 1


def test_forward_geocode_falls_back_to_open_meteo_when_nominatim_fails() -> None:
    open_meteo_payload = {
        "results": [
            {
                "name": "Stowe",
                "latitude": 52.0,
                "longitude": -1.0,
                "admin1": "England",
                "country_code": "GB",
                "country": "United Kingdom",
            },
            {
                "name": "Stowe",
                "latitude": 44.4654,
                "longitude": -72.6874,
                "admin1": "Vermont",
                "country_code": "US",
                "country": "United States",
            },
        ]
    }
    with patch(
        "screamsheet.geocoding.requests.get",
        side_effect=[
            _mock_response({}, status_code=503),
            _mock_response(open_meteo_payload, status_code=200),
        ],
    ) as mock_get:
        coords = geocode_location_name("Stowe, VT")
        assert coords == pytest.approx((44.4654, -72.6874))
        assert mock_get.call_count == 2


def test_reverse_geocode_nws_and_sqlite_cache() -> None:
    nws_payload = {
        "properties": {
            "relativeLocation": {
                "properties": {
                    "city": "Stowe",
                    "state": "VT",
                }
            }
        }
    }
    with patch("screamsheet.geocoding.requests.get", return_value=_mock_response(nws_payload)) as mock_get:
        name1 = reverse_geocode_coords(44.4654, -72.6874)
        assert name1 == "Stowe, VT"
        assert mock_get.call_count == 1

        clear_geocode_cache()
        name2 = reverse_geocode_coords(44.4654, -72.6874)
        assert name2 == "Stowe, VT"
        assert mock_get.call_count == 1


def test_reverse_geocode_falls_back_to_nominatim_for_non_us_coords() -> None:
    nominatim_rev = {
        "name": "Montreal",
        "address": {
            "city": "Montreal",
            "state": "Quebec",
            "country": "Canada",
            "country_code": "ca",
        },
    }
    with patch(
        "screamsheet.geocoding.requests.get",
        side_effect=[
            _mock_response({}, status_code=404),
            _mock_response(nominatim_rev, status_code=200),
        ],
    ) as mock_get:
        name = reverse_geocode_coords(45.5017, -73.5673)
        assert name == "Montreal, Canada"
        assert mock_get.call_count == 2


def test_parse_weather_location_variants() -> None:
    # 1. Both name and lat/lon makes ZERO network calls
    with patch("screamsheet.geocoding.requests.get") as mock_get:
        both = parse_weather_location({"name": "Stowe, VT", "lat": 44.4654, "lon": -72.6874})
        assert both == WeatherLocationOptions(lat=44.4654, lon=-72.6874, location_name="Stowe, VT")
        mock_get.assert_not_called()

    # 2. Name-only dict and plain string
    with patch(
        "screamsheet.geocoding.requests.get",
        return_value=_mock_response([{"lat": "44.4654", "lon": "-72.6874"}]),
    ):
        by_dict = parse_weather_location({"name": "Stowe, VT"})
        assert by_dict == WeatherLocationOptions(lat=44.4654, lon=-72.6874, location_name="Stowe, VT")

        by_str = parse_weather_location("Stowe, VT")
        assert by_str == WeatherLocationOptions(lat=44.4654, lon=-72.6874, location_name="Stowe, VT")

    # 3. Lat/long-only dict (supporting `long` alias)
    nws_payload = {
        "properties": {"relativeLocation": {"properties": {"city": "Wildwood", "state": "NJ"}}}
    }
    with patch("screamsheet.geocoding.requests.get", return_value=_mock_response(nws_payload)):
        by_coords = parse_weather_location({"lat": 38.99, "long": -74.82})
        assert by_coords == WeatherLocationOptions(lat=38.99, lon=-74.82, location_name="Wildwood, NJ")

    # 4. Offline reverse-geocode fallback formats coordinates cleanly
    clear_geocode_cache()
    with patch("screamsheet.geocoding.requests.get", side_effect=RuntimeError("offline")):
        offline_coords = parse_weather_location({"lat": 35.1234, "lon": -106.5678})
        assert offline_coords == WeatherLocationOptions(
            lat=35.1234,
            lon=-106.5678,
            location_name="35.1234, -106.5678",
        )


def test_custom_sheet_and_config_accept_name_only_or_coords_only(tmp_path: Path) -> None:
    def _fake_get(url: str, **kwargs):
        params = kwargs.get("params") or {}
        q = str(params.get("q") or "")
        if "Stowe" in q:
            return _mock_response([{"lat": "44.4654", "lon": "-72.6874"}])
        if "Wildwood" in q:
            return _mock_response([{"lat": "38.9900", "lon": "-74.8200"}])
        if "api.weather.gov/points/44.4654,-72.6874" in url:
            return _mock_response(
                {"properties": {"relativeLocation": {"properties": {"city": "Stowe", "state": "VT"}}}}
            )
        return _mock_response([])

    with patch("screamsheet.geocoding.requests.get", side_effect=_fake_get):
        custom = build_custom_sheet_options_from_dict(
            sheet_key="trip_sheet",
            raw={
                "screamsheet_title": "Vermont Trip",
                "location": {"name": "Stowe, VT"},
                "components": [
                    {"type": "weather"},
                    {"type": "weather", "location": "Wildwood, NJ"},
                ],
            },
        )
        assert custom.weather == WeatherLocationOptions(
            lat=44.4654, lon=-72.6874, location_name="Stowe, VT"
        )
        assert custom.components[0].weather == WeatherLocationOptions(
            lat=44.4654, lon=-72.6874, location_name="Stowe, VT"
        )
        assert custom.components[1].weather == WeatherLocationOptions(
            lat=38.99, lon=-74.82, location_name="Wildwood, NJ"
        )

        cfg_path = tmp_path / "config.yaml"
        cfg_path.write_text(
            yaml.dump(
                {
                    "weather": {
                        "briefing": {"name": "Stowe, VT"},
                        "mlb_news": {"lat": 44.4654, "long": -72.6874},
                    },
                    "sky": {"location_name": "Stowe, VT"},
                    "weather_patterns": {
                        "locations": [{"name": "Stowe, VT"}],
                    },
                }
            ),
            encoding="utf-8",
        )
        cfg = load_config(cfg_path)
        assert cfg.weather.briefing.location_name == "Stowe, VT"
        assert cfg.weather.briefing.lat == pytest.approx(44.4654)
        assert cfg.weather.mlb_news.location_name == "Stowe, VT"
        assert cfg.weather.mlb_news.lon == pytest.approx(-72.6874)
        assert cfg.sky.location_name == "Stowe, VT"
        assert cfg.sky.lat == pytest.approx(44.4654)
        assert cfg.weather_patterns.locations[0].name == "Stowe, VT"
        assert cfg.weather_patterns.locations[0].lat == pytest.approx(44.4654)
