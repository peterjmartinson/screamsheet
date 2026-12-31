"""User preference configuration for the screamsheet system.

Reads config.yaml from the project root and exposes typed dataclasses.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import yaml

from .geocoding import resolve_location_tuple

# Project root is three levels above this file:
#   src/screamsheet/config.py  →  src/screamsheet/  →  src/  →  project root
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_CONFIG_PATH = _PROJECT_ROOT / "config.yaml"


@dataclass
class TeamEntry:
    """A single team with its provider ID and display name."""
    id: int
    name: str


@dataclass
class SportConfig:
    """Configuration for a single sport."""
    favorite_teams: List[TeamEntry] = field(default_factory=list)
    mad_fan: bool = False


@dataclass
class MLBConfig(SportConfig):
    """MLB-specific configuration, which adds short news-filter names."""
    news_names: List[str] = field(default_factory=list)


@dataclass
class NHLConfig(SportConfig):
    """NHL-specific configuration, which adds short news-filter names."""
    news_names: List[str] = field(default_factory=list)


@dataclass
class WorldCupConfig(SportConfig):
    """WorldCup-specific configuration, which adds short news-filter names."""
    news_names: List[str] = field(default_factory=list)


@dataclass
class SoccerConfig(SportConfig):
    """International Soccer configuration."""
    pass


@dataclass
class FrenchMLBConfig:
    """French MLB news-filter names."""
    news_names: List[str] = field(default_factory=list)


@dataclass
class WeatherLocationConfig:
    """Lat/lon and display name for a weather location."""
    lat: float
    lon: float
    location_name: str


@dataclass
class WeatherConfig:
    """Weather location config for each screamsheet type."""
    presidential: WeatherLocationConfig = field(
        default_factory=lambda: WeatherLocationConfig(38.8951, -77.0364, "Washington, DC")
    )
    mlb_news: WeatherLocationConfig = field(
        default_factory=lambda: WeatherLocationConfig(40.02, -75.34, "Bryn Mawr, PA")
    )
    nhl_news: WeatherLocationConfig = field(
        default_factory=lambda: WeatherLocationConfig(40.02, -75.34, "Bryn Mawr, PA")
    )
    briefing: WeatherLocationConfig = field(
        default_factory=lambda: WeatherLocationConfig(40.02, -75.34, "Bryn Mawr, PA")
    )
    weather_patterns: WeatherLocationConfig = field(
        default_factory=lambda: WeatherLocationConfig(40.02, -75.34, "Bryn Mawr, PA")
    )


@dataclass
class BriefingConfig:
    """Configuration for Morning Briefing screamsheet."""
    api_url: str = ""
    subscriber_name: str = ""
    payload: dict = field(default_factory=dict)
    upcoming_days: int = 1
    include_xkcd: bool = True
    include_email_news: bool = True
    gmail_label: str = "Morning Briefing"
    important_senders: List[str] = field(default_factory=list)
    latest_email_per_sender: bool = True
    unread_important_only: bool = True
    timezone: str = "America/New_York"
    comic: Optional[str] = None
    assignee: Optional[str] = None
    tasks_heading: Optional[str] = None
    weather: WeatherLocationConfig = field(
        default_factory=lambda: WeatherLocationConfig(40.02, -75.34, "Bryn Mawr, PA")
    )


@dataclass
class PersonConfig:
    """Birth details for a horoscope reading."""
    name: str
    birth_date: str = ""          # YYYY-MM-DD
    birth_time: str = ""          # HH:MM (24-hour)
    birth_location: str = ""
    sun_sign: str = ""
    moon_sign: str = ""
    ascendant: str = ""
    lat: Optional[float] = None
    lon: Optional[float] = None
    horoscope_style: Optional[str] = None   # "kepler" | "playbook" | None (defaults to sky.horoscope_style)
    extra_instructions: Optional[Union[str, List[str]]] = None   # Custom prompt instructions for this person


@dataclass
class SkyConfig:
    """Location config for the sky tonight screamsheet."""
    lat: float = 40.0
    lon: float = -75.0
    location_name: str = "My Location"
    people: List[PersonConfig] = field(default_factory=list)
    horoscope_style: str = "kepler"         # Default horoscope style for the sheet: "kepler" | "playbook"


@dataclass
class OutputConfig:
    """Output directory configuration for generated PDF files."""
    directory: str = ""


@dataclass
class DbConfig:
    """Database path configuration.

    Leave ``path`` empty to use the platform default (~/database/screamsheet.db).
    Set it to override, e.g. for a non-standard deployment location.
    The SCREAMSHEET_DB environment variable takes precedence over this setting.
    """
    path: str = ""


@dataclass
class NewsSheetConfig:
    """Configuration for a news screamsheet's cherry-picked sources and authority bonuses."""
    sources: List[Union[str, Dict[str, Any]]] = field(default_factory=list)


