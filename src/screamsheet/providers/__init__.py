"""Data providers for different sports and news sources."""
from .mlb_provider import MLBDataProvider
from .nhl_provider import NHLDataProvider
from .nfl_provider import NFLDataProvider
from .nba_provider import NBADataProvider
from .mlb_trade_rumors_provider import MLBTradeRumorsProvider
from .mlb_news_rss_provider import MLBNewsRssProvider
from .nhl_news_rss_provider import NHLNewsRssProvider
from .nfl_news_provider import NFLNewsProvider
from .political_news_provider import (
    PoliticalNewsProvider,
    PoliticalRSSProvider,
    WhiteHouseProvider,
)
from .news_sources import (
    DEFAULT_SHEET_SOURCES,
    NEWS_SOURCE_CATALOG,
    NewsSourceSpec,
    ResolvedNewsSource,
    UnifiedNewsProvider,
    resolve_news_sources,
)
from .weather_provider import WeatherProvider
from .teleconnection_provider import TeleconnectionProvider
from .mjo_provider import MJOProvider
from .enso_provider import ENSOProvider
from .stratosphere_provider import StratosphereProvider
from .nws_patterns_provider import NWSWeatherPatternsProvider
from .climate_history_provider import ClimateHistoryProvider
from .snow_provider import SnowProvider
from .space_weather_provider import SpaceWeatherProvider
from .teleconnection_effects_provider import TeleconnectionEffectsProvider
from .calvin_hobbes_provider import CalvinHobbesProvider
from .gocomics_provider import GoComicsProvider, resolve_comic_spec
from .peanuts_provider import PeanutsSearchProvider

__all__ = [
    "MLBDataProvider",
    "NHLDataProvider",
    "NFLDataProvider",
    "NBADataProvider",
    "MLBTradeRumorsProvider",
    "MLBNewsRssProvider",
    "NHLNewsRssProvider",
    "NFLNewsProvider",
    "PoliticalNewsProvider",
    "PoliticalRSSProvider",
    "WhiteHouseProvider",
    "UnifiedNewsProvider",
    "NEWS_SOURCE_CATALOG",
    "NewsSourceSpec",
    "ResolvedNewsSource",
    "DEFAULT_SHEET_SOURCES",
    "resolve_news_sources",
    "WeatherProvider",
    "TeleconnectionProvider",
    "TeleconnectionEffectsProvider",
    "MJOProvider",
    "ENSOProvider",
    "StratosphereProvider",
    "NWSWeatherPatternsProvider",
    "ClimateHistoryProvider",
    "SnowProvider",
    "SpaceWeatherProvider",
    "CalvinHobbesProvider",
    "GoComicsProvider",
    "PeanutsSearchProvider",
    "resolve_comic_spec",
]
