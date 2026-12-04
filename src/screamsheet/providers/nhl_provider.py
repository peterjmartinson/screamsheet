"""NHL data provider for fetching NHL game data."""
import json
import logging
import requests
import pandas as pd
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional, List, Dict, Tuple
from zoneinfo import ZoneInfo

from ..base import SportsDataProvider

logger = logging.getLogger(__name__)


class NHLDataProvider(SportsDataProvider):
    """
    Data provider for NHL using the NHL API.
    
    Provides access to:
    - Game scores
    - League standings
    - Box scores
    - Game summaries (via LLM)
    """
    
    FINAL_STATUS_CODE = 'OFF'
    
    def __init__(self, **config):
        super().__init__(**config)
        self.base_url = "https://api-web.nhle.com/v1"
        self.dump = config.get('dump', False)

    def _dump_json(self, response, output_filename: str) -> None:
        """Write a requests Response JSON body to a timestamped file in logfiles/."""
        output_dir = Path(__file__).resolve().parent.parent.parent.parent / "logfiles"
        output_dir.mkdir(exist_ok=True)
        filedate = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        filepath = output_dir / f"{output_filename}_{filedate}.json"
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(response.json(), f, indent=4)
        print(f"{filepath} written")

    def get_game_scores(self, date: datetime) -> List[Dict]:
        """
        Get NHL game scores for a specific date.
        
        Args:
            date: The date to fetch scores for
            
        Returns:
            List of game score dictionaries
        """
        game_date = date.strftime("%Y-%m-%d")
        url = f"{self.base_url}/schedule/{game_date}"
        
        response = requests.get(url)
        response.raise_for_status()
        data = response.json()
        
        if self.dump:
            self._dump_json(response, "nhl_game_scores")
        
        games = []
        games_for_the_day = []
        game_weeks = data.get('gameWeek', [])
        for day in game_weeks:
            if day.get('date') == game_date:
                games_for_the_day = day.get('games', [])
                break
        else:
            if game_weeks:
                games_for_the_day = game_weeks[0].get('games', [])
        
        for game in games_for_the_day:
            game_state = game['gameState']
            
            if game_state in ['FINAL', 'OFF', 'LIVE']:
                game_type: int = game.get('gameType', 2)
                away_place_name = game['awayTeam']['placeName']['default']
                home_place_name = game['homeTeam']['placeName']['default']
                away_team_name = game['awayTeam']['commonName']['default']
                home_team_name = game['homeTeam']['commonName']['default']
                away_abbrev: str = game['awayTeam'].get('abbrev', '')
                home_abbrev: str = game['homeTeam'].get('abbrev', '')

                # Playoffs: use location name only (saves space for the series badge)
                if game_type == 3:
                    away_display = away_place_name
                    home_display = home_place_name
                else:
                    away_display = f"{away_place_name} {away_team_name}"
                    home_display = f"{home_place_name} {home_team_name}"
                
                away_score_raw = game['awayTeam'].get('score')
                home_score_raw = game['homeTeam'].get('score')
                away_score = int(away_score_raw) if away_score_raw is not None else 0
                home_score = int(home_score_raw) if home_score_raw is not None else 0

                series_status: Optional[Dict[str, Any]] = None
                raw_series = game.get('seriesStatus')
                if game_type == 3 and raw_series:
                    series_status = {
                        "top_seed_abbrev": raw_series['topSeedTeamAbbrev'],
                        "top_seed_wins": int(raw_series['topSeedWins']),
                        "bottom_seed_abbrev": raw_series['bottomSeedTeamAbbrev'],
                        "bottom_seed_wins": int(raw_series['bottomSeedWins']),
                        "needed_to_win": int(raw_series['neededToWin']),
                    }
                
                game_info = {
                    "gameDate": game.get('startTimeUTC'),
                    "away_team": away_display,
                    "home_team": home_display,
                    "away_abbrev": away_abbrev,
                    "home_abbrev": home_abbrev,
                    "away_score": away_score,
                    "home_score": home_score,
                    "status": game_state,
                    "game_type": game_type,
                    "series_status": series_status,
                }
                games.append(game_info)
        
        return games

    def get_day_schedule(self, date: Optional[datetime] = None) -> List[Dict[str, Any]]:
        """Get NHL games and TV broadcast info scheduled for a calendar date (ET)."""
        et_tz = ZoneInfo("America/New_York")
        dt = date or datetime.now(et_tz)
        target_date_et = dt.date() if isinstance(dt, datetime) else dt
        game_date_str = target_date_et.strftime("%Y-%m-%d")

        url = f"{self.base_url}/schedule/{game_date_str}"
        try:
            response = requests.get(url, timeout=10)
            response.raise_for_status()
            data = response.json()
        except requests.exceptions.RequestException as e:
            logger.warning("Error fetching NHL day schedule for %s: %s", game_date_str, e)
            return []

        games_for_the_day: List[Dict[str, Any]] = []
        game_weeks = data.get("gameWeek", [])
        for day in game_weeks:
            if day.get("date") == game_date_str:
                games_for_the_day = day.get("games", [])
                break
        else:
            if game_weeks and "date" not in game_weeks[0]:
                games_for_the_day = game_weeks[0].get("games", [])

        def _append_unique(lst: List[str], item: str) -> None:
            if item and item not in lst:
                lst.append(item)

        games: List[Dict[str, Any]] = []
        for game in games_for_the_day:
            away_obj = game.get("awayTeam", {})
            home_obj = game.get("homeTeam", {})
            away_place = away_obj.get("placeName", {}).get("default", "")
            away_common = away_obj.get("commonName", {}).get("default", "")
            home_place = home_obj.get("placeName", {}).get("default", "")
            home_common = home_obj.get("commonName", {}).get("default", "")
            away_team_name = f"{away_place} {away_common}".strip() or away_obj.get("abbrev", "Away Team")
            home_team_name = f"{home_place} {home_common}".strip() or home_obj.get("abbrev", "Home Team")
            away_team_id = away_obj.get("id")
            home_team_id = home_obj.get("id")

            raw_start = str(game.get("startTimeUTC", ""))
            time_et = ""
            game_date_et = target_date_et
            sort_ts = ""
            if raw_start:
                try:
                    parsed_dt = datetime.fromisoformat(raw_start.replace("Z", "+00:00"))
                    dt_et = parsed_dt.astimezone(et_tz)
                    time_et = dt_et.strftime("%-I:%M%p").lower() + " ET"
                    game_date_et = dt_et.date()
                    sort_ts = dt_et.isoformat()
                except Exception:
                    time_et = ""

            tv_list = [b for b in game.get("tvBroadcasts", []) if isinstance(b, dict)]
            national_us: List[str] = []
            home_us: List[str] = []
            away_us: List[str] = []
            home_other: List[str] = []
            away_other: List[str] = []
            other_all: List[str] = []

            for b in tv_list:
                net = str(b.get("network", "")).strip()
                if not net:
                    continue
                market = str(b.get("market", "")).upper()
                country = str(b.get("countryCode", "")).upper()
                is_us = country == "US" or not country

                if market == "N":
                    if is_us:
                        _append_unique(national_us, net)
                    else:
                        _append_unique(other_all, net)
                elif market == "H":
                    if is_us:
                        _append_unique(home_us, net)
                    else:
                        _append_unique(home_other, net)
                elif market == "A":
                    if is_us:
                        _append_unique(away_us, net)
                    else:
                        _append_unique(away_other, net)
                else:
                    _append_unique(other_all, net)

            local_home = home_us if home_us else home_other
            local_away = away_us if away_us else away_other

            broadcast_names: List[str] = []
            for n in national_us + local_home + local_away:
                _append_unique(broadcast_names, n)
            if not broadcast_names:
                for n in other_all:
                    _append_unique(broadcast_names, n)

            broadcast_str = ", ".join(broadcast_names)
            if time_et and broadcast_str:
                schedule_line = f"{away_team_name} @ {home_team_name}: {time_et} ({broadcast_str})"
            elif time_et:
                schedule_line = f"{away_team_name} @ {home_team_name}: {time_et}"
            else:
                schedule_line = f"{away_team_name} @ {home_team_name}"

            games.append({
                "game_id": str(game.get("id", "")),
                "game_date": raw_start,
                "game_date_et": game_date_et,
                "time_et": time_et,
                "away_team": away_team_name,
                "home_team": home_team_name,
                "away_team_id": int(away_team_id) if away_team_id is not None else None,
                "home_team_id": int(home_team_id) if home_team_id is not None else None,
                "broadcasts": broadcast_names,
                "broadcast": broadcast_str,
                "national_broadcasts": national_us,
                "local_broadcasts": {"home": local_home, "away": local_away},
                "is_national": bool(national_us),
                "schedule_line": schedule_line,
                "_sort_ts": sort_ts,
            })

        games.sort(key=lambda g: (g.get("_sort_ts", ""), g.get("away_team", ""), g.get("home_team", "")))
        for g in games:
            g.pop("_sort_ts", None)
        return games
    
    def get_standings(self) -> pd.DataFrame:
        """
        Get current NHL league standings.
        
        Returns:
            DataFrame with standings data
        """
        url = f"{self.base_url}/standings/now"
        
        response = requests.get(url)
        response.raise_for_status()
        data = response.json()
        
        if self.dump:
            self._dump_json(response, "nhl_standings")
        
        team_list: List[Dict[str, Any]] = []
        
        for team_record in data.get("standings", []):
            name = team_record.get("teamName", {}).get("default")
            division = team_record.get("divisionName")
            conference = team_record.get("conferenceName")
            
            streak_code = team_record.get("streakCode")
            streak_count = team_record.get("streakCount")
            streak_str = f"{streak_code}{streak_count}" if streak_code and streak_count is not None else "-"
            team_obj = {
                "conference": conference,
                "division": division,
                "team": name,
                "divisionRank": team_record.get("divisionSequence"),
                "GP": team_record.get("gamesPlayed"),
                "W": team_record.get("wins"),
                "L": team_record.get("losses"),
                "OTL": team_record.get("otLosses"),
                "P": team_record.get("points"),
                "PCT": team_record.get("pointPctg"),
                "GF": team_record.get("goalFor"),
                "GA": team_record.get("goalAgainst"),
                "DIFF": team_record.get("goalDifferential"),
                "STRK": streak_str,
            }
            team_list.append(team_obj)
        
        standings = pd.DataFrame(team_list)
        return standings.sort_values(
            by=['conference', 'division', 'divisionRank'],
            ascending=[True, True, True]
        ).reset_index(drop=True)
    
    def get_box_score(self, team_id: int, date: datetime) -> Optional[Any]:
        """
        Get box score for a specific team and date.
        
        Args:
            team_id: The NHL team ID
            date: The date to fetch box score for
            
        Returns:
            Box score data or None if not available
        """
        try:
            from .nhl_boxscore import get_nhl_boxscore
            game_pk = self._get_game_pk(team_id, date)
            if game_pk:
                return get_nhl_boxscore(team_id, game_pk)
            return None
        except Exception as e:
            print(f"Error getting NHL box score: {e}")
            return None
    
    def get_game_summary(self, team_id: int, date: datetime, is_primary_favorite: bool = False, mad_fan: bool = False) -> Optional[str]:
        """
        Get game summary for a specific team and date.

        When ``mad_fan`` is True, ``is_primary_favorite`` is True, and the
        featured team lost, the summary uses the angry-fan rant persona instead
        of the neutral recap.

        Args:
            team_id: The NHL team ID
            date: The date to fetch summary for
            is_primary_favorite: True when this is the #1 priority team
            mad_fan: True when fan-rant mode is enabled for losses
            
        Returns:
            Game summary text or None if not available
        """
        try:
            import os
            from .extractors import NHLGameExtractor
            from ..llm.summary import NHLGameSummarizer, NHLFanRantSummarizer
            game_pk = self._get_game_pk(team_id, date)
            if not game_pk:
                return None
            extractor = NHLGameExtractor()
            raw = extractor.fetch_raw_data(game_pk)
            extracted = extractor.extract_key_info(raw)
            if isinstance(extracted, str):
                return extracted

            use_rant = False
            losing_team: Optional[str] = None
            if mad_fan and is_primary_favorite and raw:
                home_id = raw.get("homeTeam", {}).get("id")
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
                summarizer: NHLGameSummarizer = NHLFanRantSummarizer(
                    gemini_api_key=os.getenv("GEMINI_API_KEY"),
                    grok_api_key=os.getenv("GROK_API_KEY"),
                )
                data = {**extracted, "losing_team": losing_team}
            else:
                summarizer = NHLGameSummarizer(
                    gemini_api_key=os.getenv("GEMINI_API_KEY"),
                    grok_api_key=os.getenv("GROK_API_KEY"),
                )
                data = extracted  # type: ignore[assignment]

            return summarizer.generate_summary(llm_choice="gemini", data=data)
        except Exception as e:
            print(f"Error getting NHL game summary: {e}")
            return None
    
    def has_game(self, team_id: int, date: datetime) -> bool:
        """Return True if the team played a completed game on the given date."""
        return self._get_game_pk(team_id, date) is not None

    def get_all_teams_for_date(self, date: datetime) -> List[Tuple[int, str]]:
        """Return (team_id, team_name) for all completed non-preseason games on date."""
        game_date = date.strftime("%Y-%m-%d")
        url = f"{self.base_url}/schedule/{game_date}"
        try:
            response = requests.get(url)
            response.raise_for_status()
            data = response.json()
        except requests.exceptions.RequestException as e:
            print(f"Error fetching NHL schedule for fallback: {e}")
            return []

        teams: List[Tuple[int, str]] = []
        for day in data.get("gameWeek", []):
            if "date" in day and day.get("date") != game_date:
                continue
            for game in day.get("games", []):
                game_state = game.get("gameState", "")
                game_type = game.get("gameType", 2)
                if game_state not in ("FINAL", "OFF"):
                    continue
                if game_type == 1:  # preseason
                    continue
                away = game["awayTeam"]
                home = game["homeTeam"]
                away_name = f"{away['placeName']['default']} {away['commonName']['default']}"
                home_name = f"{home['placeName']['default']} {home['commonName']['default']}"
                teams.append((int(away["id"]), away_name))
                teams.append((int(home["id"]), home_name))
        return teams

    def _get_game_pk(self, team_id: int, date: datetime) -> Optional[int]:
        """
        Get the game PK for a specific team and date.
        
        Args:
            team_id: The NHL team ID
            date: The date to fetch game PK for
            
        Returns:
            Game PK or None if not found
        """
        game_date_str = date.strftime('%Y-%m-%d')
        schedule_url = f"{self.base_url}/schedule/{game_date_str}"
        
        try:
            schedule_response = requests.get(schedule_url)
            schedule_response.raise_for_status()
            schedule_data = schedule_response.json()
            
            if self.dump:
                self._dump_json(schedule_response, "nhl_get_game_pk")
            
            game_pk = None
            
            if 'gameWeek' in schedule_data and schedule_data['gameWeek']:
                for day in schedule_data['gameWeek']:
                    if "date" in day and day.get("date") != game_date_str:
                        continue
                    for game in day.get('games', []):
                        if str(game['gameState']) in ('FINAL', self.FINAL_STATUS_CODE):
                            home_id = game['homeTeam']['id']
                            away_id = game['awayTeam']['id']
                            
                            if home_id == team_id or away_id == team_id:
                                game_pk = game['id']
                                break
                    if game_pk:
                        return game_pk
            
            if not game_pk:
                print(f"No completed game found for team ID {team_id} on {game_date_str}.")
            return None
        except requests.exceptions.RequestException as e:
            print(f"Error fetching NHL data: {e}")
            return None
