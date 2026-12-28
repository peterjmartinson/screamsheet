"""NFL screamsheet implementation."""
import random
from typing import List, Optional, Tuple
from datetime import datetime, timedelta

from .base_sports import SportsScreamsheet
from .nfl_router import ScreamSheetRouter, NFLDayStrategy
from ..providers.nfl_provider import NFLDataProvider
from ..providers.nfl_news_provider import NFLNewsProvider
from ..llm.summary import NFLNewsSummarizer
from ..base import Section
from ..components.box_score import NFLBoxScoreComponent
from ..components.game_scores import NFLGameScoresComponent
from ..components.news import NFLNewsComponent
from ..components.nfl_injuries import NFLInjuriesComponent
from ..components.standings import NFLStandingsComponent
from ..renderers import (
    GameScoresSection,
    StandingsSection,
    BoxScoreSection,
    NFLInjuriesSection,
    NewsArticlesSection,
)


class NFLScreamsheet(SportsScreamsheet):
    """NFL-specific screamsheet with day-of-week strategy routing."""
    
    def __init__(
        self,
        output_filename: str,
        team_id: Optional[int] = None,
        team_name: Optional[str] = None,
        date: Optional[datetime] = None,
        display_date: Optional[datetime] = None,
        favorite_teams: Optional[List[Tuple[int, str]]] = None,
        mad_fan: bool = False,
        title: Optional[str] = None,
    ):
        super().__init__(
            sport_name="NFL",
            output_filename=output_filename,
            team_id=team_id,
            team_name=team_name,
            date=date,
            display_date=display_date,
            favorite_teams=favorite_teams,
            mad_fan=mad_fan,
            title=title,
        )
        self.router = ScreamSheetRouter(override_date=self.display_date or self.date)
        self.strategy = self.router.get_strategy(self.display_date or self.date)
        self._has_yesterday_recap: bool = False
        fav_team_names = [t[1] for t in self.favorite_teams] if self.favorite_teams else []
        self.news_provider = NFLNewsProvider(
            favorite_teams=fav_team_names,
            max_articles=4,
            injury_focus=(self.strategy in (NFLDayStrategy.TNF_SCOUTING, NFLDayStrategy.STANDINGS_AND_INJURIES)),
        )
    
    def create_provider(self) -> NFLDataProvider:
        """Create NFL data provider."""
        return NFLDataProvider()

    def create_standings_component(self, title: str = "NFL Standings") -> NFLStandingsComponent:
        """Create NFL standings component."""
        return NFLStandingsComponent(
            title=title,
            provider=self.provider,
            date=self.date,
        )
    
    def get_subtitle(self) -> Optional[str]:
        """Return clean, human-readable day subtitle in italics."""
        from .nfl_router import DAY_SUBTITLE_MAP
        if self._has_yesterday_recap and self.strategy not in (
            NFLDayStrategy.RECAP,
            NFLDayStrategy.MNF_RECAP,
            NFLDayStrategy.KEYS_TO_VICTORY,
        ):
            return f"{self.date.strftime('%A')} Game Recaps"
        return DAY_SUBTITLE_MAP.get(self.strategy, self.strategy.value)

    def _resolve_yesterday_featured_team(
        self,
        yesterday_teams: List[Tuple[int, str]],
    ) -> Tuple[Optional[Tuple[int, str]], bool, bool]:
        """Resolve which team from yesterday's completed games to feature on the back page.

        Prioritizes ``self.favorite_teams`` in order if any favorite played yesterday;
        otherwise picks a completed game from ``yesterday_teams``.

        Returns:
            (featured_team, is_favorite_match, is_primary_favorite)
        """
        if not yesterday_teams:
            return None, False, False

        for idx, (fav_id, fav_name) in enumerate(self.favorite_teams):
            fav_lower = (fav_name or "").strip().lower()
            for yt_id, yt_name in yesterday_teams:
                yt_lower = str(yt_name or "").strip().lower()
                id_match = bool(fav_id and yt_id and int(fav_id) == int(yt_id))
                name_match = bool(
                    fav_lower
                    and yt_lower
                    and (
                        fav_lower == yt_lower
                        or fav_lower in yt_lower
                        or yt_lower in fav_lower
                    )
                )
                if id_match or name_match:
                    resolved_id = int(yt_id) if yt_id else int(fav_id)
                    resolved_name = fav_name or str(yt_name)
                    return (resolved_id, resolved_name), True, (idx == 0)

        chosen = random.choice(yesterday_teams)
        return (int(chosen[0]), str(chosen[1])), False, False

    def get_date_string(self) -> str:
        """Return the formatted date string without cluttered season/week labels."""
        return (self.display_date or self.date).strftime("%B %d, %Y")

    def build_sections(self) -> List[Section]:
        """Build sections dynamically based on game availability and day strategy."""
        sections: List[Section] = []

        today_date = self.display_date or (self.date + timedelta(days=1))
        today_games = self.provider.get_day_schedule(today_date)
        fav_names = [t[1].lower() for t in self.favorite_teams] if self.favorite_teams else []

        today_schedule_lines: List[str] = []
        for g in today_games:
            line = g.get("schedule_line", "")
            if not line:
                away = g.get("away_team", "")
                home = g.get("home_team", "")
                time_et = g.get("time_et", "")
                b_str = g.get("broadcast", "")
                line = f"{away} @ {home}: {time_et} ({b_str})" if b_str else f"{away} @ {home}: {time_et}"
            away_lower = str(g.get("away_team", "")).lower()
            home_lower = str(g.get("home_team", "")).lower()
            is_fav = any(f in away_lower or f in home_lower for f in fav_names)
            if is_fav and not line.startswith("<b>"):
                line = f"<b>{line}</b>"
            today_schedule_lines.append(line)

        has_sched = len(today_schedule_lines) > 0

        def create_news_section(title: str) -> NFLNewsComponent:
            sched_title = "Tonight's Broadcast" if len(today_schedule_lines) == 1 else "Today's Broadcasts"
            sec = NFLNewsComponent(
                title=title,
                provider=self.news_provider,
                max_articles=3 if has_sched else 4,
                summarizer_class=NFLNewsSummarizer,
                schedule_items=today_schedule_lines if has_sched else None,
                schedule_title=sched_title,
            )
            sec.page_slot = "back"
            return sec
        
        fav_team = self.favorite_teams[0] if self.favorite_teams else None
        fav_id = fav_team[0] if fav_team else 0
        fav_name = fav_team[1] if fav_team else ""

        yesterday_teams = self.provider.get_all_teams_for_date(self.date) or []
        featured, is_fav_match, is_primary = self._resolve_yesterday_featured_team(yesterday_teams)
        has_yesterday_games = featured is not None
        self._has_yesterday_recap = has_yesterday_games

        featured_id = featured[0] if featured else fav_id
        featured_name = featured[1] if featured else (fav_name or "NFL")

        # Prioritize primary favorite team for injury sections; fall back to featured/first available
        injury_team_id = fav_id or featured_id
        injury_team_name = fav_name or featured_name

        def create_back_page_section(
            news_title: str,
            non_fav_box_title: Optional[str] = None,
        ) -> Section:
            if featured is not None:
                feat_id, feat_name = featured
                box_title = (
                    non_fav_box_title
                    if (non_fav_box_title and not is_fav_match)
                    else f"{feat_name} Box Score"
                )
                box_section = NFLBoxScoreComponent(
                    title=box_title,
                    provider=self.provider,
                    team_id=feat_id,
                    date=self.date,
                    is_primary_favorite=is_primary,
                    mad_fan=self.mad_fan,
                )
                box_section.page_slot = "back"
                return box_section
            return create_news_section(news_title)

        def create_scores_section(title: str = "NFL Game Scores") -> NFLGameScoresComponent:
            return NFLGameScoresComponent(
                title=title,
                provider=self.provider,
                date=self.date,
                upcoming_games=today_schedule_lines if (has_yesterday_games and has_sched) else None,
            )

        if self.strategy == NFLDayStrategy.RECAP:
            sections.append(create_scores_section("NFL Game Scores"))
            sections.append(self.create_standings_component("NFL Standings"))
            sections.append(create_back_page_section("NFL Headlines & Recap"))

        elif self.strategy == NFLDayStrategy.MNF_RECAP:
            if has_yesterday_games:
                sections.append(create_scores_section("Monday Night Football"))
            sections.append(self.create_standings_component("NFL Standings & Division Check"))
            sections.append(
                create_back_page_section(
                    "NFL Headlines & News",
                    non_fav_box_title="Monday Night Football Box Score",
                )
            )

        elif self.strategy == NFLDayStrategy.STANDINGS_AND_INJURIES:
            if has_yesterday_games:
                sections.append(create_scores_section("NFL Game Scores"))
            sections.append(self.create_standings_component("NFL Standings & Division Check"))
            if injury_team_id:
                sections.append(NFLInjuriesComponent(
                    title=f"{injury_team_name} Injury Report",
                    provider=self.provider,
                    team_id=injury_team_id,
                    team_name=injury_team_name,
                ))
            sections.append(create_back_page_section("NFL Injury & Roster News"))

        elif self.strategy == NFLDayStrategy.FILM_ROOM:
            if has_yesterday_games:
                sections.append(create_scores_section("NFL Game Scores"))
            sections.append(self.create_standings_component("NFL Standings & Power Metrics"))
            sections.append(create_back_page_section("NFL Film Room & League Intel"))

        elif self.strategy == NFLDayStrategy.TNF_SCOUTING:
            if has_yesterday_games:
                sections.append(create_scores_section("NFL Game Scores"))
            sections.append(self.create_standings_component("NFL Standings"))
            if injury_team_id:
                sections.append(NFLInjuriesComponent(
                    title=f"{injury_team_name} Injury Report",
                    provider=self.provider,
                    team_id=injury_team_id,
                    team_name=injury_team_name,
                ))
            sections.append(create_back_page_section("Thursday Night Football Preview & News"))

        elif self.strategy == NFLDayStrategy.KEYS_TO_VICTORY:
            if has_yesterday_games:
                sections.append(create_scores_section("Thursday Night Football"))
            sections.append(self.create_standings_component("NFL Standings & Playoff Picture"))
            sections.append(
                create_back_page_section(
                    "Weekend Keys to Victory & News",
                    non_fav_box_title="Thursday Night Football Box Score",
                )
            )

        elif self.strategy == NFLDayStrategy.WEEKEND_PREP:
            if has_yesterday_games:
                sections.append(create_scores_section("NFL Game Scores"))
            sections.append(self.create_standings_component("NFL Standings"))
            sections.append(create_back_page_section("Weekend Matchup Previews & Headlines"))

        else:
            if has_yesterday_games:
                sections.append(create_scores_section("NFL Game Scores"))
            sections.append(self.create_standings_component("NFL Standings"))
            sections.append(create_back_page_section("Sunday Gameday News & Roster Updates"))

        return sections