@dataclass
class NewsConfig:
    """News aggregation settings across screamsheets."""
    mlb_news: NewsSheetConfig = field(default_factory=NewsSheetConfig)
    nhl_news: NewsSheetConfig = field(default_factory=NewsSheetConfig)
    nfl_news: NewsSheetConfig = field(default_factory=NewsSheetConfig)
    mlb_trade_rumors: NewsSheetConfig = field(default_factory=NewsSheetConfig)
    presidential: NewsSheetConfig = field(default_factory=NewsSheetConfig)


@dataclass
class WeatherPatternsLocationConfig:
    """Configured location for the Weather Patterns screamsheet."""
    name: str
    lat: float
    lon: float
    station: Optional[str] = None
    snow_station: Optional[str] = None


@dataclass
class WeatherPatternsChartsConfig:
    """Toggle individual charts on the Weather Patterns screamsheet."""
    teleconnections: bool = True
    polar_vortex: bool = True
    mjo: bool = True
    enso: bool = True
    forecast_evolution: bool = False
    local_pressure: bool = True
    local_temperature: bool = True
    snow: bool = True
    space_weather: bool = True


@dataclass
class WeatherPatternsNarrativeConfig:
    """LLM narrative configuration for the Weather Patterns screamsheet."""
    enabled: bool = True
    max_words: int = 160
    include_afd: bool = True


@dataclass
class WeatherPatternsConfig:
    """Configuration for the Climate / Weather Patterns screamsheet."""
    weather: WeatherLocationConfig = field(
        default_factory=lambda: WeatherLocationConfig(40.02, -75.34, "Bryn Mawr, PA")
    )
    locations: List[WeatherPatternsLocationConfig] = field(
        default_factory=lambda: [
            WeatherPatternsLocationConfig(
                name="Bryn Mawr, PA",
                lat=40.02,
                lon=-75.34,
            ),
        ]
    )
    history_days: int = 60
    forecast_days: int = 14
    climate_db_path: str = ""
    teleconnections_dir: str = ""
    charts: WeatherPatternsChartsConfig = field(default_factory=WeatherPatternsChartsConfig)
    narrative: WeatherPatternsNarrativeConfig = field(default_factory=WeatherPatternsNarrativeConfig)
    title: Optional[str] = None


@dataclass
class ScreamsheetConfig:
    """Top-level config object, one SportConfig per sport."""
    nhl: NHLConfig = field(default_factory=NHLConfig)
    mlb: MLBConfig = field(default_factory=MLBConfig)
    worldcup: WorldCupConfig = field(default_factory=WorldCupConfig)
    soccer: SoccerConfig = field(default_factory=SoccerConfig)
    french_mlb: FrenchMLBConfig = field(default_factory=FrenchMLBConfig)
    nba: SportConfig = field(default_factory=SportConfig)
    nfl: SportConfig = field(default_factory=SportConfig)
    weather: WeatherConfig = field(default_factory=WeatherConfig)
    weather_patterns: WeatherPatternsConfig = field(default_factory=WeatherPatternsConfig)
    sky: SkyConfig = field(default_factory=SkyConfig)
    briefing: BriefingConfig = field(default_factory=BriefingConfig)
    news: NewsConfig = field(default_factory=NewsConfig)
    branding: str = ""
    output: OutputConfig = field(default_factory=OutputConfig)
    database: DbConfig = field(default_factory=DbConfig)


def _parse_output(raw: dict) -> OutputConfig:
    return OutputConfig(
        directory=str(raw.get("directory", "")),
    )


def _parse_db(raw: dict) -> DbConfig:
    return DbConfig(path=str(raw.get("path", "")))


def _parse_sport(raw: dict) -> SportConfig:
    teams = [TeamEntry(id=t["id"], name=t["name"]) for t in raw.get("favorite_teams", [])]
    mad_fan = bool(raw.get("mad_fan", False))
    return SportConfig(favorite_teams=teams, mad_fan=mad_fan)


