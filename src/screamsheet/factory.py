"""Factory for creating screamsheet instances."""
from typing import Any, Optional, List, Tuple
from datetime import datetime

from .sports import MLBScreamsheet, MLSScreamsheet, NHLScreamsheet, NFLScreamsheet, NBAScreamsheet, SoccerScreamsheet, FIFAWorldCupScreamsheet, MLBAllStarScreamsheet, HomeRunDerbyScreamsheet
from .news import MLBTradeRumorsScreamsheet, MLBNewsScreamsheet, NHLNewsScreamsheet, FrenchMLBNewsScreamsheet
from .political import PresidentialScreamsheet
from .sky.sky_tonight import SkyTonightScreamsheet
from .briefing import MorningBriefingScreamsheet, DEFAULT_AGENDA_ENDPOINT
from .components.custom_screamsheet import CustomScreamsheet
from .weather_patterns import WeatherPatternsScreamsheet
from .config import WeatherPatternsConfig


class ScreamsheetFactory:
    """
    Factory for creating screamsheet instances.
    
    Makes it easy to create screamsheets of different types without
    having to import and instantiate them directly.
    """
    

    @staticmethod
    def create_mlb_screamsheet(
        output_filename: str,
        team_id: Optional[int] = None,
        team_name: Optional[str] = None,
        date: Optional[datetime] = None,
        display_date: Optional[datetime] = None,
        favorite_teams: Optional[List[Tuple[int, str]]] = None,
        mad_fan: bool = False,
        title: Optional[str] = None,
    ) -> MLBScreamsheet:
        """
        Create an MLB screamsheet.
        
        Args:
            output_filename: Path to save the PDF
            team_id: MLB team ID (deprecated — use favorite_teams)
            team_name: Team name (deprecated — use favorite_teams)
            date: Target date for game data lookups (defaults to yesterday)
            display_date: Date shown in the subtitle header (defaults to date)
            favorite_teams: Priority-ordered list of (team_id, team_name) tuples.
            mad_fan: If True, generate an enraged hometown-fan recap on loss. Defaults to False.
            title: Optional custom title override for the screamsheet header.
            
        Returns:
            MLBScreamsheet instance
        """
        return MLBScreamsheet(
            output_filename=output_filename,
            team_id=team_id,
            team_name=team_name,
            date=date,
            display_date=display_date,
            favorite_teams=favorite_teams,
            mad_fan=mad_fan,
            title=title,
        )

    @staticmethod
    def create_mlb_allstar_screamsheet(
        output_filename: str,
        date: Optional[datetime] = None,
        display_date: Optional[datetime] = None,
        favorite_teams: Optional[List[Tuple[int, str]]] = None,
        title: Optional[str] = None,
    ) -> MLBAllStarScreamsheet:
        """
        Create an MLB All-Star Game screamsheet.

        Args:
            output_filename: Path to save the PDF
            date: Target date for game data lookups (defaults to yesterday)
            display_date: Date shown in the subtitle header (defaults to date)
            favorite_teams: Optional list of (team_id, team_name) tuples.
            title: Optional custom title override for the screamsheet header.

        Returns:
            MLBAllStarScreamsheet instance
        """
        return MLBAllStarScreamsheet(
            output_filename=output_filename,
            date=date,
            display_date=display_date,
            favorite_teams=favorite_teams,
            title=title,
        )

    
    @staticmethod
    def create_nhl_screamsheet(
        output_filename: str,
        team_id: Optional[int] = None,
        team_name: Optional[str] = None,
        date: Optional[datetime] = None,
        display_date: Optional[datetime] = None,
        favorite_teams: Optional[List[Tuple[int, str]]] = None,
        mad_fan: bool = False,
        title: Optional[str] = None,
    ) -> NHLScreamsheet:
        """
        Create an NHL screamsheet.
        
        Args:
            output_filename: Path to save the PDF
            team_id: NHL team ID (deprecated — use favorite_teams)
            team_name: Team name (deprecated — use favorite_teams)
            date: Target date for game data lookups (defaults to yesterday)
            display_date: Date shown in the subtitle header (defaults to date)
            favorite_teams: Priority-ordered list of (team_id, team_name) tuples.
            mad_fan: If True, generate an enraged hometown-fan recap on loss. Defaults to False.
            title: Optional custom title override for the screamsheet header.
            
        Returns:
            NHLScreamsheet instance
        """
        return NHLScreamsheet(
            output_filename=output_filename,
            team_id=team_id,
            team_name=team_name,
            date=date,
            display_date=display_date,
            favorite_teams=favorite_teams,
            mad_fan=mad_fan,
            title=title,
        )
    
    @staticmethod
    def create_nfl_screamsheet(
        output_filename: str,
        team_id: Optional[int] = None,
        team_name: Optional[str] = None,
        date: Optional[datetime] = None,
        display_date: Optional[datetime] = None,
        favorite_teams: Optional[List[Tuple[int, str]]] = None,
        mad_fan: bool = False,
        title: Optional[str] = None,
    ) -> NFLScreamsheet:
        """
        Create an NFL screamsheet.
        
        Args:
            output_filename: Path to save the PDF
            team_id: NFL team ID (deprecated — use favorite_teams)
            team_name: Team name (deprecated — use favorite_teams)
            date: Target date (defaults to yesterday)
            display_date: Publication date (defaults to today)
            favorite_teams: Priority-ordered list of (team_id, team_name) tuples.
            mad_fan: If True, enable fan rant on loss. Defaults to False.
            title: Optional custom title override for the screamsheet header.
            
        Returns:
            NFLScreamsheet instance
        """
        return NFLScreamsheet(
            output_filename=output_filename,
            team_id=team_id,
            team_name=team_name,
            date=date,
            display_date=display_date,
            favorite_teams=favorite_teams,
            mad_fan=mad_fan,
            title=title,
        )
    
    @staticmethod
    def create_nba_screamsheet(
        output_filename: str,
        team_id: Optional[int] = None,
        team_name: Optional[str] = None,
        date: Optional[datetime] = None,
        display_date: Optional[datetime] = None,
        favorite_teams: Optional[List[Tuple[int, str]]] = None,
        mad_fan: bool = False,
        title: Optional[str] = None,
    ) -> NBAScreamsheet:
        """
        Create an NBA screamsheet.
        
        Args:
            output_filename: Path to save the PDF
            team_id: NBA team ID (deprecated — use favorite_teams)
            team_name: Team name (deprecated — use favorite_teams)
            date: Target date (defaults to yesterday)
            display_date: Date shown in the subtitle header (defaults to date)
            favorite_teams: Priority-ordered list of (team_id, team_name) tuples.
            mad_fan: If True, generate an enraged hometown-fan recap on loss. Defaults to False.
            title: Optional custom title override for the screamsheet header.
            
        Returns:
            NBAScreamsheet instance
        """
        return NBAScreamsheet(
            output_filename=output_filename,
            team_id=team_id,
            team_name=team_name,
            date=date,
            display_date=display_date,
            favorite_teams=favorite_teams,
            mad_fan=mad_fan,
            title=title,
        )

    @staticmethod
    def create_mls_screamsheet(
        output_filename: str,
        team_id: Optional[int] = None,
        team_name: Optional[str] = None,
        date: Optional[datetime] = None,
        display_date: Optional[datetime] = None,
        favorite_teams: Optional[List[Tuple[int, str]]] = None,
        mad_fan: bool = False,
        title: Optional[str] = None,
    ) -> MLSScreamsheet:
        """
        Create an MLS screamsheet.

        Args:
            output_filename: Path to save the PDF
            team_id: MLS team ID (deprecated — use favorite_teams)
            team_name: Team name (deprecated — use favorite_teams)
            date: Target date (defaults to yesterday)
            display_date: Date shown in the subtitle header (defaults to date)
            favorite_teams: Priority-ordered list of (team_id, team_name) tuples.
            mad_fan: If True, generate an enraged hometown-fan recap on loss. Defaults to False.
            title: Optional custom title override for the screamsheet header.

        Returns:
            MLSScreamsheet instance
        """
        return MLSScreamsheet(
            output_filename=output_filename,
            team_id=team_id,
            team_name=team_name,
            date=date,
            display_date=display_date,
            favorite_teams=favorite_teams,
            mad_fan=mad_fan,
            title=title,
        )
    
    @staticmethod
    def create_mlb_trade_rumors_screamsheet(
        output_filename: str,
        favorite_teams: Optional[list] = None,
        max_articles: int = 4,
        include_weather: bool = True,
        weather_lat: float = 40.02,
        weather_lon: float = -75.34,
        weather_location_name: str = "Bryn Mawr, PA",
        date: Optional[datetime] = None,
        sources: Optional[list] = None,
        title: Optional[str] = None,
    ) -> MLBTradeRumorsScreamsheet:
        """
        Create an MLB Trade Rumors news screamsheet.
        """
        return MLBTradeRumorsScreamsheet(
            output_filename=output_filename,
            favorite_teams=favorite_teams,
            max_articles=max_articles,
            include_weather=include_weather,
            weather_lat=weather_lat,
            weather_lon=weather_lon,
            weather_location_name=weather_location_name,
            date=date,
            sources=sources,
            title=title,
        )
    
    @staticmethod
    def create_mlb_news_screamsheet(
        output_filename: str,
        favorite_teams: Optional[list] = None,
        include_weather: bool = True,
        weather_lat: float = 40.02,
        weather_lon: float = -75.34,
        weather_location_name: str = "Bryn Mawr, PA",
        date: Optional[datetime] = None,
        sources: Optional[list] = None,
        title: Optional[str] = None,
    ) -> MLBNewsScreamsheet:
        """
        Create an MLB News screamsheet sourced from MLB.com and secondary RSS feeds.
        """
        return MLBNewsScreamsheet(
            output_filename=output_filename,
            favorite_teams=favorite_teams,
            include_weather=include_weather,
            weather_lat=weather_lat,
            weather_lon=weather_lon,
            weather_location_name=weather_location_name,
            date=date,
            sources=sources,
            title=title,
        )

    @staticmethod
    def create_nhl_news_screamsheet(
        output_filename: str,
        favorite_teams: Optional[list] = None,
        include_weather: bool = True,
        weather_lat: float = 40.02,
        weather_lon: float = -75.34,
        weather_location_name: str = "Bryn Mawr, PA",
        date: Optional[datetime] = None,
        sources: Optional[list] = None,
        title: Optional[str] = None,
    ) -> NHLNewsScreamsheet:
        """
        Create an NHL News screamsheet sourced from NHL.com and secondary RSS feeds.
        """
        return NHLNewsScreamsheet(
            output_filename=output_filename,
            favorite_teams=favorite_teams,
            include_weather=include_weather,
            weather_lat=weather_lat,
            weather_lon=weather_lon,
            weather_location_name=weather_location_name,
            date=date,
            sources=sources,
            title=title,
        )

    @staticmethod
    def create_french_mlb_news_screamsheet(
        output_filename: str,
        favorite_teams: Optional[List[str]] = None,
        grok_api_key: Optional[str] = None,
        date: Optional[datetime] = None,
        title: Optional[str] = None,
    ) -> FrenchMLBNewsScreamsheet:
        """
        Create a French MLB News screamsheet.

        Scrapes RDS.ca and TVA Sports for French-language MLB articles,
        rewrites them at CEFR A2 and B2/C1 via Grok, and compiles a
        back-page vocabulary lexicon.

        Args:
            output_filename: Path to save the PDF.
            favorite_teams:  Short team names used to prioritise articles
                             (e.g. ``["Blue Jays", "Phillies"]``).
            grok_api_key:    xAI API key (defaults to ``GROK_API_KEY`` env var).
            date:            Target date (defaults to today).
            title:           Optional custom title override.

        Returns:
            FrenchMLBNewsScreamsheet instance.
        """
        return FrenchMLBNewsScreamsheet(
            output_filename=output_filename,
            favorite_teams=favorite_teams,
            grok_api_key=grok_api_key,
            date=date,
            title=title,
        )

    @staticmethod
    def create_presidential_screamsheet(
        output_filename: str,
        max_articles: int = 4,
        include_weather: bool = True,
        weather_lat: float = 38.8951,
        weather_lon: float = -77.0364,
        weather_location_name: str = "Washington, DC",
        date: Optional[datetime] = None,
        sources: Optional[list] = None,
        title: Optional[str] = None,
    ) -> PresidentialScreamsheet:
        """
        Create a Presidential Screamsheet.
        """
        return PresidentialScreamsheet(
            output_filename=output_filename,
            max_articles=max_articles,
            include_weather=include_weather,
            weather_lat=weather_lat,
            weather_lon=weather_lon,
            weather_location_name=weather_location_name,
            date=date,
            sources=sources,
            title=title,
        )

    @staticmethod
    def create_worldcup_screamsheet(
        output_filename: str,
        date: Optional[datetime] = None,
        title: Optional[str] = None,
    ) -> FIFAWorldCupScreamsheet:
        """
        Create a FIFA World Cup 2026 screamsheet.

        Fetches data from worldcup26.ir (no API key required).

        Args:
            output_filename: Path to save the PDF.
            date:            Target date — fixtures from this day are shown (defaults to yesterday).
            title:           Optional custom title override.

        Returns:
            FIFAWorldCupScreamsheet instance
        """
        return FIFAWorldCupScreamsheet(
            output_filename=output_filename,
            date=date,
            title=title,
        )

    @staticmethod
    def create_soccer_screamsheet(
        output_filename: str,
        team_id: Optional[int] = None,
        team_name: Optional[str] = None,
        date: Optional[datetime] = None,
        display_date: Optional[datetime] = None,
        favorite_teams: Optional[List[Any]] = None,
        favorite_players: Optional[List[Any]] = None,
        leagues: Optional[List[Any]] = None,
        standings: Optional[List[Any]] = None,
        mad_fan: bool = False,
        title: Optional[str] = None,
    ) -> SoccerScreamsheet:
        """
        Create an International Football/Soccer screamsheet.

        Args:
            output_filename: Path to save the PDF.
            team_id: Optional team ID.
            team_name: Optional team name.
            date: Target date for fixtures (defaults to yesterday).
            display_date: Date shown in subtitle header.
            favorite_teams: Priority-ordered list of (team_id, team_name) tuples or names.
            favorite_players: Optional list of favorite player names or IDs.
            leagues: Optional list of competition names or IDs to track.
            standings: Optional list of up to 2 league names or IDs for dual standings.
            mad_fan: If True, generate an enraged recap on loss. Defaults to False.
            title: Optional custom title override.

        Returns:
            SoccerScreamsheet instance
        """
        return SoccerScreamsheet(
            output_filename=output_filename,
            team_id=team_id,
            team_name=team_name,
            date=date,
            display_date=display_date,
            favorite_teams=favorite_teams,
            favorite_players=favorite_players,
            leagues=leagues,
            standings=standings,
            mad_fan=mad_fan,
            title=title,
        )

    @staticmethod
    def create_sky_tonight_screamsheet(
        output_filename: str,
        lat: float = 40.0,
        lon: float = -75.0,
        location_name: str = "My Location",
        date: Optional[datetime] = None,
        people: Optional[list] = None,
        horoscope_style: str = "kepler",
        title: Optional[str] = None,
    ) -> SkyTonightScreamsheet:
        """
        Create a Sky Tonight screamsheet.

        Generates a one-page PDF summarising the naked-eye night sky for
        the configured location: a zodiac wheel showing planet positions
        and a bulleted highlights section with an optional LLM remark.

        Args:
            output_filename: Path to save the PDF.
            lat:             Observer latitude (decimal degrees).
            lon:             Observer longitude (decimal degrees).
            location_name:   Display name for the observer location.
            date:            Target date (defaults to today).
            people:          Up to 2 PersonConfig entries for horoscope readings.
            horoscope_style: Default horoscope prompt style ("kepler" or "playbook").
            title:           Optional custom title override.

        Returns:
            SkyTonightScreamsheet instance
        """
        return SkyTonightScreamsheet(
            output_filename=output_filename,
            lat=lat,
            lon=lon,
            location_name=location_name,
            date=date,
            people=people or [],
            horoscope_style=horoscope_style,
            title=title,
        )

    @staticmethod
    def create_home_run_derby_screamsheet(
        output_filename: str,
        date: Optional[datetime] = None,
        display_date: Optional[datetime] = None,
        game_pk: Optional[int] = None,
        title: Optional[str] = None,
    ) -> HomeRunDerbyScreamsheet:
        """
        Create an MLB Home Run Derby PDF screamsheet.
        
        Args:
            output_filename: Path to save the generated PDF
            date: Target date of the event
            display_date: Date shown in the header
            game_pk: Optional explicit MLB API event ID
            title: Optional custom title override
            
        Returns:
            HomeRunDerbyScreamsheet instance
        """
        return HomeRunDerbyScreamsheet(
            output_filename=output_filename,
            date=date,
            display_date=display_date,
            game_pk=game_pk,
            title=title,
        )

    @staticmethod
    def create_briefing_screamsheet(
        output_filename: str,
        subscriber_name: str = "",
        payload: Optional[dict] = None,
        api_url: str = DEFAULT_AGENDA_ENDPOINT,
        include_weather: bool = True,
        weather_lat: float = 40.02,
        weather_lon: float = -75.34,
        weather_location_name: str = "Bryn Mawr, PA",
        upcoming_days: int = 1,
        include_xkcd: bool = True,
        date: Optional[datetime] = None,
        include_email_news: bool = True,
        gmail_label: str = "Morning Briefing",
        gmail_username: Optional[str] = None,
        gmail_app_password: Optional[str] = None,
        important_senders: Optional[List[str]] = None,
        email_provider: Optional[Any] = None,
        latest_email_per_sender: bool = True,
        unread_important_only: bool = True,
        timezone: str = "America/New_York",
        title: Optional[str] = None,
        comic: Optional[str] = None,
        assignee: Optional[str] = None,
        tasks_heading: Optional[str] = None,
    ) -> MorningBriefingScreamsheet:
        """
        Create a Morning Briefing screamsheet.

        Args:
            output_filename: Path to save the PDF.
            subscriber_name: Name of subscriber (e.g. "Peter").
            payload: Configuration payload dictionary for random-task API.
            api_url: Endpoint for random-task REST API.
            include_weather: Whether to include 5-day weather report.
            weather_lat: Latitude for weather forecast.
            weather_lon: Longitude for weather forecast.
            weather_location_name: Display name for weather location.
            upcoming_days: Number of upcoming days to show (1 = Tomorrow mode; >1 = multi-day mode).
            include_xkcd: Whether to include the daily XKCD comic.
            date: Target date (defaults to today).
            include_email_news: Whether to include summarized email news on the back page.
            gmail_label: Gmail label to check for morning news emails.
            gmail_username: Optional Gmail username override.
            gmail_app_password: Optional Gmail app password override.
            important_senders: Optional list of priority senders (addresses or domains) to scan from INBOX.
            email_provider: Optional custom email provider.
            latest_email_per_sender: Only show the latest email per sender (default True).
            unread_important_only: Only include unread (UNSEEN) priority emails (default True).
            title: Optional custom title override.

        Returns:
            MorningBriefingScreamsheet instance
        """
        return MorningBriefingScreamsheet(
            output_filename=output_filename,
            subscriber_name=subscriber_name,
            payload=payload,
            api_url=api_url,
            include_weather=include_weather,
            weather_lat=weather_lat,
            weather_lon=weather_lon,
            weather_location_name=weather_location_name,
            upcoming_days=upcoming_days,
            include_xkcd=include_xkcd,
            date=date,
            include_email_news=include_email_news,
            gmail_label=gmail_label,
            gmail_username=gmail_username,
            gmail_app_password=gmail_app_password,
            important_senders=important_senders,
            email_provider=email_provider,
            latest_email_per_sender=latest_email_per_sender,
            unread_important_only=unread_important_only,
            timezone=timezone,
            title=title,
            comic=comic,
            assignee=assignee,
            tasks_heading=tasks_heading,
        )

    @staticmethod
    def create_custom_screamsheet(
        output_filename: str,
        components: Optional[List[Any]] = None,
        screamsheet_title: str = "Screamsheet",
        subtitle: Optional[str] = None,
        date: Optional[datetime] = None,
        display_date: Optional[datetime] = None,
        title: Optional[str] = None,
    ) -> CustomScreamsheet:
        """Create a custom component-based screamsheet."""
        return CustomScreamsheet(
            output_filename=output_filename,
            components=components,
            screamsheet_title=screamsheet_title,
            subtitle=subtitle,
            date=date,
            display_date=display_date,
            title=title,
        )

    @staticmethod
    def create_weather_patterns_screamsheet(
        output_filename: str,
        weather_patterns_config: Optional[WeatherPatternsConfig] = None,
        weather_lat: Optional[float] = None,
        weather_lon: Optional[float] = None,
        weather_location_name: Optional[str] = None,
        date: Optional[datetime] = None,
        gemini_api_key: Optional[str] = None,
        grok_api_key: Optional[str] = None,
        use_cache: bool = True,
        refresh_cache: bool = False,
        title: Optional[str] = None,
    ) -> WeatherPatternsScreamsheet:
        """Create a Climate / Weather Patterns screamsheet."""
        if (
            weather_patterns_config is None
            and weather_lat is not None
            and weather_lon is not None
        ):
            from .config import WeatherLocationConfig, WeatherPatternsLocationConfig

            loc_name = weather_location_name or "My Location"
            weather_patterns_config = WeatherPatternsConfig(
                weather=WeatherLocationConfig(
                    lat=float(weather_lat),
                    lon=float(weather_lon),
                    location_name=loc_name,
                ),
                locations=[
                    WeatherPatternsLocationConfig(
                        name=loc_name,
                        lat=float(weather_lat),
                        lon=float(weather_lon),
                    )
                ],
                title=title,
            )
        return WeatherPatternsScreamsheet(
            output_filename=output_filename,
            target_date=date,
            weather_patterns_config=weather_patterns_config,
            gemini_api_key=gemini_api_key,
            grok_api_key=grok_api_key,
            use_cache=use_cache,
            refresh_cache=refresh_cache,
            title=title,
        )


