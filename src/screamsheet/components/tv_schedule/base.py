"""Extensible base TVScheduleComponent and shared schedule formatting helpers."""
from __future__ import annotations

from datetime import datetime, timedelta
import html
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

from ...base import DataProvider
from ..base import ComponentLayoutSpec, ScreamsheetComponent


def _normalize_favorites(
    favorite_teams: Optional[Iterable[Any]],
) -> Tuple[set[int], List[str]]:
    """Extract (fav_ids, fav_names_lower) from tuples, TeamEntry objects, or strings."""
    fav_ids: set[int] = set()
    fav_names: List[str] = []
    if not favorite_teams:
        return fav_ids, fav_names
    for item in favorite_teams:
        if isinstance(item, tuple) and len(item) == 2:
            try:
                tid = int(item[0])
                if tid > 0:
                    fav_ids.add(tid)
            except (TypeError, ValueError):
                pass
            name = str(item[1] or "").strip().lower()
            if name:
                fav_names.append(name)
        elif hasattr(item, "id") and hasattr(item, "name"):
            try:
                tid = int(item.id)
                if tid > 0:
                    fav_ids.add(tid)
            except (TypeError, ValueError):
                pass
            name = str(item.name or "").strip().lower()
            if name:
                fav_names.append(name)
        elif isinstance(item, dict):
            if "id" in item:
                try:
                    tid = int(item["id"])
                    if tid > 0:
                        fav_ids.add(tid)
                except (TypeError, ValueError):
                    pass
            name = str(item.get("name") or "").strip().lower()
            if name:
                fav_names.append(name)
        else:
            name = str(item or "").strip().lower()
            if name:
                fav_names.append(name)
    return fav_ids, fav_names


_BARE_AMP_RE = re.compile(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)")


def escape_reportlab_schedule_line(text: Any) -> str:
    """Escape bare ampersands so ReportLab's mini-XML Paragraph parser does not choke."""
    return _BARE_AMP_RE.sub("&amp;", str(text or ""))


def _name_fragment_matches(fav_lower: str, team_lower: str) -> bool:
    """Match a favorite team string against a full team name on word/token boundaries."""
    if fav_lower == team_lower:
        return True
    pattern = rf"(?:^|[^a-z0-9]){re.escape(fav_lower)}(?:$|[^a-z0-9])"
    if re.search(pattern, team_lower):
        return True
    if len(team_lower) >= 4:
        rev_pattern = rf"(?:^|[^a-z0-9]){re.escape(team_lower)}(?:$|[^a-z0-9])"
        if re.search(rev_pattern, fav_lower):
            return True
    return False


def _matches_favorite(
    team_id: Any,
    team_name: Any,
    fav_ids: set[int],
    fav_names: List[str],
) -> bool:
    """Return True if a team matches any configured favorite by ID or token-bounded name."""
    if team_id is not None and fav_ids:
        try:
            if int(team_id) in fav_ids:
                return True
        except (TypeError, ValueError):
            pass
    t_lower = str(team_name or "").strip().lower()
    if t_lower and fav_names:
        return any(_name_fragment_matches(f, t_lower) for f in fav_names)
    return False


def _dedupe_preserve_order(items: Iterable[str]) -> List[str]:
    out: List[str] = []
    for item in items:
        s = str(item or "").strip()
        if s and s not in out:
            out.append(s)
    return out


def _format_single_game_line(
    g: Dict[str, Any],
    *,
    away_fav: bool,
    home_fav: bool,
    is_national: bool,
    include_all_games: bool,
) -> str:
    """Format one schedule dict into a display string with local/national broadcast prioritization."""
    is_fav = away_fav or home_fav
    has_structured_meta = (
        "national_broadcasts" in g or "local_broadcasts" in g or "is_national" in g
    )

    if not has_structured_meta:
        line = str(g.get("schedule_line", "") or "")
        if not line:
            away = g.get("away_team", "")
            home = g.get("home_team", "")
            time_et = g.get("time_et", "")
            b_str = g.get("broadcast", "")
            if time_et and b_str:
                line = f"{away} @ {home}: {time_et} ({b_str})"
            elif time_et:
                line = f"{away} @ {home}: {time_et}"
            elif b_str:
                line = f"{away} @ {home} ({b_str})"
            else:
                line = f"{away} @ {home}"
    else:
        away = str(g.get("away_team", ""))
        home = str(g.get("home_team", ""))
        time_et = str(g.get("time_et", ""))
        nat_list = [str(x) for x in (g.get("national_broadcasts") or []) if x]
        local_map = g.get("local_broadcasts") if isinstance(g.get("local_broadcasts"), dict) else {}
        local_home = [str(x) for x in (local_map.get("home") or []) if x]
        local_away = [str(x) for x in (local_map.get("away") or []) if x]
        all_broadcasts = [str(x) for x in (g.get("broadcasts") or []) if x]
        fallback_b_str = str(g.get("broadcast", "") or "")

        chosen: List[str] = []
        if is_fav:
            # Show the favorite team's local broadcast first, plus any national TV channel
            if home_fav:
                chosen.extend(local_home)
            if away_fav:
                chosen.extend(local_away)
            chosen.extend(nat_list)
            if not chosen:
                chosen.extend(all_broadcasts)
        elif is_national and nat_list and not include_all_games:
            # Non-favorite nationally televised game: keep concise with national channels only
            chosen.extend(nat_list)
        else:
            chosen.extend(all_broadcasts)

        chosen = _dedupe_preserve_order(chosen)
        b_str = ", ".join(chosen) if chosen else fallback_b_str

        if time_et and b_str:
            line = f"{away} @ {home}: {time_et} ({b_str})"
        elif time_et:
            line = f"{away} @ {home}: {time_et}"
        elif b_str:
            line = f"{away} @ {home} ({b_str})"
        else:
            line = f"{away} @ {home}"

    line = escape_reportlab_schedule_line(line)
    if is_fav and not line.startswith("<b>"):
        line = f"<b>{line}</b>"
    return line


