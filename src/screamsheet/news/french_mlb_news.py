"""French MLB News screamsheet — levelled French articles with back-page lexicon."""
import os
from datetime import datetime
from typing import List, Optional

from .base_news import NewsScreamsheet
from ..base import Section
from ..components.news import FrenchMLBArticlesComponent, FrenchMLBLexiconComponent
from ..providers.french_mlb_content_provider import FrenchMLBContentProvider
from ..providers.french_mlb_scraper_provider import FrenchMLBScraperProvider


class FrenchMLBNewsScreamsheet(NewsScreamsheet):
    """Two-page screamsheet for French-language MLB news."""

    def __init__(
        self,
        output_filename: str,
        favorite_teams: Optional[List[str]] = None,
        grok_api_key: Optional[str] = None,
        date: Optional[datetime] = None,
        title: Optional[str] = None,
    ) -> None:
        super().__init__(
            news_source="RDS \u00b7 TVA Sports",
            output_filename=output_filename,
            include_weather=False,
            date=date,
            title=title,
        )
        self.favorite_teams: List[str] = favorite_teams or []
        self._grok_api_key = grok_api_key or os.getenv("GROK_API_KEY")

    def get_title(self) -> str:
        return "MLB en Fran\u00e7ais"

    def build_sections(self) -> List[Section]:
        """Scrape articles, generate LLM content, build front + back sections."""
        from .novelty import NoUnseenNewsError, get_active_news_session

        scraper = FrenchMLBScraperProvider(favorite_teams=self.favorite_teams)
        articles = scraper.get_articles()
        session = get_active_news_session()
        if not articles and session is not None and session.is_active:
            raise NoUnseenNewsError(
                f"Screamsheet '{self.get_title()}' has no content to display (no unseen or updated news articles available)"
            )

        content_provider = FrenchMLBContentProvider(grok_api_key=self._grok_api_key)
        content = content_provider.generate(articles)
        if session is not None and session.is_active:
            rendered_text = f"{content.lane_a or ''}\n\n{content.lane_b or ''}".strip()
            for art in articles:
                session.mark_rendered(art, rendered_summary=rendered_text, category="mlb")

        front = FrenchMLBArticlesComponent(title="MLB en Fran\u00e7ais", content=content)
        back = FrenchMLBLexiconComponent(title="Le Lexique", content=content)

        return [front, back]
