"""Base NewsStoryComponent with screamsheet-level deduplication and 2-column page overflow."""
from __future__ import annotations

import html
import logging
import os
import re
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Set, Union

from dotenv import load_dotenv
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

from ...base import DataProvider
from ..base import ComponentLayoutSpec, ScreamsheetComponent

load_dotenv()

logger = logging.getLogger(__name__)


def _extract_story_keys(article_or_entry: Dict[str, Any]) -> Set[str]:
    """Extract canonical deduplication keys (URL, ID, normalized title) for an article."""
    entry = article_or_entry.get("entry", article_or_entry)
    keys: Set[str] = set()
    for field in ("id", "link"):
        val = str(entry.get(field) or article_or_entry.get(field) or "").strip()
        if val:
            keys.add(f"url:{val.lower()}")
    title = str(entry.get("title") or article_or_entry.get("title") or "").strip()
    if title:
        norm_title = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
        if norm_title:
            keys.add(f"title:{norm_title}")
    return keys


class _NewsPageUnitComponent(ScreamsheetComponent):
    """Internal page-packing unit representing up to 2 articles (left half + right half) on a single page."""

    def __init__(
        self,
        parent: "NewsStoryComponent",
        articles_chunk: List[Dict[str, Any]],
        schedule_items: Optional[List[str]] = None,
        schedule_title: str = "Today's Broadcasts",
        title: str = "",
    ) -> None:
        is_single_col = len(articles_chunk) == 1 and not schedule_items
        weight = 0.42 if len(articles_chunk) >= 2 else 0.35
        force_back = (
            getattr(parent, "page_slot", "front") == "back"
            or bool(getattr(parent, "new_page", False))
        )
        spec = ComponentLayoutSpec(
            weight=weight,
            columns=1 if is_single_col else 2,
            component_family="news",
            max_on_front_page=0 if force_back else (2 if is_single_col else 1),
            max_per_page=2 if is_single_col else 1,
            renders_own_header=False,
            preferred_top_divider=True,
        )
        super().__init__(
            title=title,
            provider=parent.provider,
            date=parent.date,
            page_slot=getattr(parent, "page_slot", "front"),
            layout_spec=spec,
        )
        self.parent = parent
        self.data = list(articles_chunk)
        self.schedule_items = list(schedule_items) if schedule_items else []
        self.schedule_title = schedule_title

    def fetch_data(self) -> None:
        pass

    def has_content(self) -> bool:
        return bool(self.data or self.schedule_items)

    def render(
        self,
        styles: Optional[Any] = None,
        max_width: Optional[float] = None,
    ) -> List[Any]:
        if max_width is not None and max_width <= 280 and self.layout_spec.columns == 1:
            return self.parent._render_articles_single_column(
                self.data,
                schedule_items=self.schedule_items,
                schedule_title=self.schedule_title,
            )
        return self.parent._render_articles_two_column(
            self.data,
            schedule_items=self.schedule_items,
            schedule_title=self.schedule_title,
        )

    def render_markdown(self) -> str:
        return self.parent._render_articles_markdown(
            self.data,
            schedule_items=self.schedule_items,
            schedule_title=self.schedule_title,
        )


