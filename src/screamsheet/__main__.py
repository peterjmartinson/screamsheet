"""
Main entry point for the screamsheet system.

Usage:
    uv run screamsheet                         # run all (yesterday's games)
    uv run screamsheet --single                # pick one interactively
    uv run screamsheet --date 20260503         # treat May 3 as today (fetches May 2 games)
    uv run screamsheet --single --date 20260503
"""
import argparse
import logging
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path
from .config import load_config
from .factory import ScreamsheetFactory
from .order import (
    FrenchMLBNewsOrderOptions,
    MLBNewsOrderOptions,
    MLBOrderOptions,
    MLBTradeRumorsOrderOptions,
    NBAOrderOptions,
    NHLOrderOptions,
    NHLNewsOrderOptions,
    OutputOrderOptions,
    PersonOptions,
    PresidentialOrderOptions,
    ScreamsheetOrder,
    SkyOrderOptions,
    TeamEntry,
    WeatherLocationOptions,
    WorldCupOrderOptions,
)
from .runner import run_order
from .sports import MLBScreamsheet, NHLScreamsheet, NFLScreamsheet, NBAScreamsheet, FIFAWorldCupScreamsheet, MLBAllStarScreamsheet, HomeRunDerbyScreamsheet
from .news import MLBTradeRumorsScreamsheet, MLBNewsScreamsheet, NHLNewsScreamsheet, FrenchMLBNewsScreamsheet
from .political import PresidentialScreamsheet
from .sky.sky_tonight import SkyTonightScreamsheet
from .weather_patterns import WeatherPatternsScreamsheet

__all__ = [
    'ScreamsheetFactory',
    'MLBScreamsheet',
    'MLBAllStarScreamsheet',
    'NHLScreamsheet',
    'NFLScreamsheet',
    'NBAScreamsheet',
    'MLBTradeRumorsScreamsheet',
    'MLBNewsScreamsheet',
    'NHLNewsScreamsheet',
    'FrenchMLBNewsScreamsheet',
    'PresidentialScreamsheet',
    'SkyTonightScreamsheet',
    'HomeRunDerbyScreamsheet',
    'WeatherPatternsScreamsheet',
]




def _copy_to_output_dir(pdf_path: str, output_dir: str) -> None:
    """Copy a generated PDF into the configured output directory."""
    if not output_dir:
        return

    source = Path(pdf_path)
    if not source.exists():
        logging.getLogger(__name__).warning("Generated PDF not found for copy: %s", pdf_path)
        return

    destination_dir = Path(output_dir)
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / source.name
    if source.resolve() == destination.resolve():
        return

    shutil.copy2(source, destination)