def _parse_mlb(raw: dict) -> MLBConfig:
    teams = [TeamEntry(id=t["id"], name=t["name"]) for t in raw.get("favorite_teams", [])]
    news_names = raw.get("news_names", [])
    mad_fan = bool(raw.get("mad_fan", False))
    return MLBConfig(favorite_teams=teams, news_names=news_names, mad_fan=mad_fan)


def _parse_worldcup(raw: dict) -> WorldCupConfig:
    teams = [TeamEntry(id=t["id"], name=t["name"]) for t in raw.get("favorite_teams", [])]
    mad_fan = bool(raw.get("mad_fan", False))
    return WorldCupConfig(favorite_teams=teams, mad_fan=mad_fan)


def _parse_soccer(raw: dict) -> SoccerConfig:
    teams = [TeamEntry(id=t["id"], name=t["name"]) for t in raw.get("favorite_teams", [])]
    mad_fan = bool(raw.get("mad_fan", False))
    return SoccerConfig(favorite_teams=teams, mad_fan=mad_fan)


def _parse_nhl(raw: dict) -> NHLConfig:
    teams = [TeamEntry(id=t["id"], name=t["name"]) for t in raw.get("favorite_teams", [])]
    news_names = raw.get("news_names", [])
    mad_fan = bool(raw.get("mad_fan", False))
    return NHLConfig(favorite_teams=teams, news_names=news_names, mad_fan=mad_fan)


def _parse_french_mlb(raw: dict) -> FrenchMLBConfig:
    news_names = raw.get("news_names", [])
    return FrenchMLBConfig(news_names=news_names)


def _parse_weather_location(
    raw: Any,
    default_lat: float,
    default_lon: float,
    default_name: str,
) -> WeatherLocationConfig:
    resolved = resolve_location_tuple(
        raw,
        default=(default_lat, default_lon, default_name),
    )
    assert resolved is not None
    return WeatherLocationConfig(
        lat=resolved[0],
        lon=resolved[1],
        location_name=resolved[2],
    )


def _parse_weather(raw: dict) -> WeatherConfig:
    return WeatherConfig(
        presidential=_parse_weather_location(
            raw.get("presidential", {}), 38.8951, -77.0364, "Washington, DC"
        ),
        mlb_news=_parse_weather_location(
            raw.get("mlb_news", {}), 40.02, -75.34, "Bryn Mawr, PA"
        ),
        nhl_news=_parse_weather_location(
            raw.get("nhl_news", {}), 40.02, -75.34, "Bryn Mawr, PA"
        ),
        briefing=_parse_weather_location(
            raw.get("briefing", {}), 40.02, -75.34, "Bryn Mawr, PA"
        ),
        weather_patterns=_parse_weather_location(
            raw.get("weather_patterns", raw.get("climate", {})), 40.02, -75.34, "Bryn Mawr, PA"
        ),
    )


def _parse_person(raw: dict) -> PersonConfig:
    lat_val = raw.get("lat")
    lon_val = raw.get("lon")
    raw_style = raw.get("horoscope_style")
    horoscope_style = str(raw_style) if raw_style is not None else None
    raw_extra = raw.get("extra_instructions")
    extra_instructions: Optional[Union[str, List[str]]] = None
    if isinstance(raw_extra, list):
        extra_instructions = [str(x) for x in raw_extra]
    elif raw_extra is not None:
        extra_instructions = str(raw_extra)
    return PersonConfig(
        name=str(raw.get("name", "Unknown")),
        birth_date=str(raw.get("birth_date", "")),
        birth_time=str(raw.get("birth_time", "")),
        birth_location=str(raw.get("birth_location", "")),
        sun_sign=str(raw.get("sun_sign", "")),
        moon_sign=str(raw.get("moon_sign", "")),
        ascendant=str(raw.get("ascendant", "")),
        lat=float(lat_val) if lat_val is not None else None,
        lon=float(lon_val) if lon_val is not None else None,
        horoscope_style=horoscope_style,
        extra_instructions=extra_instructions,
    )


def _parse_sky(raw: Any) -> SkyConfig:
    if isinstance(raw, str):
        resolved = resolve_location_tuple(raw, default=(40.0, -75.0, "My Location"))
        assert resolved is not None
        return SkyConfig(lat=resolved[0], lon=resolved[1], location_name=resolved[2])
    raw = raw or {}
    sheet_style = str(raw.get("horoscope_style", "kepler"))
    people = [_parse_person(p) for p in raw.get("people", [])]
    resolved = resolve_location_tuple(raw, default=(40.0, -75.0, "My Location"))
    assert resolved is not None
    return SkyConfig(
        lat=resolved[0],
        lon=resolved[1],
        location_name=resolved[2],
        people=people,
        horoscope_style=sheet_style,
    )


