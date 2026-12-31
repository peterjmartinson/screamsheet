"""ScreamsheetOrder contract — the public input model for the screamsheet engine.

Each field on ScreamsheetOrder maps to one sheet type.  A field set to ``None``
means "do not generate that sheet".  The presence of a non-None value is
sufficient to trigger generation.

Callers (including the CLI and external orchestration layers) construct a
ScreamsheetOrder and pass it to ``runner.run_order()``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .geocoding import resolve_location_tuple


class OrderValidationError(ValueError):
    """Raised when a ScreamsheetOrder or any of its nested options are invalid."""


@dataclass
class TeamEntry:
    """A single team with its provider ID and display name."""

    id: int
    name: str

    def __post_init__(self) -> None:
        if self.id <= 0:
            raise OrderValidationError(
                f"TeamEntry.id must be a positive integer, got {self.id!r}"
            )
        if not self.name:
            raise OrderValidationError("TeamEntry.name must not be empty")


@dataclass
class WeatherLocationOptions:
    """Lat/lon and display name for a weather location."""

    lat: float
    lon: float
    location_name: str


def parse_weather_location(
    raw: Any,
    default: WeatherLocationOptions | None = None,
    *,
    allow_name_key: bool = True,
    use_cache: bool = True,
    db_path: Path | None = None,
) -> WeatherLocationOptions | None:
    """Resolve a string, mapping (name and/or lat+lon/long), or options object into ``WeatherLocationOptions``."""
    if isinstance(raw, WeatherLocationOptions):
        return raw
    default_tuple = (
        (default.lat, default.lon, default.location_name)
        if default is not None
        else None
    )
    resolved = resolve_location_tuple(
        raw,
        default=default_tuple,
        allow_name_key=allow_name_key,
        use_cache=use_cache,
        db_path=db_path,
    )
    if resolved is None:
        return None
    return WeatherLocationOptions(
        lat=resolved[0],
        lon=resolved[1],
        location_name=resolved[2],
    )


@dataclass
class PersonOptions:
    """Birth details for a horoscope reading (used by the Sky Tonight sheet)."""

    name: str
    birth_date: str = ""       # YYYY-MM-DD
    birth_time: str = ""       # HH:MM (24-hour)
    birth_location: str = ""
    sun_sign: str = ""
    moon_sign: str = ""
    ascendant: str = ""
    lat: float | None = None
    lon: float | None = None
    horoscope_style: str | None = None   # "kepler" | "playbook" | None (defaults to sky.horoscope_style)
    extra_instructions: str | list[str] | None = None


@dataclass
class NHLOrderOptions:
    """Options for the NHL sports / standings sheet."""

    favorite_teams: list[TeamEntry] = field(default_factory=list)
    mad_fan: bool = False
    title: str | None = None


@dataclass
class MLBOrderOptions:
    """Options for the MLB sports sheet."""

    favorite_teams: list[TeamEntry] = field(default_factory=list)
    news_names: list[str] = field(default_factory=list)
    mad_fan: bool = False
    title: str | None = None


@dataclass
class NBAOrderOptions:
    """Options for the NBA sports sheet."""

    favorite_teams: list[TeamEntry] = field(default_factory=list)
    mad_fan: bool = False
    title: str | None = None


@dataclass
class MLSOrderOptions:
    """Options for the MLS sports sheet."""

    favorite_teams: list[TeamEntry] = field(default_factory=list)
    mad_fan: bool = False
    title: str | None = None


@dataclass
class NFLOrderOptions:
    """Options for the NFL sports sheet."""

    favorite_teams: list[TeamEntry] = field(default_factory=list)
    mad_fan: bool = False
    title: str | None = None


@dataclass
class MLBNewsOrderOptions:
    """Options for the MLB News sheet."""

    news_names: list[str] = field(default_factory=list)
    weather: WeatherLocationOptions | None = None
    sources: list[Any] | None = None
    title: str | None = None


@dataclass
class NHLNewsOrderOptions:
    """Options for the NHL News sheet."""

    news_names: list[str] = field(default_factory=list)
    weather: WeatherLocationOptions | None = None
    sources: list[Any] | None = None
    title: str | None = None


@dataclass
class FrenchMLBNewsOrderOptions:
    """Options for the French MLB News sheet."""

    news_names: list[str] = field(default_factory=list)
    title: str | None = None


@dataclass
class MLBTradeRumorsOrderOptions:
    """Options for the MLB Trade Rumors sheet."""

    news_names: list[str] = field(default_factory=list)
    weather: WeatherLocationOptions | None = None
    sources: list[Any] | None = None
    title: str | None = None


@dataclass
class PresidentialOrderOptions:
    """Options for the Presidential sheet."""

    weather: WeatherLocationOptions | None = None
    sources: list[Any] | None = None
    title: str | None = None


@dataclass
class SkyOrderOptions:
    """Options for the Sky Tonight sheet."""

    lat: float = 40.0
    lon: float = -75.0
    location_name: str = "My Location"
    people: list[PersonOptions] = field(default_factory=list)
    horoscope_style: str = "kepler"
    title: str | None = None


@dataclass
class WorldCupOrderOptions:
    """Options for the FIFA World Cup sheet."""

    favorite_teams: list[TeamEntry] = field(default_factory=list)
    mad_fan: bool = False
    title: str | None = None


@dataclass
class SoccerOrderOptions:
    """Options for the International Soccer sheet."""

    favorite_teams: list[TeamEntry] = field(default_factory=list)
    favorite_players: list[Any] = field(default_factory=list)
    leagues: list[Any] = field(default_factory=list)
    standings: list[Any] = field(default_factory=list)
    mad_fan: bool = False
    title: str | None = None


@dataclass
class HomeRunDerbyOrderOptions:
    """Options for the MLB Home Run Derby sheet."""

    game_pk: int | None = None
    title: str | None = None


@dataclass
class BriefingOrderOptions:
    """Options for the Morning Briefing sheet."""

    subscriber_name: str = ""
    payload: dict = field(default_factory=dict)
    api_url: str = ""
    weather: WeatherLocationOptions | None = None
    upcoming_days: int = 1
    include_xkcd: bool = True
    include_email_news: bool = True
    gmail_label: str = "Morning Briefing"
    important_senders: list[str] = field(default_factory=list)
    latest_email_per_sender: bool = True
    unread_important_only: bool = True
    timezone: str = "America/New_York"
    title: str | None = None
    comic: str | None = None
    assignee: str | None = None
    tasks_heading: str | None = None


@dataclass
class OutputOrderOptions:
    """Destination directory for generated PDFs."""

    directory: str = ""


@dataclass
class WeatherPatternsOrderOptions:
    """Options for the Climate / Weather Patterns screamsheet."""

    weather: WeatherLocationOptions | None = None
    locations: list[dict[str, Any]] = field(default_factory=list)
    history_days: int = 60
    forecast_days: int = 14
    charts: dict[str, bool] = field(default_factory=dict)
    narrative_enabled: bool = True
    narrative_max_words: int = 160
    title: str | None = None



@dataclass
class ComponentSpec:
    """Specification for a single component in a custom component-based screamsheet."""

    type: str
    title: str | None = None
    teams: list[Any] = field(default_factory=list)
    max_articles: int = 4
    mad_fan: bool = False
    weather: WeatherLocationOptions | None = None
    options: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.type or not str(self.type).strip():
            raise OrderValidationError("ComponentSpec.type must not be empty")
        if self.max_articles is not None and self.max_articles < 1:
            raise OrderValidationError(
                f"ComponentSpec.max_articles must be >= 1, got {self.max_articles!r}"
            )


@dataclass
class CustomSheetOrderOptions:
    """Options for a custom component-based screamsheet defined in subscriber YAML."""

    sheet_key: str = "custom"
    screamsheet_title: str = "Screamsheet"
    subtitle: str | None = None
    components: list[ComponentSpec] = field(default_factory=list)
    weather: WeatherLocationOptions | None = None

    def __post_init__(self) -> None:
        if not self.sheet_key or not str(self.sheet_key).strip():
            raise OrderValidationError("CustomSheetOrderOptions.sheet_key must not be empty")
        if not self.screamsheet_title or not str(self.screamsheet_title).strip():
            self.screamsheet_title = "Screamsheet"


@dataclass
class ScreamsheetOrder:
    """Complete input contract for the screamsheet engine.

    Set a field to a non-None options object to include that sheet.
    Leave a field as ``None`` to skip it entirely.
    """

    output: OutputOrderOptions | None = None
    # --- active batch sheets (generated in this order) ---
    briefing: BriefingOrderOptions | None = None
    mlb: MLBOrderOptions | None = None
    mlb_news: MLBNewsOrderOptions | None = None
    french_mlb_news: FrenchMLBNewsOrderOptions | None = None
    nhl_news: NHLNewsOrderOptions | None = None
    presidential: PresidentialOrderOptions | None = None
    sky: SkyOrderOptions | None = None
    # --- inactive / on-demand sheets (set to None in batch, available via --single) ---
    soccer: SoccerOrderOptions | None = None
    worldcup: WorldCupOrderOptions | None = None
    nhl: NHLOrderOptions | None = None
    nba: NBAOrderOptions | None = None
    mls: MLSOrderOptions | None = None
    nfl: NFLOrderOptions | None = None
    mlb_trade_rumors: MLBTradeRumorsOrderOptions | None = None
    home_run_derby: HomeRunDerbyOrderOptions | None = None
    weather_patterns: WeatherPatternsOrderOptions | None = None
    # --- custom component-based screamsheets ---
    custom_sheets: list[CustomSheetOrderOptions] = field(default_factory=list)


@dataclass
class ScreamsheetResult:
    """Return value of runner.run_order()."""

    subscriber_name: str
    sheets_generated: list[str] = field(default_factory=list)
    options_summary: dict[str, list[str]] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    sheets_skipped: list[str] = field(default_factory=list)


_RESERVED_COMPONENT_KEYS: frozenset[str] = frozenset(
    {
        "type",
        "title",
        "teams",
        "favorite_teams",
        "max_articles",
        "mad_fan",
        "weather",
        "location",
        "options",
    }
)


def build_custom_sheet_options_from_dict(
    sheet_key: str,
    raw: dict[str, Any],
    default_weather: WeatherLocationOptions | None = None,
) -> CustomSheetOrderOptions:
    """Parse a custom screamsheet YAML dictionary (containing ``components:``) into ``CustomSheetOrderOptions``."""
    screamsheet_title = str(raw.get("screamsheet_title") or raw.get("title") or "Screamsheet")
    subtitle = str(raw["subtitle"]) if raw.get("subtitle") is not None else None

    sheet_weather = default_weather
    loc_raw = raw.get("weather") if "weather" in raw else raw.get("location")
    if loc_raw is not None:
        sheet_weather = parse_weather_location(loc_raw, default=default_weather)

    sheet_teams = raw.get("teams", raw.get("favorite_teams", [])) or []
    if isinstance(sheet_teams, str):
        sheet_teams = [sheet_teams]
    sheet_extra: dict[str, Any] = {}
    for k in ("players", "favorite_players", "leagues", "standings", "standings_leagues"):
        if k in raw and raw[k] is not None:
            sheet_extra[k] = raw[k]

    specs: list[ComponentSpec] = []
    for item in raw.get("components", []) or []:
        if isinstance(item, str):
            specs.append(
                ComponentSpec(
                    type=item.strip(),
                    teams=list(sheet_teams),
                    weather=sheet_weather,
                    options=dict(sheet_extra),
                )
            )
            continue
        if not isinstance(item, dict) or not item.get("type"):
            continue
        comp_type = str(item["type"]).strip()
        comp_title = str(item["title"]) if item.get("title") is not None else None
        raw_teams = item.get("teams", item.get("favorite_teams", [])) or sheet_teams or []
        if isinstance(raw_teams, str):
            raw_teams = [raw_teams]
        max_articles = int(item.get("max_articles", 4))
        mad_fan = bool(item.get("mad_fan", raw.get("mad_fan", False)))

        comp_weather = sheet_weather
        comp_loc = item.get("weather") if "weather" in item else item.get("location")
        if comp_loc is not None:
            comp_weather = parse_weather_location(comp_loc, default=sheet_weather)

        extra_options: dict[str, Any] = dict(sheet_extra)
        extra_options.update(dict(item.get("options") or {}))
        for k, v in item.items():
            if k not in _RESERVED_COMPONENT_KEYS:
                extra_options[k] = v

        specs.append(
            ComponentSpec(
                type=comp_type,
                title=comp_title,
                teams=list(raw_teams),
                max_articles=max_articles,
                mad_fan=mad_fan,
                weather=comp_weather,
                options=extra_options,
            )
        )

    return CustomSheetOrderOptions(
        sheet_key=sheet_key,
        screamsheet_title=screamsheet_title,
        subtitle=subtitle,
        components=specs,
        weather=sheet_weather,
    )
