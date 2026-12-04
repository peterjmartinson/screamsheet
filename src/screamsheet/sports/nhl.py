"""NHL screamsheet implementation."""
from typing import List, Optional, Tuple
from datetime import datetime

from .base_sports import SportsScreamsheet
from ..components.box_score import NHLBoxScoreComponent
from ..components.game_scores import NHLGameScoresComponent
from ..components.standings import NHLStandingsComponent
from ..providers.nhl_provider import NHLDataProvider


class NHLScreamsheet(SportsScreamsheet):
    """NHL-specific screamsheet."""
    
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
        """
        Initialize NHL screamsheet.
        
        Args:
            output_filename: Path to save the PDF
            team_id: NHL team ID (deprecated — use favorite_teams)
            team_name: Team name (deprecated — use favorite_teams)
            date: Target date for game data lookups (defaults to yesterday)
            display_date: Date shown in the subtitle header (defaults to date)
            favorite_teams: Priority-ordered list of (team_id, team_name) tuples.
            mad_fan: If True, generate an enraged hometown-fan recap when the primary
                favorite team loses. Defaults to False.
            title: Optional custom title override for the screamsheet header.
        """
        super().__init__(
            sport_name="NHL",
            output_filename=output_filename,
            team_id=team_id,
            team_name=team_name,
            date=date,
            display_date=display_date,
            favorite_teams=favorite_teams,
            mad_fan=mad_fan,
            title=title,
        )
    
    def create_provider(self) -> NHLDataProvider:
        """Create NHL data provider."""
        return NHLDataProvider()

    def create_game_scores_component(self) -> NHLGameScoresComponent:
        """Create NHL game scores component (with today's TV broadcasts)."""
        return NHLGameScoresComponent(
            title="NHL Game Scores",
            provider=self.provider,
            date=self.date,
            display_date=self.display_date,
            favorite_teams=self.favorite_teams,
            include_upcoming_schedule=True,
        )

    def create_standings_component(self) -> NHLStandingsComponent:
        """Create NHL standings component."""
        return NHLStandingsComponent(
            title="NHL Standings",
            provider=self.provider,
            date=self.date,
        )

    def create_box_score_component(
        self,
        team_id: int,
        team_name: str,
        is_primary_favorite: bool = False,
    ) -> NHLBoxScoreComponent:
        """Create NHL box score component."""
        return NHLBoxScoreComponent(
            title=f"{team_name} Box Score",
            provider=self.provider,
            team_id=team_id,
            date=self.date,
            is_primary_favorite=is_primary_favorite,
            mad_fan=self.mad_fan,
        )