def _build_sheets(today_str: str) -> tuple[list, str]:
    """Return the ordered list of (label, callable) pairs for every active screamsheet."""
    today = datetime.strptime(today_str, "%Y%m%d")
    game_date = today - timedelta(days=1)

    cfg = load_config()
    mlb_teams = [(t.id, t.name) for t in cfg.mlb.favorite_teams]
    nhl_teams = [(t.id, t.name) for t in cfg.nhl.favorite_teams]
    nba_teams = [(t.id, t.name) for t in cfg.nba.favorite_teams]
    nfl_teams = [(t.id, t.name) for t in cfg.nfl.favorite_teams]
    nhl_news_names = cfg.nhl.news_names
    mlb_news_names = cfg.mlb.news_names
    french_mlb_news_names = cfg.french_mlb.news_names

    output_dir = cfg.output.directory

    return [
        (
            "MLB  — " + (cfg.mlb.favorite_teams[0].name if cfg.mlb.favorite_teams else ""),
            lambda: ScreamsheetFactory.create_mlb_screamsheet(
                output_filename=f'Files/MLB_scores_{today_str}.pdf',
                favorite_teams=mlb_teams,
                date=game_date,
                display_date=today,
                mad_fan=cfg.mlb.mad_fan,
            ),
        ),
        (
            "MLB All-Star Game",
            lambda: ScreamsheetFactory.create_mlb_allstar_screamsheet(
                output_filename=f'Files/MLB_AllStar_{today_str}.pdf',
                date=game_date,
                display_date=today,
            ),
        ),
        (
            "MLB Trade Rumors",
            lambda: ScreamsheetFactory.create_mlb_trade_rumors_screamsheet(
                output_filename=f'Files/MLB_news_trade_rumors_{today_str}.pdf',
                favorite_teams=mlb_news_names,
                max_articles=4,
                include_weather=True,
                weather_lat=cfg.weather.mlb_news.lat,
                weather_lon=cfg.weather.mlb_news.lon,
                weather_location_name=cfg.weather.mlb_news.location_name,
                date=today,
                sources=cfg.news.mlb_trade_rumors.sources or None,
            ),
        ),
        (
            "MLB News",
            lambda: ScreamsheetFactory.create_mlb_news_screamsheet(
                output_filename=f'Files/MLB_news_{today_str}.pdf',
                favorite_teams=mlb_news_names,
                include_weather=True,
                weather_lat=cfg.weather.mlb_news.lat,
                weather_lon=cfg.weather.mlb_news.lon,
                weather_location_name=cfg.weather.mlb_news.location_name,
                date=today,
                sources=cfg.news.mlb_news.sources or None,
            ),
        ),
        (
            "MLB News (Français)",
            lambda: ScreamsheetFactory.create_french_mlb_news_screamsheet(
                output_filename=f'Files/french_mlb_news_{today_str}.pdf',
                favorite_teams=french_mlb_news_names,
                date=today,
            ),
        ),
        (
            "NHL  — " + (cfg.nhl.favorite_teams[0].name if cfg.nhl.favorite_teams else ""),
            lambda: ScreamsheetFactory.create_nhl_screamsheet(
                output_filename=f'Files/NHL_scores_{today_str}.pdf',
                favorite_teams=nhl_teams,
                date=game_date,
                display_date=today,
                mad_fan=cfg.nhl.mad_fan,
            ),
        ),
        (
            "NHL News",
            lambda: ScreamsheetFactory.create_nhl_news_screamsheet(
                output_filename=f'Files/NHL_NEWS_{today_str}.pdf',
                favorite_teams=nhl_news_names,
                include_weather=True,
                weather_lat=cfg.weather.nhl_news.lat,
                weather_lon=cfg.weather.nhl_news.lon,
                weather_location_name=cfg.weather.nhl_news.location_name,
                date=today,
                sources=cfg.news.nhl_news.sources or None,
            ),
        ),
        (
            "NBA  — " + (cfg.nba.favorite_teams[0].name if cfg.nba.favorite_teams else ""),
            lambda: ScreamsheetFactory.create_nba_screamsheet(
                output_filename=f'Files/NBA_scores_{today_str}.pdf',
                favorite_teams=nba_teams,
                date=game_date,
                display_date=today,
                mad_fan=cfg.nba.mad_fan,
            ),
        ),
        (
            "NFL  — " + (cfg.nfl.favorite_teams[0].name if cfg.nfl.favorite_teams else ""),
            lambda: ScreamsheetFactory.create_nfl_screamsheet(
                output_filename=f'Files/NFL_scores_{today_str}.pdf',
                favorite_teams=nfl_teams,
                date=game_date,
                display_date=today,
                mad_fan=cfg.nfl.mad_fan,
            ),
        ),
        (
            "Presidential",
            lambda: ScreamsheetFactory.create_presidential_screamsheet(
                output_filename=f'Files/Presidential_news_{today_str}.pdf',
                max_articles=4,
                weather_lat=cfg.weather.presidential.lat,
                weather_lon=cfg.weather.presidential.lon,
                weather_location_name=cfg.weather.presidential.location_name,
                date=today,
                sources=cfg.news.presidential.sources or None,
            ),
        ),
        (
            "Sky Tonight — " + cfg.sky.location_name,
            lambda: ScreamsheetFactory.create_sky_tonight_screamsheet(
                output_filename=f'Files/Sky_tonight_{today_str}.pdf',
                lat=cfg.sky.lat,
                lon=cfg.sky.lon,
                location_name=cfg.sky.location_name,
                date=today,
                people=cfg.sky.people,
                horoscope_style=cfg.sky.horoscope_style,
            ),
        ),
        (
            "FIFA World Cup 2026",
            lambda: ScreamsheetFactory.create_worldcup_screamsheet(
                output_filename=f'Files/WORLD_CUP_{today_str}.pdf',
                date=game_date,
            ),
        ),
        (
            "International Soccer",
            lambda: ScreamsheetFactory.create_soccer_screamsheet(
                output_filename=f'Files/SOCCER_scores_{today_str}.pdf',
                date=game_date,
                display_date=today,
            ),
        ),
        (
            "Morning Briefing",
            lambda: ScreamsheetFactory.create_briefing_screamsheet(
                output_filename=f'Files/BRIEFING_{today_str}.pdf',
                subscriber_name=cfg.briefing.subscriber_name,
                payload=cfg.briefing.payload,
                api_url=cfg.briefing.api_url,
                weather_lat=cfg.briefing.weather.lat,
                weather_lon=cfg.briefing.weather.lon,
                weather_location_name=cfg.briefing.weather.location_name,
                upcoming_days=cfg.briefing.upcoming_days,
                include_email_news=cfg.briefing.include_email_news,
                gmail_label=cfg.briefing.gmail_label,
                important_senders=cfg.briefing.important_senders,
                latest_email_per_sender=cfg.briefing.latest_email_per_sender,
                unread_important_only=cfg.briefing.unread_important_only,
                timezone=cfg.briefing.timezone,
                date=today,
            ),
        ),
        (
            "MLB Home Run Derby",
            lambda: ScreamsheetFactory.create_home_run_derby_screamsheet(
                output_filename=f'Files/Home_Run_Derby_{today_str}.pdf',
                date=today,
            ),
        ),
        (
            "Weather Patterns",
            lambda: ScreamsheetFactory.create_weather_patterns_screamsheet(
                output_filename=f'Files/WEATHER_PATTERNS_{today_str}.pdf',
                weather_patterns_config=cfg.weather_patterns,
                date=today,
            ),
        ),
    ], output_dir


