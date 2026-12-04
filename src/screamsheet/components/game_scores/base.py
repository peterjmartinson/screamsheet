"""Base GameScoresComponent and playoff series badge helpers."""
from __future__ import annotations

from datetime import datetime, timedelta
import html
import logging
from typing import Any, Dict, List, Optional, Tuple

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

from ...base import DataProvider
from ..base import ComponentLayoutSpec, ScreamsheetComponent
from ..tv_schedule.base import escape_reportlab_schedule_line, filter_and_format_schedule

logger = logging.getLogger(__name__)


def _determine_series_badge(
    away_abbrev: str,
    home_abbrev: str,
    away_score: int,
    home_score: int,
    series_status: Dict[str, Any],
) -> Tuple[str, str]:
    """Return (badge_row, badge_text) for a playoff game.

    badge_row is "away" or "home".
    badge_text is one of "(leads X-Y)", "(won X-Y)", or "(tied X-X)".
    """
    top_abbrev = series_status["top_seed_abbrev"]
    top_wins = series_status["top_seed_wins"]
    bottom_abbrev = series_status["bottom_seed_abbrev"]
    bottom_wins = series_status["bottom_seed_wins"]
    needed = series_status["needed_to_win"]

    # Determine series winner/leader
    if top_wins == needed:
        leader_abbrev = top_abbrev
        badge_text = f"(won {top_wins}-{bottom_wins})"
    elif bottom_wins == needed:
        leader_abbrev = bottom_abbrev
        badge_text = f"(won {bottom_wins}-{top_wins})"
    elif top_wins > bottom_wins:
        leader_abbrev = top_abbrev
        badge_text = f"(leads {top_wins}-{bottom_wins})"
    elif bottom_wins > top_wins:
        leader_abbrev = bottom_abbrev
        badge_text = f"(leads {bottom_wins}-{top_wins})"
    else:
        # Tied — badge goes on game winner's row
        leader_abbrev = away_abbrev if away_score > home_score else home_abbrev
        badge_text = f"(tied {top_wins}-{bottom_wins})"

    badge_row = "away" if leader_abbrev == away_abbrev else "home"
    return badge_row, badge_text


