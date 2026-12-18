"""CLI entry point for syncing all sport databases and pruning caches.

Runs team and player syncs for all supported sports, purges expired LLM and Markdown
caches, and prints counts to stdout so that callers (e.g. update_db.sh) can capture
them in a log file.

Usage:
    uv run db_update
    uv run db_update --db /path/to/custom.db

Exit codes:
    0 — all syncs completed with non-zero row counts
    1 — any sync raised an exception or returned zero rows
"""

import argparse
import inspect
import sys
from pathlib import Path

from ._nhl_db_shared import get_db_path
from .llm_cache_db import purge_expired_cache
from .news_history_db import purge_old_news_history
from .nhl_teams_sync import full_sync_canonical_teams, full_sync_teams
from .nhl_players_sync import full_sync as full_sync_players
from .mlb_teams_sync import full_sync as mlb_full_sync
from .nba_teams_sync import full_sync as nba_full_sync
from .nfl_teams_sync import full_sync as nfl_full_sync
from .soccer_db import sync_soccer_leagues_from_api, sync_soccer_teams_from_api
from .team_lookup_db import seed_aliases
from .weather_patterns_db import purge_expired_weather_raw_cache, sync_weather_patterns_db
from ..base.markdown_output import purge_expired_markdown


def _run(label: str, fn, db: Path, allow_zero: bool = False) -> bool:
    """Run one sync function, print its count, return False on failure."""
    try:
        sig = inspect.signature(fn)
        count = fn(db) if len(sig.parameters) > 0 else fn()
        print(f"{label}:{count}")
        if count == 0 and not allow_zero:
            print(f"WARNING: zero rows for {label} — possible network failure.", file=sys.stderr)
            return False
        return True
    except Exception as exc:
        print(f"ERROR: {label} failed: {exc}", file=sys.stderr)
        return False


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync all sport teams and NHL players into the local database."
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=None,
        help="Path to the SQLite database file (default: platform default)",
    )
    args = parser.parse_args()

    db = args.db or get_db_path()
    print(f"Using DB: {db}")

    try:
        from dotenv import load_dotenv
        env_path = Path.home() / ".config" / "screamsheet" / ".env"
        if env_path.is_file():
            load_dotenv(dotenv_path=env_path)
    except Exception:
        pass

    ok = True
    ok &= _run("team_aliases_seeded",          lambda p: seed_aliases(None, p), db)
    ok &= _run("soccer_catalog_synced",        sync_soccer_leagues_from_api, db)
    ok &= _run("soccer_teams_synced",          sync_soccer_teams_from_api,   db)
    ok &= _run("llm_cache_purged",             purge_expired_cache,       db, allow_zero=True)
    ok &= _run("news_history_purged",          purge_old_news_history,    db, allow_zero=True)
    ok &= _run("weather_raw_cache_purged",     purge_expired_weather_raw_cache, db, allow_zero=True)
    ok &= _run("markdown_cache_purged",        lambda: purge_expired_markdown(), db, allow_zero=True)
    ok &= _run("nhl_teams_legacy_upserted",    full_sync_teams,           db)
    ok &= _run("nhl_teams_upserted",           full_sync_canonical_teams, db)
    ok &= _run("mlb_teams_upserted",           mlb_full_sync,             db)
    ok &= _run("nba_teams_upserted",           nba_full_sync,             db)
    ok &= _run("nfl_teams_upserted",           nfl_full_sync,             db)
    ok &= _run("nhl_players_upserted",         full_sync_players,         db)
    ok &= _run("weather_patterns_synced",      sync_weather_patterns_db,  db, allow_zero=True)

    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
