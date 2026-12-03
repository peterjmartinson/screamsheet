"""MLS TV broadcast schedule component."""
from __future__ import annotations

from datetime import datetime
from typing import Any, List, Optional, Tuple

from ...base import DataProvider
from ...providers.mls_provider import MLSDataProvider
from ..registry import ComponentRegistry
from .base import TVScheduleComponent


@ComponentRegistry.register("mls_tv_schedule")
class MLSTVScheduleComponent(TVScheduleComponent):
    """Self-contained MLS TV broadcast schedule component."""

    component_type = "mls_tv_schedule"
    default_include_all_games = False

    def __init__(
        self,
        title: str = "Today's MLS Broadcasts",
        provider: Optional[DataProvider] = None,
        date: Optional[datetime] = None,
        display_date: Optional[datetime] = None,
        favorite_teams: Optional[List[Tuple[int, str]]] = None,
        schedule_items: Optional[List[str]] = None,
        include_all_games: Optional[bool] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            title=title,
            provider=provider,
            date=date,
            display_date=display_date,
            favorite_teams=favorite_teams,
            schedule_items=schedule_items,
            include_all_games=include_all_games,
            **kwargs,
        )

    def create_default_provider(self) -> DataProvider:
        return MLSDataProvider()