def filter_and_format_schedule(
    raw_games: List[Dict[str, Any]],
    favorite_teams: Optional[Iterable[Any]] = None,
    include_all_games: bool = False,
    include_national: bool = True,
    max_games: Optional[int] = None,
) -> List[str]:
    """Filter scheduled games and format them into display strings.

    Default behavior (``include_all_games=False``):
      - Always includes games involving any team in ``favorite_teams``, showing that
        team's local RSN/OTA channel (plus any national TV channel) and bolding the line.
      - Also includes nationally televised games (when ``include_national=True``), showing
        their national TV network(s).
      - Favorite-team games are placed first (in chronological order), followed by
        other national/included games (in chronological order).
      - If no ``favorite_teams`` are configured and no games are marked national, falls
        back to showing all scheduled games so the component is not unexpectedly empty.
    """
    if not raw_games:
        return []

    fav_ids, fav_names = _normalize_favorites(favorite_teams)
    has_favorites = bool(fav_ids or fav_names)

    fav_lines: List[str] = []
    other_lines: List[str] = []

    for g in raw_games:
        if not isinstance(g, dict):
            continue
        away_fav = _matches_favorite(g.get("away_team_id"), g.get("away_team"), fav_ids, fav_names)
        home_fav = _matches_favorite(g.get("home_team_id"), g.get("home_team"), fav_ids, fav_names)
        is_fav = away_fav or home_fav

        if "is_national" in g:
            is_national = bool(g["is_national"])
        else:
            is_national = bool(g.get("broadcast") or g.get("broadcasts"))

        if not include_all_games and not is_fav and not (include_national and is_national):
            continue

        line = _format_single_game_line(
            g,
            away_fav=away_fav,
            home_fav=home_fav,
            is_national=is_national,
            include_all_games=include_all_games,
        )
        if is_fav:
            fav_lines.append(line)
        else:
            other_lines.append(line)

    result = fav_lines + other_lines

    # Graceful fallback when no favorites were configured and no national broadcasts matched
    if not result and not include_all_games and not has_favorites:
        for g in raw_games:
            if not isinstance(g, dict):
                continue
            result.append(
                _format_single_game_line(
                    g,
                    away_fav=False,
                    home_fav=False,
                    is_national=False,
                    include_all_games=True,
                )
            )

    if max_games is not None and max_games > 0:
        result = result[:max_games]
    return result


