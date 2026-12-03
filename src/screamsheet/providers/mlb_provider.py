"""MLB data provider for fetching MLB game data."""
import logging
import re
import requests
import pandas as pd
from datetime import datetime, timedelta
from typing import Any, Optional, List, Dict, Tuple
from zoneinfo import ZoneInfo

from ..base import SportsDataProvider

logger = logging.getLogger(__name__)


POSTSEASON_GAME_TYPES = {"F", "D", "L", "W", "C", "P"}


def _extract_mlb_series_status(
    game: Dict[str, Any], away_abbrev: str, home_abbrev: str
) -> Optional[Dict[str, Any]]:
    """Extract series status dict for an MLB postseason game."""
    raw_series = game.get("seriesStatus")
    away_team_data = game.get("teams", {}).get("away", {})
    home_team_data = game.get("teams", {}).get("home", {})

    away_rec = away_team_data.get("leagueRecord", {})
    home_rec = home_team_data.get("leagueRecord", {})

    away_wins = away_rec.get("wins")
    home_wins = home_rec.get("wins")

    if away_wins is None or home_wins is None:
        if raw_series:
            wins = raw_series.get("wins", 0)
            losses = raw_series.get("losses", 0)
            if raw_series.get("isTied"):
                away_wins = wins
                home_wins = wins
            else:
                winning_id = raw_series.get("winningTeam", {}).get("id")
                away_id = away_team_data.get("team", {}).get("id")
                if winning_id is not None and winning_id == away_id:
                    away_wins = wins
                    home_wins = losses
                else:
                    home_wins = wins
                    away_wins = losses
        else:
            return None

    games_in_series = (
        game.get("gamesInSeries")
        or (raw_series.get("totalGames") if raw_series else None)
        or 7
    )
    needed_to_win = (int(games_in_series) // 2) + 1

    return {
        "top_seed_abbrev": away_abbrev,
        "top_seed_wins": int(away_wins or 0),
        "bottom_seed_abbrev": home_abbrev,
        "bottom_seed_wins": int(home_wins or 0),
        "needed_to_win": needed_to_win,
    }


class MLBDataProvider(SportsDataProvider):
    """
    Data provider for MLB using the MLB Stats API.
    
    Provides access to:
    - Game scores
    - League standings
    - Box scores
    - Game summaries (via LLM)
    """
    
    def __init__(self, **config):
        super().__init__(**config)
        self.base_url = "https://statsapi.mlb.com"
    
    def get_game_scores(self, date: datetime) -> list:
        """
        Get MLB game scores for a specific date.
        
        Args:
            date: The date to fetch scores for
            
        Returns:
            List of game score dictionaries
        """
        game_date = date.strftime("%Y-%m-%d")
        
        url = (
            f"{self.base_url}/api/v1/schedule"
            f"?sportId=1"
            f"&startDate={game_date}"
            f"&endDate={game_date}"
            f"&hydrate=team,seriesStatus"
        )
        
        response = requests.get(url)
        response.raise_for_status()
        data = response.json()
        
        games = []
        for date_data in data.get("dates", []):
            for game in date_data.get("games", []):
                away_data = game.get("teams", {}).get("away", {})
                home_data = game.get("teams", {}).get("home", {})
                away_team = away_data.get("team", {})
                home_team = home_data.get("team", {})

                game_type = game.get("gameType", "R")
                is_playoff = game_type in POSTSEASON_GAME_TYPES

                away_name = away_team.get("name", "")
                home_name = home_team.get("name", "")
                away_abbrev = away_team.get("abbreviation") or (away_name[:3].upper() if away_name else "")
                home_abbrev = home_team.get("abbreviation") or (home_name[:3].upper() if home_name else "")

                # In playoffs, use shortName if available to fit table width
                if is_playoff:
                    away_display = away_team.get("shortName") or away_name
                    home_display = home_team.get("shortName") or home_name
                else:
                    away_display = away_name
                    home_display = home_name

                away_score = away_data.get("score")
                home_score = home_data.get("score")

                series_status: Optional[Dict[str, Any]] = None
                if is_playoff:
                    series_status = _extract_mlb_series_status(game, away_abbrev, home_abbrev)

                game_info = {
                    "gameDate": game.get("gameDate"),
                    "away_team": away_display,
                    "home_team": home_display,
                    "away_abbrev": away_abbrev,
                    "home_abbrev": home_abbrev,
                    "away_score": away_score,
                    "home_score": home_score,
                    "status": game.get("status", {}).get("detailedState", ""),
                    "game_type": game_type,
                    "series_status": series_status,
                }
                games.append(game_info)
        return games

    def get_day_schedule(self, date: Optional[datetime] = None) -> List[Dict[str, Any]]:
        """Get MLB games and TV broadcast info scheduled for a calendar date (ET)."""
        et_tz = ZoneInfo("America/New_York")
        dt = date or datetime.now(et_tz)
        target_date_et = dt.date() if isinstance(dt, datetime) else dt
        date_str = target_date_et.strftime("%Y-%m-%d")

        url = (
            f"{self.base_url}/api/v1/schedule"
            f"?sportId=1"
            f"&date={date_str}"
            f"&hydrate=broadcasts,team"
        )
        try:
            response = requests.get(url, timeout=10)
            response.raise_for_status()
            data = response.json()
        except requests.exceptions.RequestException as e:
            logger.warning("Error fetching MLB day schedule for %s: %s", date_str, e)
            return []

        def _clean_network(name: str) -> str:
            cleaned = re.sub(r"\s+Presented by\s+.*$", "", str(name), flags=re.IGNORECASE).strip()
            return cleaned or str(name).strip()

        def _append_unique(lst: List[str], item: str) -> None:
            if item and item not in lst:
                lst.append(item)

        games: List[Dict[str, Any]] = []
        for date_data in data.get("dates", []):
            for game in date_data.get("games", []):
                status_obj = game.get("status", {})
                detailed_state = str(status_obj.get("detailedState", ""))
                if detailed_state in ("Postponed", "Cancelled", "Canceled"):
                    continue

                away_team_obj = game.get("teams", {}).get("away", {}).get("team", {})
                home_team_obj = game.get("teams", {}).get("home", {}).get("team", {})
                away_team_name = str(away_team_obj.get("name", "Away Team"))
                home_team_name = str(home_team_obj.get("name", "Home Team"))
                away_team_id = away_team_obj.get("id")
                home_team_id = home_team_obj.get("id")

                raw_game_date = str(game.get("gameDate", ""))
                time_et = ""
                game_date_et = target_date_et
                sort_ts = ""
                if status_obj.get("startTimeTBD"):
                    time_et = "TBD"
                    sort_ts = "9999-99-99"
                elif raw_game_date:
                    try:
                        parsed_dt = datetime.fromisoformat(raw_game_date.replace("Z", "+00:00"))
                        dt_et = parsed_dt.astimezone(et_tz)
                        time_et = dt_et.strftime("%-I:%M%p").lower() + " ET"
                        game_date_et = dt_et.date()
                        sort_ts = dt_et.isoformat()
                    except Exception:
                        time_et = ""

                tv_entries = [
                    b for b in game.get("broadcasts", [])
                    if isinstance(b, dict) and str(b.get("type", "")).upper() == "TV"
                ]
                en_tv = [
                    b for b in tv_entries
                    if (not b.get("language")) or str(b.get("language", "")).lower().startswith("en")
                ]
                selected_tv = en_tv if en_tv else tv_entries

                national_broadcasts: List[str] = []
                local_home: List[str] = []
                local_away: List[str] = []
                out_of_market: List[str] = []

                for b in selected_tv:
                    raw_name = str(b.get("name") or b.get("callSign") or "").strip()
                    if not raw_name:
                        continue
                    net_name = _clean_network(raw_name)
                    if "out-of-market" in net_name.lower():
                        _append_unique(out_of_market, net_name)
                        continue
                    if b.get("isNational"):
                        _append_unique(national_broadcasts, net_name)
                    else:
                        side = str(b.get("homeAway", "")).lower()
                        if side == "home":
                            _append_unique(local_home, net_name)
                        elif side == "away":
                            _append_unique(local_away, net_name)
                        else:
                            _append_unique(local_home, net_name)

                broadcast_names: List[str] = []
                for n in national_broadcasts + local_home + local_away:
                    _append_unique(broadcast_names, n)
                if not broadcast_names:
                    for n in out_of_market:
                        _append_unique(broadcast_names, n)

                broadcast_str = ", ".join(broadcast_names)
                if time_et and broadcast_str:
                    schedule_line = f"{away_team_name} @ {home_team_name}: {time_et} ({broadcast_str})"
                elif time_et:
                    schedule_line = f"{away_team_name} @ {home_team_name}: {time_et}"
                else:
                    schedule_line = f"{away_team_name} @ {home_team_name}"

                games.append({
                    "game_id": str(game.get("gamePk", "")),
                    "game_date": raw_game_date,
                    "game_date_et": game_date_et,
                    "time_et": time_et,
                    "away_team": away_team_name,
                    "home_team": home_team_name,
                    "away_team_id": int(away_team_id) if away_team_id is not None else None,
                    "home_team_id": int(home_team_id) if home_team_id is not None else None,
                    "broadcasts": broadcast_names,
                    "broadcast": broadcast_str,
                    "national_broadcasts": national_broadcasts,
                    "local_broadcasts": {"home": local_home, "away": local_away},
                    "is_national": bool(national_broadcasts),
                    "schedule_line": schedule_line,
                    "_sort_ts": sort_ts,
                })

        games.sort(key=lambda g: (g.get("_sort_ts", ""), g.get("away_team", ""), g.get("home_team", "")))
        for g in games:
            g.pop("_sort_ts", None)
        return games
    
    def get_standings(self, season: int = None) -> pd.DataFrame:
        """
        Get current MLB league standings.

        Args:
            season: The season year (defaults to current year). During spring
                    training the API returns all teams with 0-0 records, which
                    is the correct thing to display.

        Returns:
            DataFrame with standings data
        """
        if season is None:
            season = datetime.now().year

        url = f"{self.base_url}/api/v1/standings?season={season}&leagueId=103,104"
        response = requests.get(url)
        response.raise_for_status()
        data = response.json()
        
        team_list = []
        for record in data.get("records", []):
            division = self._get_division(record)
            for team in record.get("teamRecords", []):
                team_obj = {
                    "division": division,
                    "team": team.get("team", {}).get("name"),
                    "wins": team["leagueRecord"].get("wins"),
                    "losses": team["leagueRecord"].get("losses"),
                    "ties": team["leagueRecord"].get("ties"),
                    "pct": team["leagueRecord"].get("pct"),
                    "divisionRank": team.get("divisionRank")
                }
                team_list.append(team_obj)
        
        if not team_list:
            print(f"Warning: No MLB standings data found for season {season}")
            return pd.DataFrame()
        
        standings = pd.DataFrame(team_list)
        
        # Check if required columns exist before sorting
        if 'division' in standings.columns and 'divisionRank' in standings.columns:
            return standings.sort_values(
                by=['division', 'divisionRank'],
                ascending=[True, True]
            )
        else:
            print(f"Warning: MLB standings missing expected columns. Available: {standings.columns.tolist()}")
            return standings
    
    def _get_division(self, record: Dict) -> str:
        """Get division name from a standings record."""
        try:
            url = self.base_url + record.get("division", {}).get("link", "")
            if not url or url == self.base_url:
                return "Unknown Division"
            response = requests.get(url)
            response.raise_for_status()
            data = response.json()
            return data.get("divisions", [{}])[0].get("name", "Unknown Division")
        except Exception as e:
            print(f"Warning: Error getting division name: {e}")
            return "Unknown Division"
    
    def _get_game_pk(self, team_id: int, date: datetime) -> Optional[int]:
        """Return the gamePk for a completed game on date, or None."""
        game_date = date.strftime("%Y-%m-%d")
        schedule_url = f"{self.base_url}/api/v1/schedule"
        params = {'sportId': 1, 'teamId': team_id, 'date': game_date}
        schedule_response = requests.get(schedule_url, params=params)
        schedule_response.raise_for_status()
        schedule_data = schedule_response.json()

        if 'dates' in schedule_data and schedule_data['dates']:
            for game in schedule_data['dates'][0]['games']:
                status = game.get('status', {})
                if status.get('abstractGameCode') == 'F' or 'Final' in status.get('detailedState', ''):
                    if (game['teams']['away']['team']['id'] == team_id or
                            game['teams']['home']['team']['id'] == team_id):
                        return game['gamePk']
        return None

    def _get_game_pk_by_type(self, game_type: str, date: datetime) -> Optional[int]:
        """Return the gamePk for a completed game of a specific gameType on date, or None."""
        game_date = date.strftime("%Y-%m-%d")
        schedule_url = f"{self.base_url}/api/v1/schedule"
        params = {'sportId': 1, 'gameType': game_type, 'date': game_date}
        try:
            schedule_response = requests.get(schedule_url, params=params)
            schedule_response.raise_for_status()
            schedule_data = schedule_response.json()
            if 'dates' in schedule_data and schedule_data['dates']:
                for game in schedule_data['dates'][0]['games']:
                    status = game.get('status', {})
                    if status.get('abstractGameCode') == 'F' or 'Final' in status.get('detailedState', ''):
                        return game['gamePk']
        except Exception as e:
            print(f"Error getting gamePk for type {game_type}: {e}")
        return None

    def has_game(self, team_id: int, date: datetime) -> bool:
        """Return True if the team played a completed game on the given date."""
        try:
            return self._get_game_pk(team_id, date) is not None
        except Exception:
            return False

    def get_all_teams_for_date(self, date: datetime) -> List[Tuple[int, str]]:
        """Return (team_id, team_name) for all completed games on date."""
        game_date = date.strftime("%Y-%m-%d")
        url = (
            f"{self.base_url}/api/v1/schedule"
            f"?sportId=1"
            f"&startDate={game_date}"
            f"&endDate={game_date}"
        )
        try:
            response = requests.get(url)
            response.raise_for_status()
            data = response.json()
        except requests.exceptions.RequestException as e:
            print(f"Error fetching MLB schedule for fallback: {e}")
            return []

        teams: List[Tuple[int, str]] = []
        for date_data in data.get("dates", []):
            for game in date_data.get("games", []):
                if "Final" not in game["status"]["detailedState"]:
                    continue
                away = game["teams"]["away"]["team"]
                home = game["teams"]["home"]["team"]
                teams.append((int(away["id"]), str(away["name"])))
                teams.append((int(home["id"]), str(home["name"])))
        return teams

    def get_box_score(self, team_id: int, date: datetime) -> Optional[Any]:
        """
        Get box score for a specific team and date.
        
        Args:
            team_id: The MLB team ID
            date: The date to fetch box score for
            
        Returns:
            Box score data or None if not available
        """
        try:
            game_date = date.strftime("%Y-%m-%d")

            game_pk = self._get_game_pk(team_id, date)

            if not game_pk:
                print(f"No completed game found for team ID {team_id} on {game_date}.")
                return None

            # Fetch the detailed box score
            boxscore_url = f"{self.base_url}/api/v1/game/{game_pk}/boxscore"
            boxscore_response = requests.get(boxscore_url)
            boxscore_response.raise_for_status()
            boxscore_data = boxscore_response.json()

            if not boxscore_data:
                return {'batting_stats': [], 'pitching_stats': []}

            # Parse batting and pitching stats for the target team
            home_team_id = boxscore_data['teams']['home']['team']['id']
            target_team = 'home' if home_team_id == team_id else 'away'
            players = boxscore_data['teams'][target_team]['players']

            batting_stats = []
            pitching_stats = []

            for player_data in players.values():
                if player_data['stats'].get('batting'):
                    stats = player_data['stats']['batting']
                    batting_stats.append({
                        'name': player_data['person']['fullName'],
                        'AB': stats.get('atBats', 0),
                        'R': stats.get('runs', 0),
                        'H': stats.get('hits', 0),
                        'HR': stats.get('homeRuns', 0),
                        'RBI': stats.get('rbi', 0),
                        'BB': stats.get('baseOnBalls', 0),
                        'SO': stats.get('strikeOuts', 0),
                    })
                if player_data['stats'].get('pitching'):
                    stats = player_data['stats']['pitching']
                    pitching_stats.append({
                        'name': player_data['person']['fullName'],
                        'IP': stats.get('inningsPitched', '0.0'),
                        'H': stats.get('hits', 0),
                        'R': stats.get('runs', 0),
                        'ER': stats.get('earnedRuns', 0),
                        'BB': stats.get('baseOnBalls', 0),
                        'SO': stats.get('strikeOuts', 0),
                    })

            return {'batting_stats': batting_stats, 'pitching_stats': pitching_stats}
        except Exception as e:
            print(f"Error getting MLB box score: {e}")
            return None
    
    def get_game_summary(self, team_id: int, date: datetime, is_primary_favorite: bool = False, mad_fan: bool = False) -> Optional[str]:
        """
        Get game summary for a specific team and date.

        When ``mad_fan`` is True, ``is_primary_favorite`` is True, and the
        featured team lost, the summary uses the angry-fan rant persona instead
        of the neutral recap.

        Args:
            team_id: The MLB team ID
            date: The date to fetch summary for
            is_primary_favorite: True when this is the #1 priority team
            mad_fan: True when fan-rant mode is enabled for losses
            
        Returns:
            Game summary text or None if not available
        """
        # Import here to avoid circular dependency
        try:
            import os
            from .extractors import MLBGameExtractor
            from ..llm.summary import MLBGameSummarizer, MLBFanRantSummarizer
            date_str = date.strftime("%Y-%m-%d")
            extractor = MLBGameExtractor()
            raw = extractor.fetch_raw_data(team_id, date_str)
            extracted = extractor.extract_key_info(raw)
            if isinstance(extracted, str):
                return extracted

            use_rant = False
            losing_team: Optional[str] = None
            if mad_fan and is_primary_favorite and raw:
                home_id = (
                    raw.get("gameData", {}).get("teams", {}).get("home", {}).get("id")
                )
                home_score = int(extracted["home_score"])
                away_score = int(extracted["away_score"])
                if home_id == team_id:
                    team_won = home_score > away_score
                    losing_team = str(extracted["home_team"])
                else:
                    team_won = away_score > home_score
                    losing_team = str(extracted["away_team"])
                use_rant = not team_won

            if use_rant and losing_team is not None:
                summarizer: MLBGameSummarizer = MLBFanRantSummarizer(
                    gemini_api_key=os.getenv("GEMINI_API_KEY"),
                    grok_api_key=os.getenv("GROK_API_KEY"),
                )
                data = {**extracted, "losing_team": losing_team}
            else:
                summarizer = MLBGameSummarizer(
                    gemini_api_key=os.getenv("GEMINI_API_KEY"),
                    grok_api_key=os.getenv("GROK_API_KEY"),
                )
                data = extracted  # type: ignore[assignment]

            llm_choice = "gemini" if os.getenv("GEMINI_API_KEY") else "grok"
            return summarizer.generate_summary(llm_choice=llm_choice, data=data)
        except Exception as e:
            print(f"Error getting MLB game summary: {e}")
            return None

    def get_allstar_game_scores(self, date: datetime) -> list:
        """Get MLB All-Star game scores (`gameType='A'`) for a specific date."""
        game_date = date.strftime("%Y-%m-%d")
        url = (
            f"{self.base_url}/api/v1/schedule"
            f"?sportId=1"
            f"&gameType=A"
            f"&startDate={game_date}"
            f"&endDate={game_date}"
        )
        try:
            response = requests.get(url)
            response.raise_for_status()
            data = response.json()
        except Exception as e:
            print(f"Error fetching All-Star schedule: {e}")
            return []

        games = []
        for date_data in data.get("dates", []):
            for game in date_data.get("games", []):
                if game.get("gameType") != "A":
                    continue
                game_info = {
                    "gameDate": game.get("gameDate"),
                    "away_team": game["teams"]["away"]["team"]["name"],
                    "home_team": game["teams"]["home"]["team"]["name"],
                    "away_score": game["teams"]["away"].get("score"),
                    "home_score": game["teams"]["home"].get("score"),
                    "status": game["status"]["detailedState"],
                    "away_id": game["teams"]["away"]["team"]["id"],
                    "home_id": game["teams"]["home"]["team"]["id"],
                }
                games.append(game_info)
        return games

    def get_allstar_box_scores(self, date: datetime) -> Optional[Dict[str, Any]]:
        """Get side-by-side box scores for AL (id 159) and NL (id 160) for a given date."""
        game_pk = self._get_game_pk_by_type("A", date)
        if not game_pk:
            game_pk = self._get_game_pk(160, date) or self._get_game_pk(159, date)
        if not game_pk:
            print(f"No completed All-Star game found on {date.strftime('%Y-%m-%d')}.")
            return None

        try:
            boxscore_url = f"{self.base_url}/api/v1/game/{game_pk}/boxscore"
            boxscore_response = requests.get(boxscore_url)
            boxscore_response.raise_for_status()
            boxscore_data = boxscore_response.json()
            if not boxscore_data:
                return None

            result = {}
            for t_key in ['away', 'home']:
                t_info = boxscore_data['teams'][t_key]
                t_id = t_info['team']['id']
                t_name = t_info['team']['name']
                players = t_info['players']

                batting_stats = []
                pitching_stats = []

                for player_data in players.values():
                    p_name = player_data['person']['fullName']
                    bs = player_data['stats'].get('batting', {})
                    ps = player_data['stats'].get('pitching', {})

                    if bs.get('atBats', 0) > 0 or bs.get('plateAppearances', 0) > 0 or bs.get('runs', 0) > 0 or bs.get('rbi', 0) > 0:
                        batting_stats.append({
                            'name': p_name,
                            'AB': bs.get('atBats', 0),
                            'R': bs.get('runs', 0),
                            'H': bs.get('hits', 0),
                            'HR': bs.get('homeRuns', 0),
                            'RBI': bs.get('rbi', 0),
                            'BB': bs.get('baseOnBalls', 0),
                            'SO': bs.get('strikeOuts', 0),
                        })

                    if ps.get('inningsPitched', '0.0') != '0.0' or ps.get('battersFaced', 0) > 0:
                        pitching_stats.append({
                            'name': p_name,
                            'IP': ps.get('inningsPitched', '0.0'),
                            'H': ps.get('hits', 0),
                            'R': ps.get('runs', 0),
                            'ER': ps.get('earnedRuns', 0),
                            'BB': ps.get('baseOnBalls', 0),
                            'SO': ps.get('strikeOuts', 0),
                        })

                league_key = "AL" if t_id == 159 or "American" in t_name else "NL"
                result[league_key] = {
                    'team_name': t_name,
                    'batting_stats': batting_stats,
                    'pitching_stats': pitching_stats,
                }

            return result
        except Exception as e:
            print(f"Error getting All-Star box score: {e}")
            return None

    def get_allstar_game_summary(self, date: datetime) -> Optional[str]:
        """Get ~500-word regular game summary for the All-Star game from NL perspective."""
        try:
            import os
            from .extractors import MLBGameExtractor
            from ..llm.summary import MLBAllStarGameSummarizer
            date_str = date.strftime("%Y-%m-%d")
            extractor = MLBGameExtractor()
            raw = extractor.fetch_raw_data(160, date_str)
            if not raw:
                raw = extractor.fetch_raw_data(159, date_str)
            extracted = extractor.extract_key_info(raw)
            if isinstance(extracted, str):
                return extracted

            summarizer = MLBAllStarGameSummarizer(
                gemini_api_key=os.getenv("GEMINI_API_KEY"),
                grok_api_key=os.getenv("GROK_API_KEY"),
            )
            llm_choice = "gemini" if os.getenv("GEMINI_API_KEY") else "grok"
            return summarizer.generate_summary(llm_choice=llm_choice, data=extracted)
        except Exception as e:
            print(f"Error getting All-Star game summary: {e}")
            return None
    def get_derby_game_pk(self, date: datetime) -> Optional[int]:
        """
        Get the gamePk for the MLB Home Run Derby on or around a specific date.
        If no Derby is found on the exact date, searches recent days or the month of July.
        
        Args:
            date: The date to search for the Home Run Derby event
            
        Returns:
            The event id / gamePk if found, or None
        """
        headers = {"User-Agent": "Mozilla/5.0"}

        def _check_url(url: str) -> Optional[int]:
            try:
                response = requests.get(url, headers=headers, timeout=10)
                if response.status_code != 200:
                    return None
                data = response.json()
                for date_data in data.get("dates", []):
                    for event in date_data.get("events", []):
                        name = event.get("name", "")
                        if "Home Run Derby" in name and "Testing" not in name and "Batting Practice" not in name:
                            return int(event["id"])
                    for game in date_data.get("games", []):
                        description = game.get("description", "")
                        if "Home Run Derby" in description:
                            return int(game["gamePk"])
            except Exception as e:
                print(f"Error checking schedule URL {url}: {e}")
            return None

        # 1. Check exact date
        game_date = date.strftime("%Y-%m-%d")
        found = _check_url(f"{self.base_url}/api/v1/schedule?sportId=1&date={game_date}&scheduleTypes=events")
        if found:
            return found

        # 2. Check yesterday and two days ago (common when running morning reports after the Derby)
        for d in (1, 2):
            prev_date = (date - timedelta(days=d)).strftime("%Y-%m-%d")
            found = _check_url(f"{self.base_url}/api/v1/schedule?sportId=1&date={prev_date}&scheduleTypes=events")
            if found:
                return found

        # 3. Search the month of July for the target year (Derby is always mid-July)
        year = date.year
        found = _check_url(f"{self.base_url}/api/v1/schedule?sportId=1&startDate={year}-07-01&endDate={year}-07-31&scheduleTypes=events")
        if found:
            return found

        # 4. If no event found in target year (or running before July), check previous year or fallback to 2024 Derby (773161)
        if year > 2024:
            found = _check_url(f"{self.base_url}/api/v1/schedule?sportId=1&startDate={year-1}-07-01&endDate={year-1}-07-31&scheduleTypes=events")
            if found:
                return found

        # Default fallback to 2024 Home Run Derby if no future Derby is scheduled yet
        return 773161

    def fetch_derby_bracket(self, game_pk: int) -> Optional[Dict[str, Any]]:
        """
        Fetch and parse bracket data for the Home Run Derby.
        
        Args:
            game_pk: The Home Run Derby event gamePk
            
        Returns:
            Parsed bracket structure including rounds, matchups, champion, and runner-up
        """
        url = f"{self.base_url}/api/v1/homeRunDerby/{game_pk}/bracket"
        headers = {"User-Agent": "Mozilla/5.0"}
        try:
            response = requests.get(url, headers=headers, timeout=10)
            if response.status_code == 404:
                return None
            response.raise_for_status()
            data = response.json()
            
            rounds_summary = []
            champion = None
            runner_up = None
            
            def _parse_seed_hits(seed: Any) -> int:
                if not isinstance(seed, dict):
                    return 0
                for key in ("numHomeRuns", "numPoints", "homeRuns"):
                    if key in seed and seed[key] is not None:
                        try:
                            return int(seed[key])
                        except (ValueError, TypeError):
                            pass
                val = seed.get("hits")
                if isinstance(val, dict):
                    for k in ("total", "hits", "homeRuns"):
                        if k in val and val[k] is not None:
                            try:
                                return int(val[k])
                            except (ValueError, TypeError):
                                pass
                elif isinstance(val, list):
                    hr_count = sum(1 for h in val if isinstance(h, dict) and (h.get("homeRun") is True or h.get("isHomeRun") is True))
                    if hr_count > 0:
                        return hr_count
                    return len(val)
                elif val is not None:
                    try:
                        return int(val)
                    except (ValueError, TypeError):
                        pass
                return 0

            rounds = data.get("rounds", [])
            for rnd in rounds:
                round_obj = rnd.get("round", "")
                if isinstance(round_obj, dict):
                    round_name = round_obj.get("name", str(round_obj))
                else:
                    round_name = f"Round {round_obj}" if str(round_obj).isdigit() else str(round_obj)
                    if round_obj == 1:
                        round_name = "Round 1"
                    elif round_obj == 2:
                        round_name = "Semifinals"
                    elif round_obj == 3:
                        round_name = "Finals"
                
                matchups_list = []
                for m in rnd.get("matchups", []):
                    top = m.get("topSeed", {})
                    bot = m.get("bottomSeed", {})
                    
                    top_player = top.get("player", {}).get("fullName", "TBD") if isinstance(top.get("player"), dict) else str(top.get("player", "TBD"))
                    top_hits = _parse_seed_hits(top)
                    
                    bot_player = bot.get("player", {}).get("fullName", "TBD") if isinstance(bot.get("player"), dict) else str(bot.get("player", "TBD"))
                    bot_hits = _parse_seed_hits(bot)
                    
                    top_is_winner = top.get("isWinner", top.get("winner")) is True
                    bot_is_winner = bot.get("isWinner", bot.get("winner")) is True
                    winner_obj = m.get("winner")

                    if top_is_winner and not bot_is_winner:
                        winner_name = top_player
                    elif bot_is_winner and not top_is_winner:
                        winner_name = bot_player
                    elif isinstance(winner_obj, dict):
                        winner_name = winner_obj.get("fullName", "TBD")
                    elif isinstance(winner_obj, str) and winner_obj and winner_obj != "TBD":
                        winner_name = winner_obj
                    elif top_hits > bot_hits:
                        winner_name = top_player
                    elif bot_hits > top_hits:
                        winner_name = bot_player
                    else:
                        winner_name = "TBD"
                    
                    matchups_list.append({
                        "top_seed": {"player": top_player, "hits": top_hits},
                        "bottom_seed": {"player": bot_player, "hits": bot_hits},
                        "winner": winner_name
                    })
                
                rounds_summary.append({
                    "round_name": round_name,
                    "matchups": matchups_list
                })
            
            if rounds_summary and rounds_summary[-1]["matchups"]:
                final_matchup = rounds_summary[-1]["matchups"][-1]
                top_s = final_matchup["top_seed"]
                bot_s = final_matchup["bottom_seed"]
                winner_name = final_matchup["winner"]
                
                if winner_name == top_s["player"]:
                    champion = top_s
                    runner_up = bot_s
                elif winner_name == bot_s["player"]:
                    champion = bot_s
                    runner_up = top_s
                else:
                    if top_s["hits"] >= bot_s["hits"]:
                        champion = top_s
                        runner_up = bot_s
                    else:
                        champion = bot_s
                        runner_up = top_s
                        
            return {
                "rounds": rounds_summary,
                "champion": champion,
                "runner_up": runner_up
            }
        except Exception as e:
            print(f"Error fetching MLB Home Run Derby bracket: {e}")
            return None

    def fetch_derby_statcast(self, game_pk: int) -> Optional[Dict[str, Any]]:
        """
        Fetch and parse Statcast pool data for the Home Run Derby.
        
        Args:
            game_pk: The Home Run Derby event gamePk
            
        Returns:
            Parsed Statcast highlights including longest home run and hardest hit ball
        """
        url = f"{self.base_url}/api/v1/homeRunDerby/{game_pk}/pool"
        headers = {"User-Agent": "Mozilla/5.0"}
        try:
            response = requests.get(url, headers=headers, timeout=10)
            if response.status_code == 404:
                return None
            response.raise_for_status()
            data = response.json()
            
            longest_dist = 0
            longest_player = "N/A"
            hardest_vel = 0.0
            hardest_player = "N/A"
            
            for rnd in data.get("rounds", []):
                for b in rnd.get("batters", []):
                    pname = b.get("player", {}).get("fullName", "Unknown")
                    for hit in b.get("hits", []):
                        if not hit.get("isHomeRun", False):
                            continue
                        hd = hit.get("hitData", {})
                        dist = hd.get("totalDistance", 0)
                        vel = hd.get("launchSpeed", 0.0)
                        if dist > longest_dist:
                            longest_dist = dist
                            longest_player = pname
                        if vel > hardest_vel:
                            hardest_vel = vel
                            hardest_player = pname
                            
            return {
                "longest_hr": {"player": longest_player, "distance": longest_dist},
                "hardest_hit": {"player": hardest_player, "exit_velocity": hardest_vel}
            }
        except Exception as e:
            print(f"Error fetching MLB Home Run Derby Statcast pool: {e}")
            return None

    def get_home_run_derby_summary(self, date: datetime, game_pk: Optional[int] = None) -> Optional[Dict[str, Any]]:
        """
        Get comprehensive Home Run Derby summary including bracket and Statcast highlights.
        
        Args:
            date: The target date
            game_pk: Optional explicit gamePk (useful for historical testing)
            
        Returns:
            Combined dictionary of Derby data or None if unavailable
        """
        if game_pk is None:
            game_pk = self.get_derby_game_pk(date)
            if game_pk is None:
                return None
                
        bracket_data = self.fetch_derby_bracket(game_pk)
        statcast_data = self.fetch_derby_statcast(game_pk)
        
        if not bracket_data and not statcast_data:
            return None
            
        return {
            "game_pk": game_pk,
            "date": date.strftime("%Y-%m-%d"),
            "bracket": bracket_data or {},
            "statcast": statcast_data or {}
        }