def _parse_briefing(raw: dict, weather_cfg: WeatherConfig) -> BriefingConfig:
    api_url = str(raw.get("api_url", ""))
    subscriber_name = str(raw.get("subscriber_name", raw.get("name", "")))
    payload = raw.get("payload", {})
    upcoming_days = int(raw.get("upcoming_days", 1))
    include_xkcd = bool(raw.get("include_xkcd", True))
    include_email_news = bool(raw.get("include_email_news", True))
    gmail_cfg = raw.get("gmail", {})
    gmail_label = str(raw.get("gmail_label", gmail_cfg.get("label", "Morning Briefing")))
    important_senders = [str(x) for x in raw.get("important_senders", [])]
    latest_email_per_sender = bool(raw.get("latest_email_per_sender", True))
    unread_important_only = bool(
        raw.get("unread_important_only", raw.get("important_unread_only", True))
    )
    timezone = str(raw.get("timezone", "America/New_York"))
    raw_comic = raw.get("comic")
    comic = str(raw_comic).strip() if (raw_comic is not None and str(raw_comic).strip()) else None
    raw_assignee = raw.get("assignee", raw.get("kid"))
    assignee = str(raw_assignee).strip() if (raw_assignee is not None and str(raw_assignee).strip()) else None
    raw_tasks_heading = raw.get("tasks_heading")
    tasks_heading = (
        str(raw_tasks_heading).strip()
        if (raw_tasks_heading is not None and str(raw_tasks_heading).strip())
        else None
    )
    weather_raw = raw.get("weather", {})
    if weather_raw:
        weather_loc = _parse_weather_location(weather_raw, 40.02, -75.34, "Bryn Mawr, PA")
    else:
        weather_loc = weather_cfg.briefing
    return BriefingConfig(
        api_url=api_url,
        subscriber_name=subscriber_name,
        payload=payload,
        upcoming_days=upcoming_days,
        include_xkcd=include_xkcd,
        include_email_news=include_email_news,
        gmail_label=gmail_label,
        important_senders=important_senders,
        latest_email_per_sender=latest_email_per_sender,
        unread_important_only=unread_important_only,
        timezone=timezone,
        comic=comic,
        assignee=assignee,
        tasks_heading=tasks_heading,
        weather=weather_loc,
    )


def _parse_news_sheet(raw: dict) -> NewsSheetConfig:
    raw = raw or {}
    sources_raw = raw.get("sources") or []
    sources: List[Union[str, Dict[str, Any]]] = []
    if isinstance(sources_raw, list):
        for item in sources_raw:
            if isinstance(item, str) and item.strip():
                sources.append(item.strip())
            elif isinstance(item, dict):
                sources.append(dict(item))
    return NewsSheetConfig(sources=sources)


def _parse_news(raw: dict) -> NewsConfig:
    raw = raw or {}
    return NewsConfig(
        mlb_news=_parse_news_sheet(raw.get("mlb_news", {})),
        nhl_news=_parse_news_sheet(raw.get("nhl_news", {})),
        nfl_news=_parse_news_sheet(raw.get("nfl_news", {})),
        mlb_trade_rumors=_parse_news_sheet(raw.get("mlb_trade_rumors", {})),
        presidential=_parse_news_sheet(raw.get("presidential", {})),
    )


