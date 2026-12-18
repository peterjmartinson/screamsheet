"""Base class for all news screamsheets."""
import logging
from abc import abstractmethod
from typing import List, Optional
from datetime import datetime

from reportlab.platypus import Paragraph, Spacer
from reportlab.lib.pagesizes import letter

from ..base import BaseScreamsheet, Section

logger = logging.getLogger(__name__)


class NewsScreamsheet(BaseScreamsheet):
    """
    Base class for all news screamsheets.
    
    News screamsheets have a common structure:
    1. Weather report (optional)
    2. News articles (number varies)
    
    Subclasses provide news-source-specific sections and configuration.
    """
    
    def __init__(
        self,
        news_source: str,
        output_filename: str,
        include_weather: bool = True,
        date: Optional[datetime] = None,
        title: Optional[str] = None,
    ):
        """
        Initialize the news screamsheet.
        
        Args:
            news_source: Name of the news source (e.g., "MLB Trade Rumors")
            output_filename: Path to save the PDF
            include_weather: Whether to include a weather report
            date: Target date (defaults to today)
            title: Optional custom title override for the screamsheet header
        """
        super().__init__(output_filename, date, title=title)
        self.news_source = news_source
        self.include_weather = include_weather
    
    def get_title(self) -> str:
        """Get the main title for this screamsheet."""
        # Extract league name from news source (e.g., "MLB Trade Rumors" -> "MLB")
        # For generic sources, use the first word or full source name
        words = self.news_source.split()
        league = words[0] if words else self.news_source
        return f"{league} Screamsheet"
    
    def get_subtitle(self) -> Optional[str]:
        """Get the news source as subtitle."""
        return self.news_source
    
    @abstractmethod
    def build_sections(self) -> List[Section]:
        """
        Build all sections for the news screamsheet.
        
        Subclasses should implement this to add weather and article sections.
        """
        pass

    def generate(self) -> str:
        """Generate the news screamsheet PDF, suppressing generation if zero news stories exist."""
        from ..components.news.base import NewsStoryComponent
        from ..components.news.french_mlb import FrenchMLBArticlesComponent
        from .novelty import NoUnseenNewsError

        self.sections = self.build_sections()

        news_story_sections = [
            sec for sec in self.sections if isinstance(sec, NewsStoryComponent)
        ]
        french_sections = [
            sec for sec in self.sections if isinstance(sec, FrenchMLBArticlesComponent)
        ]

        if news_story_sections:
            for sec in news_story_sections:
                if sec.data is None:
                    sec.fetch_data()
            if not any(bool(sec.data) for sec in news_story_sections):
                raise NoUnseenNewsError(
                    f"Screamsheet '{self.get_title()}' has no content to display "
                    "(no unseen or updated news articles available)"
                )
        elif french_sections:
            for f_sec in french_sections:
                if f_sec.data is None:
                    f_sec.fetch_data()
            if not any(
                bool(getattr(f_sec.data, "lane_a", "") or getattr(f_sec.data, "lane_b", ""))
                for f_sec in french_sections
            ):
                raise NoUnseenNewsError(
                    f"Screamsheet '{self.get_title()}' has no content to display "
                    "(no unseen or updated news articles available)"
                )

        return super().generate()