class TVScheduleComponent(ScreamsheetComponent):
    """Base component for displaying upcoming broadcast TV schedules.

    Sport subclasses (NFL, MLB, NHL, NBA, MLS) override `create_default_provider()`
    and default options as needed.
    """

    layout_spec = ComponentLayoutSpec(
        weight=0.25,
        full_page_only=False,
        max_on_front_page=None,
        max_per_page=None,
        component_family="tv_schedule",
        renders_own_header=True,
    )

    default_include_all_games: bool = False

    def __init__(
        self,
        title: str = "Today's Broadcasts",
        provider: Optional[DataProvider] = None,
        date: Optional[datetime] = None,
        display_date: Optional[datetime] = None,
        favorite_teams: Optional[List[Tuple[int, str]]] = None,
        schedule_items: Optional[List[str]] = None,
        include_all_games: Optional[bool] = None,
        include_national: bool = True,
        max_games: Optional[int] = None,
        **kwargs: Any,
    ) -> None:
        if include_all_games is None:
            if "show_all_games" in kwargs:
                include_all_games = bool(kwargs.pop("show_all_games"))
            else:
                include_all_games = self.default_include_all_games
        else:
            kwargs.pop("show_all_games", None)

        super().__init__(
            title=title,
            provider=provider,
            date=date,
            display_date=display_date,
            favorite_teams=favorite_teams,
            schedule_items=schedule_items,
            **kwargs,
        )
        self.display_date = display_date
        self.favorite_teams: List[Any] = list(favorite_teams) if favorite_teams else []
        self.schedule_items: Optional[List[str]] = list(schedule_items) if schedule_items is not None else None
        self.include_all_games: bool = bool(include_all_games)
        self.include_national: bool = bool(include_national)
        self.max_games: Optional[int] = int(max_games) if max_games is not None else None
        self.styles = getSampleStyleSheet()
        self.heading_style = ParagraphStyle(
            name="TVScheduleHeading",
            parent=self.styles["h4"],
            fontName="Helvetica-Bold",
            fontSize=12,
            spaceAfter=6,
        )

    def _get_target_schedule_date(self) -> datetime:
        """Return the publication/target date for broadcast schedule lookup."""
        if self.display_date is not None:
            return self.display_date
        return self.date + timedelta(days=1)

    def fetch_schedule_entries(self, target_date: datetime) -> List[Dict[str, Any]]:
        """Fetch raw schedule dicts from the provider for `target_date`."""
        if self.provider is not None and hasattr(self.provider, "get_day_schedule"):
            return self.provider.get_day_schedule(target_date)
        return []

    def _format_schedule_lines(self, raw_games: List[Dict[str, Any]]) -> List[str]:
        """Filter and format raw schedule entries into display strings, bolding favorite teams."""
        return filter_and_format_schedule(
            raw_games,
            favorite_teams=self.favorite_teams,
            include_all_games=self.include_all_games,
            include_national=self.include_national,
            max_games=self.max_games,
        )

    def _maybe_singularize_title(self) -> None:
        if len(self.data or []) != 1:
            return
        if self.title == "Today's Broadcasts":
            self.title = "Tonight's Broadcast"
        elif self.title.startswith("Today's ") and self.title.endswith(" Broadcasts"):
            sport_part = self.title[len("Today's ") : -len(" Broadcasts")]
            self.title = f"Tonight's {sport_part} Broadcast"

    def fetch_data(self) -> None:
        """Fetch and format broadcast schedule lines."""
        if self.schedule_items is not None:
            self.data = list(self.schedule_items)
            self._maybe_singularize_title()
            return
        target_date = self._get_target_schedule_date()
        raw_games = self.fetch_schedule_entries(target_date)
        self.data = self._format_schedule_lines(raw_games)
        self._maybe_singularize_title()

    def render(
        self,
        styles: Optional[Any] = None,
        max_width: Optional[float] = None,
    ) -> List[Any]:
        """Render the TV broadcast schedule into ReportLab flowables."""
        if self.data is None:
            self.fetch_data()

        if not self.data:
            return []

        elements: List[Any] = [
            Paragraph(f"<b>{escape_reportlab_schedule_line(self.title)}</b>", self.heading_style),
        ]
        item_font_size = 8.5 if len(self.data) > 6 else 9.5
        item_leading = 11 if len(self.data) > 6 else 13
        item_style = ParagraphStyle(
            name="ScheduleItemText",
            parent=self.styles["Normal"],
            fontName="Helvetica",
            fontSize=item_font_size,
            leading=item_leading,
            spaceAfter=2,
        )

        safe_items = [escape_reportlab_schedule_line(item) for item in self.data]

        # Use a clean 2-column table when there are many broadcasts on a full-width row
        use_two_cols = len(safe_items) > 5 and (max_width is None or max_width >= 440)
        if use_two_cols:
            mid = (len(safe_items) + 1) // 2
            left_col = [Paragraph(item, item_style) for item in safe_items[:mid]]
            right_col = [Paragraph(item, item_style) for item in safe_items[mid:]]
            col_w = (max_width or 540) / 2.0
            tbl = Table([[left_col, right_col]], colWidths=[col_w, col_w], hAlign="LEFT")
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
            for item in safe_items:
                elements.append(Paragraph(item, item_style))

        elements.append(Spacer(1, 8))
        return elements

    def render_markdown(self) -> str:
        """Render the TV broadcast schedule in Markdown."""
        if self.data is None:
            self.fetch_data()

        if not self.data:
            return ""

        sched_lines = [f"### {self.title}\n"]
        for item in self.data:
            clean_item = html.unescape(item.replace("<b>", "**").replace("</b>", "**"))
            sched_lines.append(f"- {clean_item}")
        return "\n".join(sched_lines)