class GameScoresComponent(ScreamsheetComponent):
    """Base component for displaying game scores in a 3-column grid."""

    layout_spec = ComponentLayoutSpec(
        weight=0.25,
        full_page_only=False,
        max_on_front_page=None,
        max_per_page=None,
        component_family="game_scores",
    )

    def __init__(
        self,
        title: str = "Game Scores",
        provider: Optional[DataProvider] = None,
        date: Optional[datetime] = None,
        upcoming_games: Optional[List[str]] = None,
        display_date: Optional[datetime] = None,
        favorite_teams: Optional[List[Any]] = None,
        include_upcoming_schedule: bool = False,
        include_all_upcoming: bool = False,
        upcoming_schedule_title: str = "Today's Broadcasts",
        **kwargs: Any,
    ) -> None:
        super().__init__(
            title=title,
            provider=provider,
            date=date,
            upcoming_games=upcoming_games,
            **kwargs,
        )
        self._upcoming_games_explicit: bool = upcoming_games is not None
        self.upcoming_games: List[str] = list(upcoming_games) if upcoming_games else []
        self.display_date: Optional[datetime] = display_date
        self.favorite_teams: List[Any] = list(favorite_teams) if favorite_teams else []
        self.include_upcoming_schedule: bool = bool(include_upcoming_schedule)
        self.include_all_upcoming: bool = bool(include_all_upcoming)
        self.upcoming_schedule_title: str = upcoming_schedule_title
        self.styles = getSampleStyleSheet()

        self.subtitle_style = ParagraphStyle(
            name="SectionSubtitle",
            parent=self.styles["h3"],
            fontName="Helvetica-Bold",
            fontSize=14,
            spaceAfter=12,
            alignment=TA_CENTER,
        )

    def _fetch_upcoming_schedule(self) -> List[str]:
        """Lazily fetch and format today's TV broadcast schedule from the provider."""
        if (
            not self.include_upcoming_schedule
            or self._upcoming_games_explicit
            or self.provider is None
            or not hasattr(self.provider, "get_day_schedule")
        ):
            return self.upcoming_games

        if self.display_date is not None and self.display_date > self.date:
            target_date = self.display_date
        else:
            target_date = self.date + timedelta(days=1)
        try:
            raw_games = self.provider.get_day_schedule(target_date)
        except Exception as exc:
            logger.warning("Failed to fetch upcoming broadcast schedule for %s: %s", self.title, exc)
            return []

        return filter_and_format_schedule(
            raw_games,
            favorite_teams=self.favorite_teams,
            include_all_games=self.include_all_upcoming,
        )

    def fetch_data(self) -> None:
        """Fetch game scores (and optionally today's TV broadcasts) from the provider."""
        if self.provider is None:
            self.data = []
            return
        self.data = self.provider.get_game_scores(self.date)
        if self.include_upcoming_schedule and not self._upcoming_games_explicit:
            self.upcoming_games = self._fetch_upcoming_schedule()

    def has_content(self) -> bool:
        """Return True if either yesterday's game scores or today's TV broadcasts exist."""
        if self.data is None:
            self.fetch_data()
        return bool(self.data or self.upcoming_games)

    def render(self) -> List[Any]:
        """Render the game scores component."""
        if self.data is None:
            self.fetch_data()

        if not self.data and not self.upcoming_games:
            return []

        elements: List[Any] = []

        if self.data:
            # Organize games into three columns
            scores_left: List[Any] = []
            scores_center: List[Any] = []
            scores_right: List[Any] = []

            for i, game in enumerate(self.data):
                if game.get("away_score") is not None and game.get("home_score") is not None:
                    series_status: Optional[Dict[str, Any]] = game.get("series_status")

                    if series_status:
                        badge_row, badge_text = _determine_series_badge(
                            away_abbrev=game.get("away_abbrev", ""),
                            home_abbrev=game.get("home_abbrev", ""),
                            away_score=game["away_score"],
                            home_score=game["home_score"],
                            series_status=series_status,
                        )
                        away_badge = badge_text if badge_row == "away" else ""
                        home_badge = badge_text if badge_row == "home" else ""
                        table_data: List[Any] = [
                            [game["away_team"], str(game["away_score"]), away_badge],
                            [f"@{game['home_team']}", str(game["home_score"]), home_badge],
                        ]
                        col_widths = [75, 20, 55]
                    else:
                        table_data = [
                            [game["away_team"], str(game["away_score"])],
                            [f"@{game['home_team']}", str(game["home_score"])],
                        ]
                        col_widths = [130, 25]
                    table_style = TableStyle(
                        [
                            ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                            ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                            ("FONTSIZE", (0, 0), (-1, -1), 10),
                            ("LEFTPADDING", (0, 0), (0, -1), 0),
                            ("RIGHTPADDING", (0, 0), (0, -1), 0),
                        ]
                    )
                    game_table = Table(table_data, colWidths=col_widths)
                    game_table.setStyle(table_style)

                    if i % 3 == 0:
                        scores_left.append(game_table)
                        scores_left.append(Spacer(1, 10))
                    elif i % 3 == 1:
                        scores_center.append(game_table)
                        scores_center.append(Spacer(1, 10))
                    else:
                        scores_right.append(game_table)
                        scores_right.append(Spacer(1, 10))

            available_width = 540
            col_width = available_width / 3

            scores_table = Table(
                [[scores_left, scores_center, scores_right]],
                colWidths=[col_width, col_width, col_width],
                hAlign="LEFT",
            )

            elements.append(scores_table)

        if self.upcoming_games:
            if self.data:
                elements.append(Spacer(1, 6))
            if len(self.upcoming_games) == 1:
                note_style = ParagraphStyle(
                    name="UpcomingGameNote",
                    parent=self.styles["Normal"],
                    fontName="Helvetica-Bold",
                    fontSize=9,
                    textColor=colors.HexColor("#1a1a1a"),
                    alignment=TA_CENTER,
                )
                clean_ug = escape_reportlab_schedule_line(
                    self.upcoming_games[0].replace("<b>", "").replace("</b>", "")
                )
                elements.append(Paragraph(f"Tonight: {clean_ug}", note_style))
            else:
                heading_style = ParagraphStyle(
                    name="UpcomingBroadcastHeading",
                    parent=self.styles["Normal"],
                    fontName="Helvetica-Bold",
                    fontSize=10,
                    textColor=colors.HexColor("#1a1a1a"),
                    alignment=TA_CENTER,
                    spaceAfter=4,
                )
                item_font_size = 8.5 if len(self.upcoming_games) > 6 else 9
                item_leading = 10.5 if len(self.upcoming_games) > 6 else 11.5
                item_style = ParagraphStyle(
                    name="UpcomingBroadcastItem",
                    parent=self.styles["Normal"],
                    fontName="Helvetica",
                    fontSize=item_font_size,
                    leading=item_leading,
                    textColor=colors.HexColor("#1a1a1a"),
                    spaceAfter=2,
                )
                elements.append(
                    Paragraph(escape_reportlab_schedule_line(self.upcoming_schedule_title), heading_style)
                )
                safe_games = [escape_reportlab_schedule_line(ug) for ug in self.upcoming_games]
                if len(safe_games) >= 4:
                    mid = (len(safe_games) + 1) // 2
                    left_col = [Paragraph(ug, item_style) for ug in safe_games[:mid]]
                    right_col = [Paragraph(ug, item_style) for ug in safe_games[mid:]]
                    tbl = Table([[left_col, right_col]], colWidths=[270, 270], hAlign="LEFT")
                    tbl.setStyle(
                        TableStyle(
                            [
                                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("LEFTPADDING", (0, 0), (0, -1), 0),
                                ("RIGHTPADDING", (0, 0), (0, -1), 8),
                                ("LEFTPADDING", (1, 0), (1, -1), 8),
                                ("RIGHTPADDING", (1, 0), (1, -1), 0),
                                ("TOPPADDING", (0, 0), (-1, -1), 0),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                            ]
                        )
                    )
                    elements.append(tbl)
                else:
                    centered_item = ParagraphStyle(
                        name="UpcomingBroadcastItemCentered",
                        parent=item_style,
                        alignment=TA_CENTER,
                    )
                    for ug in safe_games:
                        elements.append(Paragraph(ug, centered_item))

        return elements

    def render_markdown(self) -> str:
        """Render all game scores (and any upcoming TV broadcasts) into Markdown."""
        if self.data is None:
            self.fetch_data()

        if not self.data and not self.upcoming_games:
            return "No games scheduled."

        lines: List[str] = []
        if self.data:
            lines.extend([
                "| Away | Score | Home | Score | Status |",
                "| :--- | :---: | :--- | :---: | :--- |",
            ])
            for g in self.data:
                away = g.get("away_team", "")
                away_score = g.get("away_score", "-")
                home = g.get("home_team", "")
                home_score = g.get("home_score", "-")
                status = g.get("status", "Final")
                lines.append(f"| {away} | {away_score} | {home} | {home_score} | {status} |")

        if self.upcoming_games:
            if len(self.upcoming_games) == 1:
                clean_single = html.unescape(
                    self.upcoming_games[0].replace("<b>", "**").replace("</b>", "**")
                )
                prefix = "\n" if lines else ""
                lines.append(f"{prefix}**Tonight:** {clean_single}")
            else:
                if lines:
                    lines.append("")
                lines.append(f"### {self.upcoming_schedule_title}\n")
                for ug in self.upcoming_games:
                    clean_ug = html.unescape(ug.replace("<b>", "**").replace("</b>", "**"))
                    lines.append(f"- {clean_ug}")

        return "\n".join(lines)