def _run_sheet(
    label: str,
    factory_fn,
    output_dir: str,
    subscriber_id: str | None = None,
    today: datetime | None = None,
) -> None:
    from .news.novelty import NoUnseenNewsError, subscriber_news_session

    _log = logging.getLogger(__name__)
    sheet_slug = label.lower().split("—")[0].strip().replace(" ", "_")
    try:
        with subscriber_news_session(
            subscriber_id=subscriber_id,
            sheet_type=sheet_slug,
            reference_date=today,
        ):
            sheet = factory_fn()
            pdf_path = sheet.generate()
    except NoUnseenNewsError as exc:
        _log.info("Skipped %s: %s", label, exc)
        return

    _log.info("Generated: %s", pdf_path)
    if output_dir:
        dest = str(Path(output_dir) / Path(pdf_path).name)
        _copy_to_output_dir(pdf_path, output_dir)
        _log.info("Copied to: %s", dest)


def _build_order_from_config(today: datetime) -> ScreamsheetOrder:
    """Translate the on-disk config.yaml into a ScreamsheetOrder.

    Batch sheets (in run order):
      1. MLB scores
      2. MLB news
      3. French MLB news
      4. NHL news
      5. Presidential news
      6. Sky Tonight
    """
    cfg = load_config()
    weather_mlb = WeatherLocationOptions(
        lat=cfg.weather.mlb_news.lat,
        lon=cfg.weather.mlb_news.lon,
        location_name=cfg.weather.mlb_news.location_name,
    )
    weather_nhl = WeatherLocationOptions(
        lat=cfg.weather.nhl_news.lat,
        lon=cfg.weather.nhl_news.lon,
        location_name=cfg.weather.nhl_news.location_name,
    )
    weather_presidential = WeatherLocationOptions(
        lat=cfg.weather.presidential.lat,
        lon=cfg.weather.presidential.lon,
        location_name=cfg.weather.presidential.location_name,
    )
    return ScreamsheetOrder(
        output=OutputOrderOptions(directory=cfg.output.directory),
        mlb=MLBOrderOptions(
            favorite_teams=[TeamEntry(id=t.id, name=t.name) for t in cfg.mlb.favorite_teams],
            news_names=cfg.mlb.news_names,
            mad_fan=cfg.mlb.mad_fan,
        ),
        mlb_news=MLBNewsOrderOptions(
            news_names=cfg.mlb.news_names,
            weather=weather_mlb,
            sources=cfg.news.mlb_news.sources or None,
        ),
        french_mlb_news=FrenchMLBNewsOrderOptions(
            news_names=cfg.french_mlb.news_names,
        ),
        nhl_news=NHLNewsOrderOptions(
            news_names=cfg.nhl.news_names,
            weather=weather_nhl,
            sources=cfg.news.nhl_news.sources or None,
        ),
        nba=NBAOrderOptions(
            favorite_teams=[TeamEntry(id=t.id, name=t.name) for t in cfg.nba.favorite_teams],
            mad_fan=cfg.nba.mad_fan,
        ),
        presidential=PresidentialOrderOptions(
            weather=weather_presidential,
            sources=cfg.news.presidential.sources or None,
        ),
        sky=SkyOrderOptions(
            lat=cfg.sky.lat,
            lon=cfg.sky.lon,
            location_name=cfg.sky.location_name,
            people=[
                PersonOptions(
                    name=p.name,
                    birth_date=p.birth_date,
                    birth_time=p.birth_time,
                    birth_location=p.birth_location,
                    sun_sign=p.sun_sign,
                    moon_sign=p.moon_sign,
                    ascendant=p.ascendant,
                    lat=p.lat,
                    lon=p.lon,
                    horoscope_style=p.horoscope_style,
                    extra_instructions=p.extra_instructions,
                )
                for p in cfg.sky.people
            ],
            horoscope_style=cfg.sky.horoscope_style,
        ),
    )