class NewsStoryComponent(ScreamsheetComponent):
    """Base component for displaying summarized news articles.

    Features:
      - Default ``max_articles = 4``.
      - Screamsheet-level deduplication via ``seen_story_keys`` so no story is
        ever repeated across components or pages within the same screamsheet.
      - Sequential 2-column page overflow via :meth:`expand_page_units`:
        Article 1 -> Left column (Page N), Article 2 -> Right column (Page N),
        Article 3 -> Left column (Page N+1), Article 4 -> Right column (Page N+1), etc.
    """

    layout_spec = ComponentLayoutSpec(
        weight=0.65,
        component_family="news",
        max_on_front_page=1,
        max_per_page=1,
        renders_own_header=False,
        preferred_top_divider=True,
    )

    def __init__(
        self,
        title: str = "Top Stories",
        provider: Optional[DataProvider] = None,
        max_articles: int = 4,
        start_index: int = 0,
        summarizer_class: Any = None,
        schedule_items: Optional[List[str]] = None,
        schedule_title: str = "Today's Broadcasts",
        schedule_provider: Optional[DataProvider] = None,
        schedule_date: Optional[datetime] = None,
        schedule_favorite_teams: Optional[List[Any]] = None,
        schedule_include_all: bool = False,
        seen_story_keys: Optional[Set[str]] = None,
        date: Optional[datetime] = None,
        reading_level: Optional[Union[str, int]] = None,
        extra_instructions: Optional[Union[str, List[str]]] = None,
        page_slot: str = "front",
        new_page: bool = False,
        **kwargs: Any,
    ) -> None:
        from ...llm.summarizers import KidNewsSummarizer, parse_reading_level_profile

        raw_level = reading_level if reading_level is not None else kwargs.pop("grade_level", None)
        self.reading_level: Optional[Union[str, int]] = raw_level
        self.reading_profile: Optional[Dict[str, Any]] = parse_reading_level_profile(raw_level)
        self.extra_instructions: Optional[Union[str, List[str]]] = extra_instructions
        self.new_page: bool = bool(new_page)

        self.max_articles = max_articles if max_articles is not None else 4
        self.start_index = start_index
        if summarizer_class is not None:
            self._summarizer_class = summarizer_class
        elif self.reading_profile is not None:
            self._summarizer_class = KidNewsSummarizer
        else:
            self._summarizer_class = None
        self.schedule_items = list(schedule_items) if schedule_items else []
        self.schedule_title = schedule_title
        self.schedule_provider = schedule_provider
        self.schedule_date = schedule_date
        self.schedule_favorite_teams = list(schedule_favorite_teams) if schedule_favorite_teams else []
        self.schedule_include_all = bool(schedule_include_all)
        self.seen_story_keys: Optional[Set[str]] = seen_story_keys
        super().__init__(
            title=title,
            provider=provider,
            date=date,
            page_slot=page_slot,
            max_articles=self.max_articles,
            start_index=start_index,
            **kwargs,
        )
        self.styles = getSampleStyleSheet()

        self.subtitle_style = ParagraphStyle(
            name="SectionSubtitle",
            parent=self.styles["h3"],
            fontName="Helvetica-Bold",
            fontSize=14,
            spaceAfter=12,
            alignment=TA_CENTER,
        )

        self.article_heading_style = ParagraphStyle(
            name="ArticleHeading",
            parent=self.styles["h4"],
            fontName="Helvetica-Bold",
            fontSize=12.5 if (self.reading_profile and (self.reading_profile.get("grade_num") or 99) <= 3) else 12,
            spaceAfter=6,
        )

        body_font_size = (
            float(self.reading_profile["font_size"])
            if self.reading_profile
            else 11.0
        )
        body_leading = (
            float(self.reading_profile["leading"])
            if self.reading_profile
            else 14.0
        )
        self.article_text_style = ParagraphStyle(
            name="ArticleText",
            parent=self.styles["Normal"],
            fontName="Helvetica",
            fontSize=body_font_size,
            leading=body_leading,
        )

    def bind_screamsheet_context(self, seen_story_keys: Set[str]) -> None:
        """Bind screamsheet-wide story deduplication state to this component."""
        self.seen_story_keys = seen_story_keys

    def _filter_and_Select_articles(self, articles: List[dict], limit: int) -> List[dict]:
        """Select up to ``limit`` articles starting at ``start_index``, skipping seen stories."""
        if self.seen_story_keys is None:
            return articles[self.start_index : self.start_index + limit]

        selected: List[dict] = []
        skipped_for_start = 0
        for article in articles:
            keys = _extract_story_keys(article)
            if keys and (keys & self.seen_story_keys):
                continue
            if skipped_for_start < self.start_index:
                skipped_for_start += 1
                continue
            selected.append(article)
            self.seen_story_keys.update(keys)
            if len(selected) >= limit:
                break
        return selected

    def _resolve_lazy_schedule(self) -> None:
        """Lazily fetch and format today's TV broadcast schedule when a schedule_provider is configured."""
        if (
            self.schedule_items
            or self.schedule_provider is None
            or not hasattr(self.schedule_provider, "get_day_schedule")
        ):
            return
        try:
            from ..tv_schedule.base import filter_and_format_schedule

            target_date = self.schedule_date or self.date
            raw_games = self.schedule_provider.get_day_schedule(target_date)
            favs = self.schedule_favorite_teams or getattr(self, "favorite_teams", None)
            self.schedule_items = filter_and_format_schedule(
                raw_games,
                favorite_teams=favs,
                include_all_games=self.schedule_include_all,
            )
            if len(self.schedule_items) == 1 and self.schedule_title == "Today's Broadcasts":
                self.schedule_title = "Tonight's Broadcast"
        except Exception as e:
            logger.warning("Failed to fetch broadcast schedule for '%s': %s", self.title, e)

    def _record_rendered_in_session(
        self,
        raw_articles: List[dict],
        rendered_articles: List[dict],
    ) -> None:
        """Stage actually-selected and rendered articles in the active SubscriberNewsSession."""
        from ...news.novelty import get_active_news_session

        session = get_active_news_session()
        if session is None or not session.is_active:
            return
        cat = str(
            getattr(self.provider, "category", None)
            or getattr(self, "category", None)
            or getattr(self.provider, "sport", None)
            or ""
        )
        for idx, raw_art in enumerate(raw_articles):
            rendered_sum = ""
            if idx < len(rendered_articles):
                rendered_sum = str(rendered_articles[idx].get("summary") or "")
            session.mark_rendered(
                raw_art,
                rendered_summary=rendered_sum,
                category=cat,
            )

    def fetch_data(self) -> None:
        """Fetch articles from the provider, deduplicate, and generate LLM summaries."""
        self._resolve_lazy_schedule()
        if self.provider is None:
            self.data = []
            return
        articles = self.provider.get_articles()

        try:
            articles = self.provider.sanitize_articles(articles)
        except Exception as e:
            logger.warning("Error during article sanitization: %s", e)

        limit = min(self.max_articles, 3) if self.schedule_items else self.max_articles
        articles_slice = self._filter_and_Select_articles(articles, limit)

        try:
            from ...llm.summary import NewsSummarizer

            summarizer_cls = self._summarizer_class or NewsSummarizer
            summarizer = summarizer_cls(
                gemini_api_key=os.getenv("GEMINI_API_KEY"),
                grok_api_key=os.getenv("GROK_API_KEY"),
            )

            summarized_slice = self._generate_summaries(articles_slice, summarizer)
            self.data = summarized_slice
            self._record_rendered_in_session(articles_slice, self.data)
            logger.info("Section '%s' fetched %d articles", self.title, len(self.data))
        except Exception as e:
            logger.error("Error generating article summaries: %s", e)
            try:
                fallback = []
                for article in articles_slice:
                    entry = article.get("entry", {})
                    title = entry.get("title", "Untitled")
                    summary_text = entry.get("summary", "") or entry.get("description", "") or ""
                    link = entry.get("link", "")

                    pub_date_str = None
                    try:
                        if entry.get("published_parsed"):
                            pub_date = datetime.fromtimestamp(time.mktime(entry["published_parsed"]))
                            pub_date_str = pub_date.strftime("%B %d, %Y")
                    except Exception:
                        pub_date_str = None

                    fallback.append(
                        {
                            "slot": article.get("slot", "Section"),
                            "id": entry.get("id", link),
                            "title": title,
                            "summary": (summary_text[:500] + "...") if summary_text else "",
                            "link": link,
                            "source": entry.get("source"),
                            "pub_date": pub_date_str,
                        }
                    )

                self.data = fallback
                self._record_rendered_in_session(articles_slice, self.data)
            except Exception:
                self.data = []

    def _generate_summaries(self, articles: List[dict], summarizer: Any) -> List[dict]:
        """Generate LLM summaries for articles."""
        summarized_articles = []
        has_llm = summarizer.llm_gemini is not None or summarizer.llm_grok is not None

        for article in articles:
            entry = article["entry"]
            title = entry.get("title", "Untitled")
            link = entry.get("link", "")
            summary_text = entry.get("summary", "")

            pub_date_str = None
            try:
                if entry.get("published_parsed"):
                    pub_date = datetime.fromtimestamp(time.mktime(entry["published_parsed"]))
                    pub_date_str = pub_date.strftime("%B %d, %Y")
            except Exception as e:
                logger.debug("Error parsing date for '%s': %s", title, e)

            if has_llm:
                try:
                    story_data = {
                        "id": entry.get("id", entry.get("link", "")),
                        "title": title,
                        "summary": summary_text,
                        "link": link,
                        "source": entry.get("source", ""),
                    }
                    if entry.get("sources"):
                        story_data["sources"] = entry["sources"]
                    if entry.get("reports"):
                        story_data["reports"] = entry["reports"]
                    if self.reading_profile is not None:
                        story_data["reading_level"] = self.reading_profile["reading_level"]
                    if self.extra_instructions:
                        story_data["extra_instructions"] = self.extra_instructions

                    _llm_choice = "gemini" if summarizer.llm_gemini is not None else "grok"
                    llm_summary = summarizer.generate_summary(
                        llm_choice=_llm_choice,
                        data=story_data,
                    )
                    display_title = title
                    summary_body = str(llm_summary or "").strip()
                    if self.reading_profile is not None and summary_body.upper().startswith("HEADLINE:"):
                        lines = summary_body.splitlines()
                        candidate_headline = lines[0].split(":", 1)[1].strip().strip('"').strip("*")
                        remainder = "\n".join(lines[1:]).strip()
                        if candidate_headline and remainder:
                            display_title = candidate_headline
                            summary_body = remainder

                    word_count = len(summary_body.split())
                    logger.info("Article '%s' summarized: %d words", display_title[:60], word_count)

                    summarized_articles.append(
                        {
                            "slot": article["slot"],
                            "id": story_data.get("id"),
                            "title": display_title,
                            "summary": summary_body,
                            "link": link,
                            "source": entry.get("source"),
                            "pub_date": pub_date_str,
                        }
                    )
                except Exception as e:
                    logger.warning("Error summarizing article '%s': %s", title[:60], e)
                    summarized_articles.append(
                        {
                            "slot": article["slot"],
                            "id": entry.get("id", link),
                            "title": title,
                            "summary": summary_text[:500] + "...",
                            "link": link,
                            "source": entry.get("source"),
                            "pub_date": pub_date_str,
                        }
                    )
            else:
                logger.warning("No LLM available for article '%s', using original summary", title[:60])
                summarized_articles.append(
                    {
                        "slot": article["slot"],
                        "id": entry.get("id", entry.get("link", "")),
                        "title": title,
                        "summary": summary_text[:500] + "...",
                        "link": link,
                        "source": entry.get("source"),
                        "pub_date": pub_date_str,
                    }
                )

        return summarized_articles

    def expand_page_units(self) -> List[ScreamsheetComponent]:
        """Split articles into 2-article (left half + right half) page units for overflow across pages."""
        if self.data is None:
            self.fetch_data()
        articles = self.data or []
        if not articles and not self.schedule_items:
            return []

        if len(articles) <= 2:
            return [
                _NewsPageUnitComponent(
                    parent=self,
                    articles_chunk=articles,
                    schedule_items=self.schedule_items,
                    schedule_title=self.schedule_title,
                    title=self.title,
                )
            ]

        units: List[ScreamsheetComponent] = []
        for idx in range(0, len(articles), 2):
            chunk = articles[idx : idx + 2]
            is_last_chunk = idx + 2 >= len(articles)
            chunk_title = self.title if idx == 0 else (f"{self.title} (Cont.)" if self.title else "")
            units.append(
                _NewsPageUnitComponent(
                    parent=self,
                    articles_chunk=chunk,
                    schedule_items=self.schedule_items if is_last_chunk else None,
                    schedule_title=self.schedule_title,
                    title=chunk_title,
                )
            )
        return units

    def _build_single_article_flowables(self, article: Dict[str, Any]) -> List[Any]:
        """Build flowables for a single news article."""
        summary_paragraphs = [p for p in article["summary"].split("\n\n") if p.strip()]
        article_elements: List[Any] = [
            Paragraph(f"<b>{article['title']}</b>", self.article_heading_style),
        ]

        byline_parts = []
        if article.get("source"):
            byline_parts.append(article["source"])
        if article.get("pub_date"):
            byline_parts.append(article["pub_date"])
        if byline_parts:
            date_style = ParagraphStyle(
                name="ArticleDate",
                parent=self.styles["Normal"],
                fontName="Helvetica-Oblique",
                fontSize=9,
                textColor="#666666",
                spaceAfter=6,
            )
            article_elements.append(Paragraph(" — ".join(byline_parts), date_style))

        for paragraph in summary_paragraphs:
            article_elements.append(Paragraph(paragraph, self.article_text_style))
            article_elements.append(Spacer(1, 6))

        article_elements.append(Spacer(1, 12))
        return article_elements

    def _render_articles_single_column(
        self,
        articles_to_render: List[Dict[str, Any]],
        schedule_items: Optional[List[str]] = None,
        schedule_title: str = "Today's Broadcasts",
    ) -> List[Any]:
        """Render articles into a single-column flowable list (for pairing with another column)."""
        flowables: List[Any] = []
        for article in articles_to_render:
            flowables.extend(self._build_single_article_flowables(article))
        return flowables

    def _render_articles_two_column(
        self,
        articles_to_render: List[Dict[str, Any]],
        schedule_items: Optional[List[str]] = None,
        schedule_title: str = "Today's Broadcasts",
    ) -> List[Any]:
        """Render a slice of articles in a 2-column (left half -> right half) layout."""
        if not articles_to_render and not schedule_items:
            return []

        elements = []
        left_column = []
        right_column = []

        for i, article in enumerate(articles_to_render):
            article_elements = self._build_single_article_flowables(article)
            if i % 2 == 0:
                left_column.extend(article_elements)
            else:
                right_column.extend(article_elements)

        if schedule_items:
            schedule_elements = [
                Paragraph(f"<b>{schedule_title}</b>", self.article_heading_style),
            ]
            item_font_size = 8.5 if len(schedule_items) > 6 else 9.5
            item_leading = 11 if len(schedule_items) > 6 else 13
            item_style = ParagraphStyle(
                name="ScheduleItemText",
                parent=self.styles["Normal"],
                fontName="Helvetica",
                fontSize=item_font_size,
                leading=item_leading,
                spaceAfter=2,
            )
            for item in schedule_items:
                safe_item = re.sub(
                    r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)",
                    "&amp;",
                    str(item),
                )
                schedule_elements.append(Paragraph(safe_item, item_style))

            if len(left_column) > len(right_column):
                right_column.extend(schedule_elements)
            else:
                left_column.extend(schedule_elements)

        news_table = Table(
            [[left_column, right_column]],
            colWidths=[270, 270],
        )

        news_style = TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (0, 0), 0),
                ("RIGHTPADDING", (1, 0), (1, 0), 0),
                ("RIGHTPADDING", (0, 0), (0, 0), 10),
            ]
        )
        news_table.setStyle(news_style)
        elements.append(news_table)
        return elements

    def has_content(self) -> bool:
        """Return True if either news articles or broadcast schedule items exist."""
        if self.data is None:
            self.fetch_data()
        return bool(self.data or self.schedule_items)

    def render(
        self,
        styles: Optional[Any] = None,
        max_width: Optional[float] = None,
    ) -> List[Any]:
        """Render the news articles component."""
        if self.data is None:
            self.fetch_data()

        if not self.data and not self.schedule_items:
            return []

        return self._render_articles_two_column(
            self.data,
            schedule_items=self.schedule_items,
            schedule_title=self.schedule_title,
        )

    def _render_articles_markdown(
        self,
        articles_to_render: List[Dict[str, Any]],
        schedule_items: Optional[List[str]] = None,
        schedule_title: str = "Today's Broadcasts",
    ) -> str:
        if not articles_to_render and not schedule_items:
            return ""

        lines = []
        for article in articles_to_render:
            title = article.get("title", "Untitled")
            summary = article.get("summary", "").strip()
            link = article.get("link", "")
            source = article.get("source")
            pub_date = article.get("pub_date")

            byline = []
            if source:
                byline.append(source)
            if pub_date:
                byline.append(pub_date)
            byline_str = f"_{' — '.join(byline)}_\n\n" if byline else ""

            link_str = f"\n\n[Source]({link})" if link else ""
            lines.append(f"### {title}\n\n{byline_str}{summary}{link_str}")

        if schedule_items:
            sched_lines = [f"### {schedule_title}\n"]
            for item in schedule_items:
                clean_item = html.unescape(item.replace("<b>", "**").replace("</b>", "**"))
                sched_lines.append(f"- {clean_item}")
            lines.append("\n".join(sched_lines))

        return "\n\n---\n\n".join(lines)

    def render_markdown(self) -> str:
        """Render news articles sequentially in single-column Markdown."""
        if self.data is None:
            self.fetch_data()

        if not self.data and not self.schedule_items:
            return ""

        return self._render_articles_markdown(
            self.data,
            schedule_items=self.schedule_items,
            schedule_title=self.schedule_title,
        )
