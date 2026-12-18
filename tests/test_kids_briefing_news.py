"""Unit tests for customizable kid reading levels, soccer/world/science feeds, safety filters, and back-page layout."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

from screamsheet.components.briefing.comic import ComicComponent
from screamsheet.components.custom_screamsheet import CustomScreamsheet
from screamsheet.components.news import (
    ScienceNewsComponent,
    SoccerNewsComponent,
    WorldNewsComponent,
)
from screamsheet.components.weather import WeatherComponent
from screamsheet.llm.summarizers import KidNewsSummarizer, parse_reading_level_profile
from screamsheet.news.scoring import SportsNewsScorer, TopicNewsScorer, is_kid_unsafe_text
from screamsheet.order import build_custom_sheet_options_from_dict
from screamsheet.providers.news_sources import NEWS_SOURCE_CATALOG, resolve_news_sources
from screamsheet.runner import _build_component_from_spec


class TestReadingLevelCustomization:
    def test_parse_reading_level_profile_supports_grades_and_custom_labels(self) -> None:
        p2 = parse_reading_level_profile("2nd grade")
        assert p2 is not None
        assert p2["grade_num"] == 2
        assert p2["font_size"] == 12.5
        assert "90 to 130 words" in p2["target_words"]

        p_int = parse_reading_level_profile(3)
        assert p_int is not None
        assert p_int["reading_level"] == "3rd grade"
        assert p_int["grade_num"] == 3

        p7 = parse_reading_level_profile("7th grade")
        assert p7 is not None
        assert p7["grade_num"] == 7
        assert p7["font_size"] == 11.0
        assert "170 to 220 words" in p7["target_words"]

        p_hs = parse_reading_level_profile("high school")
        assert p_hs is not None
        assert p_hs["grade_num"] == 10

        assert parse_reading_level_profile(None) is None
        assert parse_reading_level_profile("   ") is None

    def test_kid_news_summarizer_prompt_and_cache_key_differ_by_reading_level(self) -> None:
        summarizer = KidNewsSummarizer()
        data_2nd = {
            "title": "Ronaldo scores header for Al-Nassr",
            "summary": "Cristiano Ronaldo scored a towering header in Riyadh.",
            "reading_level": "2nd grade",
            "extra_instructions": "Explain who Al-Nassr is.",
        }
        data_7th = {
            "title": "Ronaldo scores header for Al-Nassr",
            "summary": "Cristiano Ronaldo scored a towering header in Riyadh.",
            "reading_level": "7th grade",
        }

        prompt_2nd = summarizer._build_llm_prompt(data_2nd)
        prompt_7th = summarizer._build_llm_prompt(data_7th)

        assert "2nd grade" in prompt_2nd
        assert "90 to 130 words" in prompt_2nd
        assert "Explain who Al-Nassr is." in prompt_2nd

        assert "7th grade" in prompt_7th
        assert "170 to 220 words" in prompt_7th

        key_2nd = summarizer._compute_cache_key(data_2nd, prompt_2nd, "gemini", "gemini-2.5-flash")
        key_7th = summarizer._compute_cache_key(data_7th, prompt_7th, "gemini", "gemini-2.5-flash")
        assert key_2nd != key_7th

    def test_reading_level_component_extracts_rewritten_headline(self) -> None:
        today = datetime(2026, 12, 17, 8, 0)
        provider = MagicMock()
        provider.get_articles.return_value = [
            {
                "slot": "Section 1",
                "entry": {
                    "title": "Cristiano Ronaldo matches century-old feat as benchmark emerges",
                    "summary": "Ronaldo scored twice for Al-Nassr.",
                    "link": "https://example.com/ronaldo",
                    "source": "ESPN FC",
                },
            }
        ]
        provider.sanitize_articles.side_effect = lambda x: x

        fake_summarizer = MagicMock()
        fake_summarizer.llm_gemini = MagicMock()
        fake_summarizer.llm_grok = None
        fake_summarizer.generate_summary.return_value = (
            "HEADLINE: Cristiano Ronaldo Scores Two Big Goals for Al-Nassr!\n\n"
            "Cristiano Ronaldo scored two great goals in Saudi Arabia."
        )

        comp = SoccerNewsComponent(
            provider=provider,
            max_articles=1,
            reading_level="2nd grade",
            summarizer_class=lambda **kw: fake_summarizer,
            date=today,
        )
        comp.fetch_data()
        assert len(comp.data) == 1
        assert comp.data[0]["title"] == "Cristiano Ronaldo Scores Two Big Goals for Al-Nassr!"
        assert comp.data[0]["summary"] == "Cristiano Ronaldo scored two great goals in Saudi Arabia."


class TestKidSafetyAndTopicScoring:
    def test_kid_unsafe_filter_blocks_inappropriate_topics_without_false_positives(self) -> None:
        # Unsafe topics caught
        assert is_kid_unsafe_text("New Epstein files bill becomes law")
        assert is_kid_unsafe_text("Ancient 'penis worms' hold genetic secrets from the dawn of life")
        assert is_kid_unsafe_text("Police investigate mass shooting downtown")
        assert is_kid_unsafe_text("Inquiry into deadly 2025 shooting at Bondi Beach")
        assert is_kid_unsafe_text("Former official charged with sexual assault")
        assert is_kid_unsafe_text("Motor Sports Betting Guide 2026: Best sportsbook promo codes")
        assert is_kid_unsafe_text("City battles fentanyl overdose spike")

        # Safe substrings NOT falsely flagged
        assert not is_kid_unsafe_text("Meteor shower peaks with up to 50 shooting stars an hour")
        assert not is_kid_unsafe_text("Knicks overcome poor three-point shooting to win in overtime")
        assert not is_kid_unsafe_text("Sussex and Essex county cricket teams meet in Middlesex")
        assert not is_kid_unsafe_text("Grape harvest breaks century-old record in France")
        assert not is_kid_unsafe_text("Cristiano Ronaldo matches goalscoring record with Al-Nassr header")
        assert not is_kid_unsafe_text("NASA targets January launch for Artemis lunar mission")

    def test_soccer_topic_boost_ranks_ronaldo_headline_above_generic_stories(self) -> None:
        scorer = SportsNewsScorer(
            sport="soccer",
            topics=["Cristiano Ronaldo", "Ronaldo", "Al-Nassr", "Portugal"],
            kid_safe=True,
        )
        ronaldo_headline = {
            "title": "Cristiano Ronaldo matches century-old feat with Al-Nassr header",
            "summary": "The Portuguese star scored another milestone goal in Saudi Arabia.",
        }
        passing_mention = {
            "title": "European transfer roundup for January window",
            "summary": "Clubs are shopping for strikers hoping to replicate Ronaldo's longevity.",
        }
        generic_soccer = {
            "title": "Liverpool face Crystal Palace in cup quarter-final",
            "summary": "Arne Slot rotates his starting lineup at Anfield.",
        }

        s_headline = scorer.score(ronaldo_headline)
        s_passing = scorer.score(passing_mention)
        s_generic = scorer.score(generic_soccer)

        assert s_headline > s_passing > s_generic

    def test_world_and_science_catalog_and_topic_scorer(self) -> None:
        for cat in ("soccer", "world", "science"):
            resolved = resolve_news_sources(default_sheet=f"{cat}_news", category=cat)
            assert len(resolved) >= 5

        assert "nasa" in NEWS_SOURCE_CATALOG
        assert "bbc_world" in NEWS_SOURCE_CATALOG
        assert "espn_soccer" in NEWS_SOURCE_CATALOG

        sci_scorer = TopicNewsScorer(category="science", kid_safe=True)
        good_sci = {
            "title": "NASA James Webb telescope spots atmosphere on rocky exoplanet",
            "summary": "Astronomers using the James Webb Space Telescope detected water vapor around a distant exoplanet.",
            "source": "NASA",
            "source_bonus": 20,
        }
        unsafe_sci = {
            "title": "Ancient 'penis worms' hold genetic secrets",
            "summary": "Fossil study from early oceans.",
        }
        assert sci_scorer.score(good_sci) > 25
        assert sci_scorer.score(unsafe_sci) == 0


class TestKidsBriefingBackPageLayout:
    def test_back_page_news_components_stay_on_page_2_even_when_front_page_is_light(
        self, tmp_path: Path
    ) -> None:
        today = datetime(2026, 12, 17, 8, 0)

        # Simulate a Saturday where Agenda has no homework/events, leaving only Weather + Comic on Page 1
        weather = MagicMock(spec=WeatherComponent)
        weather.layout_spec = WeatherComponent.layout_spec
        weather.has_content.return_value = True
        weather.title = "Weather"
        weather.render.return_value = []

        comic = MagicMock(spec=ComicComponent)
        comic.layout_spec = ComicComponent.layout_spec
        comic.has_content.return_value = True
        comic.title = "Peanuts"
        comic.render.return_value = []

        world_provider = MagicMock()
        world_provider.get_articles.return_value = [
            {
                "slot": "Section 1",
                "entry": {
                    "title": "European Union Announces Landmark Clean Energy Pact",
                    "summary": "Leaders signed a major agreement to connect high-speed clean power grids across borders.",
                    "link": "https://bbc.com/news/eu-energy-pact",
                    "source": "BBC World",
                },
            }
        ]
        world_provider.sanitize_articles.side_effect = lambda x: x

        sci_provider = MagicMock()
        sci_provider.get_articles.return_value = [
            {
                "slot": "Section 1",
                "entry": {
                    "title": "NASA Preps Moon Base Mission Control Simulation",
                    "summary": "Flight directors tested next-generation lunar landing operations in Houston.",
                    "link": "https://nasa.gov/moon-base-sim",
                    "source": "NASA",
                },
            }
        ]
        sci_provider.sanitize_articles.side_effect = lambda x: x

        world_comp = WorldNewsComponent(
            title="Big Story in the World",
            provider=world_provider,
            max_articles=1,
            reading_level="7th grade",
            page_slot="back",
            date=today,
        )
        sci_comp = ScienceNewsComponent(
            title="Science, Space & Discovery",
            provider=sci_provider,
            max_articles=1,
            reading_level="7th grade",
            page_slot="back",
            date=today,
        )

        with patch.dict("os.environ", {"GEMINI_API_KEY": "", "GROK_API_KEY": ""}, clear=False):
            sheet = CustomScreamsheet(
                output_filename=str(tmp_path / "isaac_briefing.pdf"),
                components=[weather, comic, world_comp, sci_comp],
                screamsheet_title="Screamsheet",
                subtitle="Isaac's Morning Briefing",
                date=today,
            )
            pages = sheet.pack_components_into_pages()

        # Page 1 has strictly [weather, comic]; Page 2 pairs [world_unit, sci_unit] side-by-side!
        assert len(pages) == 2
        assert len(pages[0]) == 2
        assert len(pages[1]) == 2
        assert pages[1][0].title == "Big Story in the World"
        assert pages[1][1].title == "Science, Space & Discovery"

    def test_yaml_spec_builds_asher_and_isaac_news_components(self) -> None:
        today = datetime(2026, 12, 17, 8, 0)
        raw_sheet = {
            "screamsheet_title": "Screamsheet",
            "subtitle": "Asher's Morning Briefing",
            "components": [
                {
                    "type": "soccer_news",
                    "title": "Ronaldo & World Football",
                    "page_slot": "back",
                    "topics": ["Cristiano Ronaldo", "Ronaldo", "Al-Nassr", "Portugal"],
                    "max_articles": 2,
                    "reading_level": "2nd grade",
                    "extra_instructions": "Explain teams simply.",
                },
                {
                    "type": "world_news",
                    "title": "Big Story in the World",
                    "page_slot": "back",
                    "max_articles": 1,
                    "reading_level": "7th grade",
                },
                {
                    "type": "science_news",
                    "title": "Science, Space & Discovery",
                    "page_slot": "back",
                    "max_articles": 1,
                    "reading_level": "7th grade",
                },
            ],
        }
        opts = build_custom_sheet_options_from_dict("morning_briefing", raw_sheet)
        c_soccer = _build_component_from_spec(opts.components[0], today=today)
        c_world = _build_component_from_spec(opts.components[1], today=today)
        c_sci = _build_component_from_spec(opts.components[2], today=today)

        assert isinstance(c_soccer, SoccerNewsComponent)
        assert c_soccer.page_slot == "back"
        assert c_soccer.kid_safe is True
        assert c_soccer.topics == ["Cristiano Ronaldo", "Ronaldo", "Al-Nassr", "Portugal"]
        assert c_soccer.reading_profile is not None
        assert c_soccer.reading_profile["grade_num"] == 2
        assert c_soccer._summarizer_class is KidNewsSummarizer

        assert isinstance(c_world, WorldNewsComponent)
        assert c_world.reading_profile is not None
        assert c_world.reading_profile["grade_num"] == 7

        assert isinstance(c_sci, ScienceNewsComponent)
        assert c_sci.category == "science"

    def test_scraper_prefers_richest_article_container_over_navbar_sidebar_card(self) -> None:
        from screamsheet.providers.news_sources import UnifiedNewsProvider

        html_page = """
        <html><body>
          <article><p>Christian Pulisic scored a quick goal for AC Milan.</p></article>
          <article>
            <p>Cristiano Ronaldo scored two goals for Al-Nassr against Al-Fayha on Tuesday night.</p>
            <p>The brace pushed his career tally to 991 goals as he chases the historic 1,000-goal milestone.</p>
          </article>
        </body></html>
        """
        resp = MagicMock()
        resp.status_code = 200
        resp.text = html_page
        p = UnifiedNewsProvider(category="soccer", kid_safe=True)
        with patch("requests.get", return_value=resp):
            scraped = p._scrape_article_text("https://example.com/ronaldo")
        assert "Cristiano Ronaldo" in scraped
        assert "991 goals" in scraped
        assert not p._should_accept_scraped_text(
            "Cristiano Ronaldo reaches 991 career goals",
            "Cristiano Ronaldo scored twice for Al-Nassr in Riyadh.",
            "Christian Pulisic scored a goal for AC Milan in Italy which took place yesterday.",
        )