def _pick_and_run(
    sheets: list,
    output_dir: str,
    subscriber_id: str | None = None,
    today: datetime | None = None,
) -> None:
    """Present an interactive menu, prompt for a selection, and run that one sheet."""
    print("\nAvailable screamsheets:")
    for i, (label, _) in enumerate(sheets, start=1):
        print(f"  {i}. {label}")
    print()

    while True:
        raw = input(f"Select a screamsheet [1-{len(sheets)}]: ").strip()
        if raw.isdigit() and 1 <= int(raw) <= len(sheets):
            choice = int(raw) - 1
            break
        print(f"  Please enter a number between 1 and {len(sheets)}.")

    label, factory_fn = sheets[choice]
    print()
    _run_sheet(label, factory_fn, output_dir, subscriber_id=subscriber_id, today=today)


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(name)-40s  %(levelname)-8s  %(message)s",
        datefmt="%H:%M:%S",
    )
    parser = argparse.ArgumentParser(
        prog="python -m screamsheet",
        description="Generate screamsheet PDFs.",
    )
    parser.add_argument(
        "--single",
        nargs="?",
        const=True,
        default=False,
        help="Interactively select or specify a single screamsheet (e.g. --single mlb-allstar).",
    )
    parser.add_argument(
        "--output-dir",
        metavar="PATH",
        help=(
            "Copy generated PDFs to this directory after generation. "
            "Overrides output.directory from config.yaml."
        ),
    )
    parser.add_argument(
        "--date",
        metavar="YYYYMMDD",
        help=(
            "Treat this date as 'today' (game data fetched for the day before). "
            "Example: --date 20260503 fetches games from May 2 and stamps files with 20260503."
        ),
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        default=False,
        help="Bypass LLM response caching (always generate fresh summaries).",
    )
    parser.add_argument(
        "--refresh-cache",
        action="store_true",
        default=False,
        help="Re-generate LLM summaries and overwrite the cache in SQLite.",
    )
    parser.add_argument(
        "--subscriber",
        metavar="ID",
        default=None,
        help="Optional subscriber ID for seen-news deduplication and history logging.",
    )
    args = parser.parse_args()

    from .llm.config import DEFAULT_LLM_CONFIG
    if args.no_cache:
        DEFAULT_LLM_CONFIG.use_cache = False
    if args.refresh_cache:
        DEFAULT_LLM_CONFIG.refresh_cache = True

    if args.date:
        try:
            today_str = datetime.strptime(args.date, "%Y%m%d").strftime("%Y%m%d")
        except ValueError:
            parser.error(f"--date must be in YYYYMMDD format, got: {args.date}")
    else:
        today_str = datetime.now().strftime("%Y%m%d")

    today = datetime.strptime(today_str, "%Y%m%d")

    # Apply database path from config before any DB access.
    # os.environ.setdefault leaves an already-exported SCREAMSHEET_DB untouched.
    import os
    try:
        _db_cfg = load_config()
        if _db_cfg.database.path:
            os.environ.setdefault("SCREAMSHEET_DB", _db_cfg.database.path)
    except FileNotFoundError:
        pass  # config.yaml missing — env var / platform default will be used

    try:
        if args.single:
            sheets, output_dir = _build_sheets(today_str)
            if args.output_dir:
                output_dir = args.output_dir
            if isinstance(args.single, str):
                query = args.single.lower().replace("-", "_").replace(" ", "_")
                chosen = None
                for label, factory_fn in sheets:
                    label_norm = label.lower().replace("-", "_").replace(" ", "_")
                    if query in label_norm or (query == "mlb_allstar" and "all_star" in label_norm):
                        chosen = (label, factory_fn)
                        break
                if chosen:
                    print(f"\nRunning selected screamsheet: {chosen[0]}\n")
                    _run_sheet(
                        chosen[0],
                        chosen[1],
                        output_dir,
                        subscriber_id=args.subscriber,
                        today=today,
                    )
                else:
                    print(f"\nNo screamsheet matched '{args.single}'. Opening interactive selection...")
                    _pick_and_run(
                        sheets,
                        output_dir,
                        subscriber_id=args.subscriber,
                        today=today,
                    )
            else:
                _pick_and_run(
                    sheets,
                    output_dir,
                    subscriber_id=args.subscriber,
                    today=today,
                )
        else:
            order = _build_order_from_config(today)
            if args.output_dir:
                order.output = OutputOrderOptions(directory=args.output_dir)
            run_order(
                order,
                today=today,
                subscriber_name=args.subscriber or "",
                subscriber_id=args.subscriber,
            )
    except FileNotFoundError as err:
        logging.getLogger(__name__).info("config.yaml not found: %s", err)
        print(f"[info] config.yaml not found ({err}). Exiting gracefully.")
        sys.exit(0)


if __name__ == "__main__":
    main()
