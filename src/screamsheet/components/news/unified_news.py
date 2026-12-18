"""Unified News component capable of cherry-picking any news sources from the central catalog."""
from __future__ import annotations

from datetime import datetime
from typing import Any, List, Optional, Union

from ...base import DataProvider
from ...providers.news_sources import UnifiedNewsProvider
from ..registry import ComponentRegistry
from .base import NewsStoryComponent


@ComponentRegistry.register("news")
@ComponentRegistry.register("unified_news")
class UnifiedNewsComponent(NewsStoryComponent):
    """Self-contained unified news component supporting arbitrary ``sources`` from :data:`NEWS_SOURCE_CATALOG`."""

    component_type = "unified_news"

    def __init__(
        self,
        title: str = "Latest News",
        provider: Optional[DataProvider] = None,
        favorite_teams: Optional[List[str]] = None,
        topics: Optional[List[str]] = None,
        max_articles: int = 4,
        start_index: int = 0,
        date: Optional[datetime] = None,
        sources: Optional[List[Any]] = None,
        sport: str = "mlb",
        category: Optional[str] = None,
        default_sheet: Optional[str] = None,
        reading_level: Optional[Union[str, int]] = None,
        extra_instructions: Optional[Union[str, List[str]]] = None,
        kid_safe: Optional[bool] = None,
        exclude_keywords: Optional[List[str]] = None,
        **kwargs: Any,
    ) -> None:
        raw_topics = topics if topics is not None else kwargs.pop("keywords", None)
        if isinstance(raw_topics, str):
            parsed_topics = [raw_topics]
        else:
            parsed_topics = list(raw_topics) if raw_topics else []

        raw_level = reading_level if reading_level is not None else kwargs.pop("grade_level", None)

        self.favorite_teams: List[str] = list(favorite_teams) if favorite_teams else []
        self.topics: List[str] = parsed_topics
        self._initial_max_articles = max_articles if max_articles is not None else 4
        self.sources = list(sources) if sources else None
        self.category = (category or sport or "mlb").strip().lower()
        self.sport = (
            sport
            if (category is None or sport != "mlb")
            else (self.category if self.category not in ("world", "science", "political") else "mlb")
        )
        if default_sheet:
            self.default_sheet = default_sheet
        elif self.category in ("soccer", "world", "science"):
            self.default_sheet = f"{self.category}_news"
        else:
            self.default_sheet = "mlb_news"

        self.kid_safe: bool = bool(kid_safe) if kid_safe is not None else (raw_level is not None)
        self.exclude_keywords: List[str] = (
            [str(x) for x in exclude_keywords if str(x).strip()]
            if exclude_keywords
            else []
        )

        super().__init__(
            title=title,
            provider=provider,
            max_articles=self._initial_max_articles,
            start_index=start_index,
            date=date,
            favorite_teams=self.favorite_teams,
            reading_level=raw_level,
            extra_instructions=extra_instructions,
            **kwargs,
        )

    def create_default_provider(self) -> DataProvider:
        return UnifiedNewsProvider(
            favorite_teams=self.favorite_teams,
            topics=self.topics,
            max_articles=max(self._initial_max_articles, 8),
            sources=self.sources,
            sport=self.sport,
            category=self.category,
            default_sheet=self.default_sheet,
            kid_safe=self.kid_safe,
            exclude_keywords=self.exclude_keywords,
        )


@ComponentRegistry.register("soccer_news")
class SoccerNewsComponent(UnifiedNewsComponent):
    """International Football / Soccer news component."""

    component_type = "soccer_news"

    def __init__(self, title: str = "World Football News", **kwargs: Any) -> None:
        kwargs.setdefault("category", "soccer")
        kwargs.setdefault("sport", "soccer")
        super().__init__(title=title, **kwargs)


@ComponentRegistry.register("world_news")
class WorldNewsComponent(UnifiedNewsComponent):
    """World & major national headlines component."""

    component_type = "world_news"

    def __init__(self, title: str = "Big Story in the World", **kwargs: Any) -> None:
        kwargs.setdefault("category", "world")
        super().__init__(title=title, **kwargs)


@ComponentRegistry.register("science_news")
class ScienceNewsComponent(UnifiedNewsComponent):
    """Science, space, technology & discovery news component."""

    component_type = "science_news"

    def __init__(self, title: str = "Science, Space & Discovery", **kwargs: Any) -> None:
        kwargs.setdefault("category", "science")
        super().__init__(title=title, **kwargs)
