"""Unit and integration tests for per-subscriber news deduplication and story-development detection."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from screamsheet.components.custom_screamsheet import CustomScreamsheet
from screamsheet.components.news import MLBNewsComponent, PresidentialNewsComponent
from screamsheet.components.weather import WeatherComponent
from screamsheet.db.news_history_db import (
    get_subscriber_seen_stories,
    record_subscriber_seen_stories,
)
from screamsheet.news.clustering import TopicCluster
from screamsheet.news.mlb_news import MLBNewsScreamsheet
from screamsheet.news.novelty import (
    NoUnseenNewsError,
    SubscriberNewsFilter,
    subscriber_news_session,
)
from screamsheet.order import (
    CustomSheetOrderOptions,
    ComponentSpec,
    MLBNewsOrderOptions,
    MLBTradeRumorsOrderOptions,
    OutputOrderOptions,
    ScreamsheetOrder,
)
from screamsheet.providers.french_mlb_scraper_provider import FrenchMLBScraperProvider
from screamsheet.providers.mlb_news_rss_provider import MLBNewsRssProvider
from screamsheet.runner import run_order


def _unit_vec(values: List[float]) -> np.ndarray:
    arr = np.array(values, dtype=np.float32)
    return arr / float(np.linalg.norm(arr))


def _make_cluster(
    title: str,
    link: str,
    summary: str,
    score: float = 50.0,
    vec: np.ndarray | None = None,
    model: str = "gemini-embedding-001",
    extra_articles: List[Dict[str, Any]] | None = None,
    published: datetime | None = None,
) -> TopicCluster:
    articles = [
        {
            "title": title,
            "link": link,
            "summary": summary,
            "source": "MLB.com",
            "published": published,
        }
    ]
    if extra_articles:
        articles.extend(extra_articles)
    return TopicCluster(
        topic=title,
        articles=articles,
        score=score,
        primary_link=link,
        published=published,
        embedding=vec,
        embedding_model=model if vec is not None else "",
    )


class TestThreeStageNoveltyFilter:
    def test_exact_seen_url_or_title_is_suppressed_for_same_subscriber_only(
        self, tmp_path: Path
    ) -> None:
        db_file = tmp_path / "screamsheet.db"
        day1 = datetime(2026, 12, 10, 11, 0, tzinfo=timezone.utc)
        day2 = datetime(2026, 12, 11, 11, 0, tzinfo=timezone.utc)

        lockout_vec = _unit_vec([1.0, 0.0, 0.0, 0.0])
        phillies_vec = _unit_vec([0.0, 1.0, 0.0, 0.0])
        padres_vec = _unit_vec([0.0, 0.0, 1.0, 0.0])

        c_lockout = _make_cluster(
            "MLB lockout begins after CBA expires Dec. 10",
            "https://www.mlb.com/news/mlb-lockout-begins",
            "Major League Baseball owners imposed a lockout Thursday.",
            score=95.0,
            vec=lockout_vec,
        )
        c_phillies = _make_cluster(
            "Phillies announce spring stadium renovations",
            "https://www.mlb.com/phillies/news/stadium-upgrades",
            "Citizens Bank Park receives new scoreboard upgrades.",
            score=70.0,
            vec=phillies_vec,
        )
        c_padres = _make_cluster(
            "Padres hire new pitching biomechanics director",
            "https://www.mlb.com/padres/news/biomechanics-hire",
            "San Diego expanded its player development staff.",
            score=65.0,
            vec=padres_vec,
        )

        # Day 1: Isaac, Asher, and John ALL receive the top 2 stories (including lockout)
        for sub in ("isaac", "asher", "john"):
            with subscriber_news_session(sub, "mlb_news", reference_date=day1, db_path=db_file) as sess:
                selected = SubscriberNewsFilter(session=sess).select_novel_clusters(
                    [c_lockout, c_phillies, c_padres],
                    max_articles=2,
                    category="mlb",
                )
                assert [c.topic for c in selected] == [c_lockout.topic, c_phillies.topic]
                for c in selected:
                    sess.mark_rendered({"title": c.topic, "link": c.primary_link}, rendered_summary=c.combined_summary)

        # Day 2: None of Isaac, Asher, or John sees c_lockout or c_phillies again; c_padres moves up!
        for sub in ("isaac", "asher", "john"):
            with subscriber_news_session(sub, "mlb_news", reference_date=day2, db_path=db_file) as sess:
                selected_day2 = SubscriberNewsFilter(session=sess).select_novel_clusters(
                    [c_lockout, c_phillies, c_padres],
                    max_articles=2,
                    category="mlb",
                )
                assert [c.topic for c in selected_day2] == [c_padres.topic]

    def test_same_topic_rehash_suppressed_while_genuine_development_allowed(
        self, tmp_path: Path
    ) -> None:
        db_file = tmp_path / "screamsheet.db"
        day1 = datetime(2026, 12, 10, 11, 0, tzinfo=timezone.utc)
        day2 = datetime(2026, 12, 12, 11, 0, tzinfo=timezone.utc)

        prior_vec = _unit_vec([0.90, 0.43589, 0.0, 0.0])
        # Cosine similarity with prior_vec is ~0.82 (inside the 0.68..0.94 same-topic band)
        same_topic_vec = _unit_vec([0.65, 0.7599, 0.0, 0.0])
        sim = float(np.dot(prior_vec, same_topic_vec))
        assert 0.68 <= sim < 0.94

        record_subscriber_seen_stories(
            subscriber_id="isaac",
            sheet_type="mlb_news",
            category="mlb",
            shown_at=day1,
            db_path=db_file,
            stories=[
                {
                    "title": "MLB owners impose lockout after labor agreement expires",
                    "primary_url": "https://www.mlb.com/news/mlb-lockout-dec-10",
                    "raw_summary": "Owners locked out players after the CBA expired on Dec 10 with no talks scheduled.",
                    "rendered_summary": "MLB is officially in a lockout after union negotiations stalled.",
                    "embedding": prior_vec,
                    "embedding_model": "gemini-embedding-001",
                }
            ],
        )

        # Candidate 1: Different outlet, new URL, same underlying status (Judge says false)
        c_rehash = _make_cluster(
            "What MLB's ongoing lockout means for winter free agency",
            "https://sports.yahoo.com/mlb/lockout-explainer-free-agency",
            "With the Dec. 10 lockout still in place and no meetings scheduled, free agency remains frozen.",
            score=88.0,
            vec=same_topic_vec,
            published=day2,
        )

        # Candidate 2: Same lockout topic, but concrete new development (Judge says true)
        c_development = _make_cluster(
            "MLB and MLBPA meet in Dallas as union tables new revenue-sharing offer",
            "https://www.espn.com/mlb/story/union-dallas-proposal",
            "Negotiators met for four hours in Dallas on Saturday, with the MLBPA presenting a new luxury-tax proposal.",
            score=82.0,
            vec=same_topic_vec,
            published=day2,
        )

        fake_judge = MagicMock()
        fake_judge.llm_gemini = MagicMock()
        fake_judge.llm_grok = None

        def judge_side_effect(llm_choice: str, data: dict) -> str:
            cand_title = data["candidate_reports"][0]["title"]
            if "Dallas" in cand_title:
                return '{"is_development": true, "reason": "New bargaining session and union counterproposal in Dallas."}'
            return '{"is_development": false, "reason": "Explainer rehashing the Dec 10 lockout freeze with no new events."}'

        fake_judge.generate_summary.side_effect = judge_side_effect

        with subscriber_news_session("isaac", "mlb_news", reference_date=day2, db_path=db_file) as sess:
            filt = SubscriberNewsFilter(session=sess, judge_summarizer=fake_judge)
            selected = filt.select_novel_clusters(
                [c_rehash, c_development],
                max_articles=4,
                category="mlb",
            )

        assert len(selected) == 1
        assert selected[0].topic == c_development.topic
        assert fake_judge.generate_summary.call_count == 2

    def test_mixed_cluster_with_old_and_new_urls_promotes_new_report_when_developed(
        self, tmp_path: Path
    ) -> None:
        db_file = tmp_path / "screamsheet.db"
        day1 = datetime(2026, 12, 10, 11, 0, tzinfo=timezone.utc)
        day2 = datetime(2026, 12, 11, 11, 0, tzinfo=timezone.utc)

        record_subscriber_seen_stories(
            subscriber_id="isaac",
            sheet_type="mlb_news",
            category="mlb",
            shown_at=day1,
            db_path=db_file,
            stories=[
                {
                    "title": "Phillies talking to veteran closer",
                    "primary_url": "https://www.mlb.com/phillies/news/closer-talks",
                    "raw_summary": "Philadelphia is exploring relief pitching options.",
                }
            ],
        )

        # Cluster anchored by yesterday's seen MLB.com URL, plus a brand-new ESPN signing URL
        mixed = _make_cluster(
            "Phillies talking to veteran closer",
            "https://www.mlb.com/phillies/news/closer-talks",
            "Philadelphia is exploring relief pitching options.",
            score=95.0,
            extra_articles=[
                {
                    "title": "Phillies finalize two-year, $24M contract with closer",
                    "link": "https://www.espn.com/mlb/phillies-sign-closer",
                    "summary": "The Phillies officially signed the closer to a two-year $24M deal Friday.",
                    "source": "ESPN",
                }
            ],
        )

        fake_judge = MagicMock()
        fake_judge.llm_gemini = MagicMock()
        fake_judge.llm_grok = None
        fake_judge.generate_summary.return_value = (
            '{"is_development": true, "reason": "Deal is now officially signed for 2 years / $24M."}'
        )

        with subscriber_news_session("isaac", "mlb_news", reference_date=day2, db_path=db_file) as sess:
            filt = SubscriberNewsFilter(session=sess, judge_summarizer=fake_judge)
            selected = filt.select_novel_clusters([mixed], max_articles=2, category="mlb")

        assert len(selected) == 1
        assert selected[0].topic == "Phillies finalize two-year, $24M contract with closer"
        assert selected[0].primary_link == "https://www.espn.com/mlb/phillies-sign-closer"


class TestProviderAgeGuardAndOnlyRenderedCommitted:
    def test_sports_rss_7_day_max_age_guard_drops_stale_offseason_entries(self) -> None:
        today = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
        entries = [
            {
                "title": "Phillies Dec 8 Lockout Preview",
                "link": "https://www.mlb.com/phillies/news/dec-8-lockout",
                "summary": "Nine days old article still lingering in team RSS feed.",
                "published": "Tue, 08 Dec 2026 10:00:00 +0000",
                "source": "MLB.com",
                "source_bonus": 25,
            },
            {
                "title": "Phillies Dec 16 Winter Update",
                "link": "https://www.mlb.com/phillies/news/dec-16-update",
                "summary": "Fresh one-day-old article from Philadelphia.",
                "published": "Wed, 16 Dec 2026 15:00:00 +0000",
                "source": "MLB.com",
                "source_bonus": 25,
            },
        ]
        provider = MLBNewsRssProvider(
            favorite_teams=["Phillies"],
            max_articles=4,
            reference_date=today,
        )
        clustered = provider._score_and_cluster_entries(
            entries=entries,
            sport="mlb",
            favorite_teams=["Phillies"],
            junk_keywords=[],
            max_articles=4,
        )
        assert len(clustered) == 1
        assert clustered[0]["entry"]["title"] == "Phillies Dec 16 Winter Update"

    def test_only_rendered_slice_is_committed_not_unrendered_provider_candidates(
        self, tmp_path: Path
    ) -> None:
        db_file = tmp_path / "screamsheet.db"
        today = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)

        feed = MagicMock()
        feed.entries = [
            {
                "title": f"Distinct Baseball Headline Alpha {idx} ({topic_word})",
                "link": f"https://www.mlb.com/news/story-{idx}",
                "summary": f"Unique baseball transaction report {topic_word} number {idx} with details.",
                "published": "Wed, 16 Dec 2026 15:00:00 +0000",
            }
            for idx, topic_word in enumerate(
                ["Pitching", "Catching", "Stadium", "Schedule", "Umpires", "Broadcast"],
                start=1,
            )
        ]

        # Provider asks for 6 candidates, but component only renders max_articles=2
        provider = MLBNewsRssProvider(
            sources=["espn_mlb"],
            max_articles=6,
            reference_date=today,
        )
        comp = MLBNewsComponent(
            title="MLB News",
            provider=provider,
            max_articles=2,
            date=today,
        )

        with (
            patch("feedparser.parse", return_value=feed),
            patch.dict("os.environ", {"GEMINI_API_KEY": "", "GROK_API_KEY": ""}, clear=False),
            subscriber_news_session("isaac", "mlb_news", reference_date=today, db_path=db_file),
        ):
            comp.fetch_data()
            assert len(comp.data) == 2

        seen = get_subscriber_seen_stories("isaac", reference_time=today + timedelta(hours=1), db_path=db_file)
        assert len(seen) == 2

    def test_failed_sheet_does_not_commit_seen_stories(self, tmp_path: Path) -> None:
        db_file = tmp_path / "screamsheet.db"
        today = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)

        with pytest.raises(RuntimeError, match="render crash"):
            with subscriber_news_session("isaac", "mlb_news", reference_date=today, db_path=db_file) as sess:
                sess.mark_rendered(
                    {"title": "Unprinted Story", "link": "https://mlb.com/news/unprinted"},
                    rendered_summary="Never reached printer",
                )
                raise RuntimeError("render crash")

        assert get_subscriber_seen_stories("isaac", reference_time=today, db_path=db_file) == []


class TestEndToEndRunnerSuppressionAndCrossSheetDedup:
    def test_cross_sheet_dedup_in_single_order_and_skip_on_second_run(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        db_file = tmp_path / "screamsheet.db"
        out_dir = tmp_path / "out"
        monkeypatch.setenv("SCREAMSHEET_DB", str(db_file))
        monkeypatch.setenv("GEMINI_API_KEY", "")
        monkeypatch.setenv("GROK_API_KEY", "")

        today = datetime(2026, 12, 17, 9, 0)

        shared_feed = MagicMock()
        shared_feed.entries = [
            {
                "title": "Phillies Sign Veteran Catcher To One-Year Deal",
                "link": "https://www.mlbtraderumors.com/2026/12/phillies-sign-catcher.html",
                "summary": "Philadelphia added catching depth on a guaranteed major league deal.",
                "published": "Wed, 16 Dec 2026 15:00:00 +0000",
            },
            {
                "title": "Yankees Trade Left-Hander For Outfield Depth",
                "link": "https://www.mlbtraderumors.com/2026/12/yankees-trade-lefty.html",
                "summary": "New York completed a winter roster swap with Seattle.",
                "published": "Wed, 16 Dec 2026 14:00:00 +0000",
            },
        ]
        mlb_extra_feed = MagicMock()
        mlb_extra_feed.entries = [
            # Exact same Phillies story + one distinct Padres story
            shared_feed.entries[0],
            {
                "title": "Padres Announce Winter FanFest Schedule At Petco Park",
                "link": "https://www.mlb.com/padres/news/winter-fanfest-petco",
                "summary": "San Diego unveiled January dates for its annual ballpark festival.",
                "published": "Wed, 16 Dec 2026 16:00:00 +0000",
            },
        ]

        def fake_parse(url: str) -> MagicMock:
            if "MlbTradeRumors" in url:
                return shared_feed
            if "mlb.com" in url:
                return mlb_extra_feed
            empty = MagicMock()
            empty.entries = []
            return empty

        order = ScreamsheetOrder(
            output=OutputOrderOptions(directory=str(out_dir)),
            mlb_news=MLBNewsOrderOptions(
                news_names=["Phillies", "Padres"],
                sources=["mlb_com"],
            ),
            mlb_trade_rumors=MLBTradeRumorsOrderOptions(news_names=["Phillies", "Yankees"]),
        )

        with (
            patch("feedparser.parse", side_effect=fake_parse),
            patch("screamsheet.providers.mlb_trade_rumors_provider.feedparser.parse", side_effect=fake_parse),
            patch("screamsheet.providers.mlb_provider.MLBDataProvider.get_day_schedule", return_value=[]),
            patch("screamsheet.components.weather.WeatherComponent.has_content", return_value=False),
        ):
            # Run 1 for Isaac:
            # 1) mlb_news runs first (field order on ScreamsheetOrder) and renders Phillies + Padres (2 stories).
            # 2) mlb_trade_rumors runs second, skips Phillies (already shown on mlb_news!), and renders only Yankees (1 story).
            res1 = run_order(
                order,
                today=today,
                subscriber_name="Isaac Martinson",
                subscriber_id="isaac",
            )
            assert len(res1.sheets_generated) == 2
            assert res1.sheets_skipped == []
            assert res1.errors == []

            seen_after_run1 = get_subscriber_seen_stories("isaac", reference_time=today, db_path=db_file)
            assert len(seen_after_run1) == 3
            mtr_stories = [r for r in seen_after_run1 if r.sheet_type == "mlb_trade_rumors"]
            assert len(mtr_stories) == 1
            assert "Yankees" in mtr_stories[0].title

            # Run 2 for Isaac (same feed, zero new developments): BOTH sheets have 0 unseen stories -> skipped!
            out_dir_2 = tmp_path / "out2"
            order.output = OutputOrderOptions(directory=str(out_dir_2))
            res2 = run_order(
                order,
                today=today + timedelta(days=1),
                subscriber_name="Isaac Martinson",
                subscriber_id="isaac",
            )
            assert res2.sheets_generated == []
            assert res2.errors == []
            assert len(res2.sheets_skipped) == 2
            assert any("mlb_trade_rumors" in s for s in res2.sheets_skipped)
            assert any("mlb_news" in s for s in res2.sheets_skipped)

            # Meanwhile Asher running on Day 2 HAS NOT seen any of those 3 stories -> gets both sheets!
            out_dir_asher = tmp_path / "out_asher"
            order.output = OutputOrderOptions(directory=str(out_dir_asher))
            res_asher = run_order(
                order,
                today=today + timedelta(days=1),
                subscriber_name="Asher Martinson",
                subscriber_id="asher",
            )
            assert len(res_asher.sheets_generated) == 2
            assert res_asher.sheets_skipped == []

    def test_custom_news_sheet_with_weather_is_suppressed_when_zero_unseen_articles(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        db_file = tmp_path / "screamsheet.db"
        monkeypatch.setenv("SCREAMSHEET_DB", str(db_file))
        today = datetime(2026, 12, 17, 9, 0)

        empty_provider = MagicMock()
        empty_provider.get_articles.return_value = []
        empty_provider.sanitize_articles.return_value = []

        weather_comp = MagicMock(spec=WeatherComponent)
        weather_comp.has_content.return_value = True

        news_comp = PresidentialNewsComponent(provider=empty_provider, max_articles=4, date=today)
        sheet = CustomScreamsheet(
            output_filename=str(tmp_path / "custom_pres.pdf"),
            components=[weather_comp, news_comp],
            screamsheet_title="News Screamsheet",
            date=today,
        )

        with pytest.raises(NoUnseenNewsError, match="no unseen or updated news articles"):
            sheet.generate()
        assert not (tmp_path / "custom_pres.pdf").exists()

    def test_standalone_run_without_subscriber_id_does_not_write_to_db(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        db_file = tmp_path / "screamsheet.db"
        monkeypatch.setenv("SCREAMSHEET_DB", str(db_file))
        monkeypatch.setenv("GEMINI_API_KEY", "")
        monkeypatch.setenv("GROK_API_KEY", "")
        today = datetime(2026, 12, 17, 9, 0)

        feed = MagicMock()
        feed.entries = [
            {
                "title": "Standalone MLB Story",
                "link": "https://www.mlb.com/news/standalone",
                "summary": "Standalone run test summary text.",
                "published": "Wed, 16 Dec 2026 16:00:00 +0000",
            }
        ]
        order = ScreamsheetOrder(
            output=OutputOrderOptions(directory=str(tmp_path / "standalone_out")),
            mlb_news=MLBNewsOrderOptions(sources=["mlb_com"]),
        )
        with (
            patch("feedparser.parse", return_value=feed),
            patch("screamsheet.providers.mlb_provider.MLBDataProvider.get_day_schedule", return_value=[]),
            patch("screamsheet.components.weather.WeatherComponent.has_content", return_value=False),
        ):
            res = run_order(order, today=today)
        assert len(res.sheets_generated) == 1
        assert not db_file.exists()

    def test_french_mlb_scraper_filters_seen_articles(self, tmp_path: Path) -> None:
        db_file = tmp_path / "screamsheet.db"
        today = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
        record_subscriber_seen_stories(
            subscriber_id="isaac",
            sheet_type="french_mlb_news",
            category="mlb",
            shown_at=today - timedelta(days=1),
            db_path=db_file,
            stories=[
                {
                    "title": "Les Blue Jays signent un lanceur partant",
                    "primary_url": "https://www.rds.ca/baseball/mlb/blue-jays-lanceur",
                }
            ],
        )

        scraped = [
            {
                "title": "Les Blue Jays signent un lanceur partant",
                "body": "Toronto ajoute un vétéran.",
                "source": "RDS",
                "url": "https://www.rds.ca/baseball/mlb/blue-jays-lanceur",
            },
            {
                "title": "Les Phillies prolongent leur receveur étoile",
                "body": "Philadelphie conclut une entente de trois ans.",
                "source": "TVA Sports",
                "url": "https://www.tvasports.ca/baseball/mlb/phillies-receveur",
            },
        ]

        scraper = FrenchMLBScraperProvider(favorite_teams=["Blue Jays", "Phillies"])
        with (
            patch.object(scraper, "_scrape_source", side_effect=[scraped[:1], scraped[1:]]),
            subscriber_news_session("isaac", "french_mlb_news", reference_date=today, db_path=db_file),
        ):
            selected = scraper.get_articles()

        assert len(selected) == 1
        assert selected[0]["url"] == "https://www.tvasports.ca/baseball/mlb/phillies-receveur"