def _parse_weather_patterns(
    raw: dict, weather_cfg: Optional[WeatherConfig] = None
) -> WeatherPatternsConfig:
    raw = raw or {}
    default_w = (
        weather_cfg.weather_patterns
        if weather_cfg is not None
        else WeatherLocationConfig(40.02, -75.34, "Bryn Mawr, PA")
    )

    weather_raw = raw.get("weather") if "weather" in raw else raw.get("location")
    if weather_raw is not None:
        weather_loc = _parse_weather_location(
            weather_raw, default_w.lat, default_w.lon, default_w.location_name
        )
    else:
        resolved_top = resolve_location_tuple(
            raw,
            default=(default_w.lat, default_w.lon, default_w.location_name),
            allow_name_key=True,
        )
        assert resolved_top is not None
        weather_loc = WeatherLocationConfig(
            lat=resolved_top[0],
            lon=resolved_top[1],
            location_name=resolved_top[2],
        )

    locs_raw = raw.get("locations")
    locations: List[WeatherPatternsLocationConfig] = []
    if isinstance(locs_raw, list) and locs_raw:
        for item in locs_raw:
            resolved_item = resolve_location_tuple(item, default=None)
            if resolved_item is None:
                continue
            station_val = item.get("station") if isinstance(item, dict) else None
            snow_station_val = item.get("snow_station") if isinstance(item, dict) else None
            locations.append(
                WeatherPatternsLocationConfig(
                    name=resolved_item[2],
                    lat=resolved_item[0],
                    lon=resolved_item[1],
                    station=str(station_val).strip() if station_val else None,
                    snow_station=str(snow_station_val).strip() if snow_station_val else None,
                )
            )
    if not locations:
        station_val = raw.get("station")
        snow_station_val = raw.get("snow_station")
        locations = [
            WeatherPatternsLocationConfig(
                name=weather_loc.location_name,
                lat=weather_loc.lat,
                lon=weather_loc.lon,
                station=str(station_val).strip() if station_val else None,
                snow_station=str(snow_station_val).strip() if snow_station_val else None,
            )
        ]

    charts_raw = raw.get("charts") or {}
    charts = WeatherPatternsChartsConfig(
        teleconnections=bool(charts_raw.get("teleconnections", True)),
        polar_vortex=bool(charts_raw.get("polar_vortex", True)),
        mjo=bool(charts_raw.get("mjo", True)),
        enso=bool(charts_raw.get("enso", True)),
        forecast_evolution=bool(charts_raw.get("forecast_evolution", False)),
        local_pressure=bool(charts_raw.get("local_pressure", True)),
        local_temperature=bool(charts_raw.get("local_temperature", True)),
        snow=bool(charts_raw.get("snow", True)),
        space_weather=bool(charts_raw.get("space_weather", True)),
    )

    narr_raw = raw.get("narrative") or {}
    narrative = WeatherPatternsNarrativeConfig(
        enabled=bool(narr_raw.get("enabled", True)),
        max_words=int(narr_raw.get("max_words", 160)),
        include_afd=bool(narr_raw.get("include_afd", True)),
    )

    return WeatherPatternsConfig(
        weather=weather_loc,
        locations=locations,
        history_days=int(raw.get("history_days", 60)),
        forecast_days=int(raw.get("forecast_days", 14)),
        climate_db_path=str(raw.get("climate_db_path", "") or ""),
        teleconnections_dir=str(raw.get("teleconnections_dir", "") or ""),
        charts=charts,
        narrative=narrative,
    )


def load_config(path: Path = _CONFIG_PATH) -> ScreamsheetConfig:
    """Load and parse config.yaml.

    Args:
        path: Path to the YAML config file. Defaults to <project_root>/config.yaml.

    Returns:
        Fully populated ScreamsheetConfig.

    Raises:
        FileNotFoundError: If the config file does not exist, with a hint to
            copy config.yaml.example.
    """
    if not path.exists():
        raise FileNotFoundError(
            f"Config file not found: {path}\n"
            f"Copy config.yaml.example to config.yaml and fill in your teams."
        )

    with open(path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)

    if raw is None:
        raw = {}

    weather = _parse_weather(raw.get("weather", {}))
    return ScreamsheetConfig(
        nhl=_parse_nhl(raw.get("nhl", {})),
        mlb=_parse_mlb(raw.get("mlb", {})),
        french_mlb=_parse_french_mlb(raw.get("french_mlb", {})),
        nba=_parse_sport(raw.get("nba", {})),
        nfl=_parse_sport(raw.get("nfl", {})),
        worldcup=_parse_worldcup(raw.get("worldcup", {})),
        soccer=_parse_soccer(raw.get("soccer", {})),
        weather=weather,
        weather_patterns=_parse_weather_patterns(raw.get("weather_patterns", {}), weather),
        sky=_parse_sky(raw.get("sky") or raw.get("sky_tonight") or {}),
        briefing=_parse_briefing(raw.get("briefing") or raw.get("morning_briefing") or {}, weather),
        news=_parse_news(raw.get("news", {})),
        branding=str(raw.get("branding", "")),
        output=_parse_output(raw.get("output", {})),
        database=_parse_db(raw.get("database", {})),
    )
