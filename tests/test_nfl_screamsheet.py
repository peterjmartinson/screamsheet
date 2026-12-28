"""Tests for NFL screamsheet rendering and strategy integration."""
from datetime import datetime
import os
import pytest
from unittest.mock import MagicMock, patch
import pandas as pd

from screamsheet.sports.nfl import NFLScreamsheet
from screamsheet.sports.nfl_router import NFLDayStrategy


@pytest.fixture(autouse=True)
def mock_llm_summaries():
    """Prevent live LLM calls during NFL screamsheet tests."""
    with patch("screamsheet.llm.summary.NewsSummarizer.generate_summary", return_value="Mock summary of the news article."), \
         patch("screamsheet.llm.summary.NFLGameSummarizer.generate_summary", return_value="Mock summary of the game."):
        yield


@pytest.fixture(autouse=True)
def mock_nfl_news_provider_for_screamsheet(request):
    """Prevent live HTTP news calls during NFL screamsheet generation tests."""
    if "test_nfl_news_provider" in request.node.name:
        yield
        return
    mock_prov = MagicMock()
    mock_prov.get_articles.return_value = [
        {
            "slot": "Section 1",
            "entry": {
                "title": "NFL Update",
                "summary": "Sample summary text.",
                "link": "https://espn.com/story/1",
                "source": "ESPN"
            }
        }
    ]
    mock_prov.sanitize_articles.side_effect = lambda arts: arts
    with patch("screamsheet.sports.nfl.NFLNewsProvider", return_value=mock_prov):
        yield


@pytest.fixture
def mock_nfl_provider():
    provider = MagicMock()
    provider.current_week = {
        "SeasonName": "Regular Season",
        "SeasonValue": 2,
        "WeekName": "Week 1",
        "WeekDetail": "Sep 5-9",
        "WeekValue": 1
    }
    provider.get_game_scores.return_value = [
        {
            "gameId": "101",
            "gameDate": "2024-09-08",
            "away_team": "Pittsburgh Steelers",
            "away_score": "18",
            "home_team": "Atlanta Falcons",
            "home_score": "10",
            "status": "STATUS_FINAL"
        }
    ]
    provider.get_standings.return_value = pd.DataFrame([
        {
            "conference": "AFC",
            "team": "Pittsburgh Steelers",
            "wins": 1,
            "losses": 0,
            "ties": 0,
            "winPercent": 1.0,
            "pointDifferential": 8,
            "divisionWinPercent": 1.0
        },
        {
            "conference": "NFC",
            "team": "Atlanta Falcons",
            "wins": 0,
            "losses": 1,
            "ties": 0,
            "winPercent": 0.0,
            "pointDifferential": -8,
            "divisionWinPercent": 0.0
        }
    ])
    provider.get_game_summary.return_value = (
        "The Steelers defeated the Falcons 18-10 in a defensive showdown with **Chris Boswell** kicking six field goals.\n\n"
        "Atlanta struggled to find offensive rhythm against a fierce defense.\n\n"
        "3 Key Takeaways:\n"
        "• **Chris Boswell:** Kicks six field goals.\n"
        "• **Turnovers:** Defense forces three turnovers.\n"
        "• **Road Victory:** Pittsburgh secures season-opening victory."
    )
    provider.get_box_score.return_value = {
        "away_team": "Pittsburgh Steelers",
        "away_abbrev": "PIT",
        "away_score": 18,
        "away_linescores": ["6", "3", "3", "6"],
        "home_team": "Atlanta Falcons",
        "home_abbrev": "ATL",
        "home_score": 10,
        "home_linescores": ["0", "10", "0", "0"],
        "quarter_labels": ["1", "2", "3", "4"],
        "team_stats": [
            {"stat": "Total Yards", "away": "270", "home": "226"},
            {"stat": "Net Passing Yards", "away": "133", "home": "137"},
            {"stat": "Rushing Yards", "away": "137", "home": "89"},
            {"stat": "Turnovers", "away": "0", "home": "3"},
            {"stat": "Third Down Efficiency", "away": "8-17", "home": "2-9"},
            {"stat": "Time Of Possession", "away": "35:36", "home": "24:24"},
        ],
        "top_performers": [
            {"category": "PASS (PIT)", "player": "Justin Fields", "stat": "17/23, 156 YDS"},
            {"category": "RUSH (PIT)", "player": "Najee Harris", "stat": "20 CAR, 70 YDS"},
            {"category": "PASS (ATL)", "player": "Kirk Cousins", "stat": "16/26, 155 YDS, 1 TD, 2 INT"},
        ]
    }
    provider.get_injuries.return_value = [
        {
            "athlete": "Russell Wilson",
            "position": "QB",
            "status": "Questionable",
            "injury_date": "2024-09-06",
            "description": "Calf tightness"
        }
    ]
    provider.has_game.return_value = True
    provider.get_all_teams_for_date.return_value = [(23, "Pittsburgh Steelers"), (1, "Atlanta Falcons")]
    return provider


def test_nfl_screamsheet_monday_recap(tmp_path, mock_nfl_provider):
    from screamsheet.renderers import BoxScoreSection
    pdf_path = str(tmp_path / "nfl_recap.pdf")
    monday_date = datetime(2024, 9, 9)  # Monday
    
    with patch("screamsheet.sports.nfl.NFLDataProvider", return_value=mock_nfl_provider):
        sheet = NFLScreamsheet(
            output_filename=pdf_path,
            favorite_teams=[(23, "Pittsburgh Steelers")],
            date=monday_date,
        )
        assert sheet.strategy == NFLDayStrategy.RECAP
        sections = sheet.build_sections()
        assert len(sections) >= 3
        assert any(isinstance(s, BoxScoreSection) for s in sections)
        
        sheet.generate()
        assert os.path.exists(pdf_path)
        assert os.path.getsize(pdf_path) > 0


def test_nfl_screamsheet_preseason(tmp_path, mock_nfl_provider):
    pdf_path = str(tmp_path / "nfl_preseason.pdf")
    august_date = datetime(2024, 8, 17)  # Saturday in preseason
    
    mock_nfl_provider._get_current_week.return_value = {
        "SeasonName": "Preseason",
        "SeasonValue": 1,
        "WeekName": "Preseason Week 2",
        "WeekDetail": "Aug 15-19",
        "WeekValue": 2
    }
    
    with patch("screamsheet.sports.nfl.NFLDataProvider", return_value=mock_nfl_provider):
        sheet = NFLScreamsheet(
            output_filename=pdf_path,
            favorite_teams=[(23, "Pittsburgh Steelers")],
            date=august_date,
        )
        assert sheet.strategy == NFLDayStrategy.WEEKEND_PREP
        sections = sheet.build_sections()
        assert len(sections) >= 2
        
        sheet.generate()
        assert os.path.exists(pdf_path)
        assert os.path.getsize(pdf_path) > 0


def test_nfl_screamsheet_postseason_superbowl(tmp_path, mock_nfl_provider):
    pdf_path = str(tmp_path / "nfl_superbowl.pdf")
    superbowl_date = datetime(2025, 2, 9)  # Super Bowl Sunday
    
    mock_nfl_provider._get_current_week.return_value = {
        "SeasonName": "Postseason",
        "SeasonValue": 3,
        "WeekName": "Super Bowl",
        "WeekDetail": "Feb 9",
        "WeekValue": 5
    }
    
    with patch("screamsheet.sports.nfl.NFLDataProvider", return_value=mock_nfl_provider):
        sheet = NFLScreamsheet(
            output_filename=pdf_path,
            favorite_teams=[(23, "Pittsburgh Steelers")],
            date=superbowl_date,
        )
        assert sheet.strategy == NFLDayStrategy.GAMEDAY_CARD
        sections = sheet.build_sections()
        assert len(sections) >= 2
        
        sheet.generate()
        assert os.path.exists(pdf_path)
        assert os.path.getsize(pdf_path) > 0



def test_nfl_screamsheet_tuesday_mnf_recap(tmp_path, mock_nfl_provider):
    from datetime import timedelta
    from screamsheet.components.game_scores import NFLGameScoresComponent
    from screamsheet.components.box_score import NFLBoxScoreComponent
    pdf_path = str(tmp_path / "nfl_tuesday.pdf")
    tuesday_date = datetime(2024, 9, 10)  # Tuesday
    
    mock_nfl_provider.get_all_teams_for_date.return_value = [(23, "Pittsburgh Steelers"), (12, "Kansas City Chiefs")]
    mock_nfl_provider.has_game.side_effect = lambda tid, dt: tid in (23, 12)
    
    with patch("screamsheet.sports.nfl.NFLDataProvider", return_value=mock_nfl_provider):
        sheet = NFLScreamsheet(
            output_filename=pdf_path,
            favorite_teams=[(23, "Pittsburgh Steelers")],
            date=tuesday_date - timedelta(days=1),
            display_date=tuesday_date,
        )
        assert sheet.strategy == NFLDayStrategy.MNF_RECAP
        sections = sheet.build_sections()
        assert any(isinstance(s, NFLGameScoresComponent) for s in sections)
        assert any(isinstance(s, NFLBoxScoreComponent) for s in sections)
        
        sheet.generate()
        assert os.path.exists(pdf_path)
        assert os.path.getsize(pdf_path) > 0


def test_nfl_screamsheet_thursday_injuries(tmp_path, mock_nfl_provider):
    from datetime import timedelta
    from screamsheet.components.nfl_injuries import NFLInjuriesComponent
    pdf_path = str(tmp_path / "nfl_thursday.pdf")
    thursday_date = datetime(2024, 9, 12)  # Thursday
    
    with patch("screamsheet.sports.nfl.NFLDataProvider", return_value=mock_nfl_provider):
        sheet = NFLScreamsheet(
            output_filename=pdf_path,
            favorite_teams=[(23, "Pittsburgh Steelers")],
            date=thursday_date - timedelta(days=1),
            display_date=thursday_date,
        )
        assert sheet.strategy == NFLDayStrategy.TNF_SCOUTING
        sections = sheet.build_sections()
        injury_sec = next(s for s in sections if isinstance(s, NFLInjuriesComponent))
        assert "Pittsburgh Steelers Injury Report" in injury_sec.title
        assert injury_sec.team_id == 23
        
        sheet.generate()
        assert os.path.exists(pdf_path)
        assert os.path.getsize(pdf_path) > 0


def test_nfl_screamsheet_friday_keys_to_victory(tmp_path, mock_nfl_provider):
    from screamsheet.components.box_score import NFLBoxScoreComponent
    from screamsheet.components.game_scores import NFLGameScoresComponent
    from screamsheet.components.news import NFLNewsComponent
    pdf_path = str(tmp_path / "nfl_friday.pdf")
    friday_date = datetime(2024, 9, 13)  # Friday (after TNF)

    # Completed teams contains Thursday night participants
    mock_nfl_provider.get_all_teams_for_date.return_value = [(10, "Bills"), (15, "Dolphins")]

    with patch("screamsheet.sports.nfl.NFLDataProvider", return_value=mock_nfl_provider):
        sheet = NFLScreamsheet(
            output_filename=pdf_path,
            favorite_teams=[(21, "Philadelphia Eagles")],
            date=friday_date,
        )
        assert sheet.strategy == NFLDayStrategy.KEYS_TO_VICTORY
        sections = sheet.build_sections()
        # Friday after TNF includes TNF score, Standings, and TNF Box Score on the back (no news/injuries)
        assert len(sections) == 3
        scores_sec = next(s for s in sections if isinstance(s, NFLGameScoresComponent))
        assert "Thursday Night Football" in scores_sec.title
        box_sec = next(s for s in sections if isinstance(s, NFLBoxScoreComponent))
        assert box_sec.team_id in (10, 15)
        assert box_sec.title == "Thursday Night Football Box Score"
        assert not any(isinstance(s, NFLNewsComponent) for s in sections)
        from screamsheet.components.nfl_injuries import NFLInjuriesComponent
        assert not any(isinstance(s, NFLInjuriesComponent) for s in sections)

        sheet.generate()
        assert os.path.exists(pdf_path)
        assert os.path.getsize(pdf_path) > 0


def test_nfl_screamsheet_non_game_day_with_news(tmp_path, mock_nfl_provider):
    pdf_path = str(tmp_path / "nfl_wednesday_news.pdf")
    wednesday_date = datetime(2024, 9, 11)  # Wednesday (no games played)
    
    mock_nfl_provider.get_all_teams_for_date.return_value = []
    mock_nfl_provider.has_game.return_value = False

    mock_news_provider = MagicMock()
    mock_news_provider.get_articles.return_value = [
        {
            "slot": "Section 1",
            "entry": {
                "title": "Star QB returns to practice",
                "summary": "Full practice participation on Wednesday.",
                "link": "https://espn.com/story/1",
                "source": "ESPN"
            }
        }
    ]
    mock_news_provider.sanitize_articles.side_effect = lambda arts: arts

    with patch("screamsheet.sports.nfl.NFLDataProvider", return_value=mock_nfl_provider), \
         patch("screamsheet.sports.nfl.NFLNewsProvider", return_value=mock_news_provider):
        sheet = NFLScreamsheet(
            output_filename=pdf_path,
            favorite_teams=[(23, "Pittsburgh Steelers")],
            date=wednesday_date,
        )
        sections = sheet.build_sections()
        # Wednesday Film Room builds Standings & Power Metrics + Film Room & League Intel (no injuries)
        section_titles = [s.title for s in sections]
        assert any("Standings" in t for t in section_titles)
        assert any("News" in t or "Intel" in t for t in section_titles)
        from screamsheet.components.nfl_injuries import NFLInjuriesComponent
        assert not any(isinstance(s, NFLInjuriesComponent) for s in sections)

        sheet.generate()
        assert os.path.exists(pdf_path)
        assert os.path.getsize(pdf_path) > 0


def test_box_score_section_renders_nfl(mock_nfl_provider):
    from screamsheet.renderers import BoxScoreSection
    section = BoxScoreSection(
        title="Pittsburgh Steelers Box Score",
        provider=mock_nfl_provider,
        team_id=23,
        date=datetime(2024, 9, 8),
    )
    elements = section.render()
    assert len(elements) == 1
    # Check that summary flowables inside two-column layout have multiple paragraphs/bullets
    two_col_table = elements[0]
    summary_frame = two_col_table._cellvalues[0][0]
    # Summary frame content should have distinct paragraphs and bullet items
    assert len(summary_frame._content) >= 3
    summary_texts = [f.text for f in summary_frame._content if hasattr(f, "text")]
    for st in summary_texts:
        assert "**" not in st
        assert "•" not in st
        assert "&bull;" not in st
    assert any("<b>Chris Boswell:</b>" in st for st in summary_texts)

    # Check right column elements (tables and legend)
    right_col = two_col_table._cellvalues[0][1]
    legend_texts = [p.text for p in right_col if hasattr(p, "text")]
    assert any("PASS = Passing" in t for t in legend_texts)
    assert any("RUSH = Rushing" in t for t in legend_texts)
    assert any("REC = Receiving" in t for t in legend_texts)
    assert any("YDS = Yards" in t for t in legend_texts)
    assert any("TD = Touchdowns" in t for t in legend_texts)
    assert any("CAR = Carries" in t for t in legend_texts)
    assert any("INT = Interceptions" in t for t in legend_texts)
    # Ensure TOT, TO, TOP are not in the legend
    assert not any("TOT =" in t for t in legend_texts)
    assert not any("TO =" in t for t in legend_texts)
    assert not any("TOP =" in t for t in legend_texts)

    md = section.render_markdown()
    assert "Linescore" in md
    assert "Team Comparison" in md
    assert "Top Performers" in md
    assert "Pittsburgh Steelers" in md
    assert "Justin Fields" in md
    assert "Third Down Efficiency" in md
    assert "Time Of Possession" in md


def test_box_score_section_renders_run_on_takeaways(mock_nfl_provider):
    from screamsheet.renderers import BoxScoreSection
    run_on_text = (
        "San Francisco commanded the line of scrimmage throughout Sunday's matchup.\n\n"
        "3 Key Takeaways: Purdy's Efficiency: Brock Purdy delivered an effective performance, "
        "completing 25 of 34 passes for 205 yards and three touchdowns, offsetting his lone interception. "
        "His deep strike in the second quarter shifted momentum. Turnover Battle: The 49ers won "
        "the turnover differential 2-1, with Matthew Stafford's interception proving costly for "
        "the Rams' anemic offense. Balanced Attack: San Francisco showcased a well-rounded offensive "
        "effort, accumulating 174 rushing yards and 205 passing yards, demonstrating control."
    )
    mock_nfl_provider.get_game_summary.return_value = run_on_text
    section = BoxScoreSection(
        title="San Francisco 49ers Box Score",
        provider=mock_nfl_provider,
        team_id=25,
        date=datetime(2024, 9, 8),
    )
    elements = section.render()
    assert len(elements) == 1
    two_col_table = elements[0]
    summary_frame = two_col_table._cellvalues[0][0]
    summary_texts = [f.text for f in summary_frame._content if hasattr(f, "text")]
    
    # Verify header is present
    assert any("<b>3 Key Takeaways:</b>" in t for t in summary_texts)
    # Verify each takeaway is an individual flowable with bold lead-in
    assert any("<b>Purdy's Efficiency:</b>" in t for t in summary_texts)
    assert any("<b>Turnover Battle:</b>" in t for t in summary_texts)
    assert any("<b>Balanced Attack:</b>" in t for t in summary_texts)
    # Ensure no raw markdown or bullets leaked
    for st in summary_texts:
        assert "**" not in st
        assert "•" not in st


def test_nfl_data_provider_get_box_score():
    from screamsheet.providers.nfl_provider import NFLDataProvider

    mock_summary_payload = {
        "header": {
            "competitions": [
                {
                    "competitors": [
                        {
                            "homeAway": "away",
                            "team": {"displayName": "Pittsburgh Steelers", "abbreviation": "PIT"},
                            "score": 18,
                            "linescores": [{"value": 6}, {"value": 3}, {"value": 3}, {"value": 6}]
                        },
                        {
                            "homeAway": "home",
                            "team": {"displayName": "Atlanta Falcons", "abbreviation": "ATL"},
                            "score": 10,
                            "linescores": [{"value": 0}, {"value": 10}, {"value": 0}, {"value": 0}]
                        }
                    ]
                }
            ]
        },
        "boxscore": {
            "teams": [
                {
                    "team": {"displayName": "Pittsburgh Steelers"},
                    "statistics": [
                        {"name": "totalYards", "displayValue": "270"}
                    ]
                }
            ]
        },
        "leaders": []
    }

    with patch("requests.get") as mock_init_get:
        mock_init_get.return_value.json.return_value = {}
        mock_init_get.return_value.raise_for_status.return_value = None
        provider = NFLDataProvider()

    with patch.object(provider, "_find_event_id", return_value="401547412"), \
         patch("requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.json.return_value = mock_summary_payload
        mock_resp.raise_for_status.return_value = None
        mock_get.return_value = mock_resp

        box = provider.get_box_score(team_id=23, date=datetime(2024, 9, 8))
        assert box is not None
        assert box["away_team"] == "Pittsburgh Steelers"
        assert box["away_score"] == 18


def test_nfl_news_summarizer_configuration():
    from pathlib import Path
    from screamsheet.llm.summarizers import NFLNewsSummarizer
    from screamsheet.llm.config import DEFAULT_LLM_CONFIG

    summarizer = NFLNewsSummarizer(config=DEFAULT_LLM_CONFIG)
    assert summarizer._PROMPT_FILE == Path("nfl_news.txt")

    prompt_path = Path(__file__).parent.parent / "src" / "screamsheet" / "llm" / "prompts" / "nfl_news.txt"
    assert prompt_path.exists()
    content = prompt_path.read_text(encoding="utf-8")
    assert "120 and 140 words" in content


def test_news_articles_section_with_schedule():
    from screamsheet.renderers.news_articles import NewsArticlesSection

    mock_provider = MagicMock()
    mock_provider.get_articles.return_value = [
        {"slot": f"Section {i}", "entry": {"title": f"Article {i}", "summary": f"Summary {i}", "link": f"http://example.com/{i}"}}
        for i in range(1, 6)
    ]
    mock_provider.sanitize_articles.side_effect = lambda arts: arts

    sched = [
        "Denver Broncos @ Kansas City Chiefs: 8:15pm ET (ESPN, ABC)",
    ]
    sec = NewsArticlesSection(
        title="NFL News & Schedule",
        provider=mock_provider,
        max_articles=4,
        schedule_items=sched,
        schedule_title="Tonight's Broadcast",
    )
    with patch("screamsheet.llm.summary.NewsSummarizer.generate_summary", return_value="Mock summary."):
        sec.fetch_data()

    # When schedule_items is provided, it should slice to at most 3 articles
    assert len(sec.data) == 3

    rendered = sec.render()
    assert len(rendered) == 1  # Table flowable

    md = sec.render_markdown()
    assert "Tonight's Broadcast" in md
    assert "Denver Broncos @ Kansas City Chiefs: 8:15pm ET (ESPN, ABC)" in md


def test_nfl_screamsheet_integrates_day_of_schedule(tmp_path):
    out_pdf = str(tmp_path / "nfl_sunday.pdf")
    sunday_date = datetime(2026, 9, 13)

    mock_prov = MagicMock()
    mock_prov.get_all_teams_for_date.return_value = []
    mock_prov.get_standings.return_value = pd.DataFrame([
        {"conference": "AFC", "team": "Chiefs", "wins": 1, "losses": 0, "ties": 0, "winPercent": 1.0, "pointDifferential": 7, "divisionWinPercent": 1.0}
    ])
    mock_prov.get_injuries.return_value = []
    mock_prov.get_day_schedule.return_value = [
        {
            "away_team": "Tampa Bay Buccaneers",
            "home_team": "Cincinnati Bengals",
            "time_et": "1:00pm ET",
            "broadcast": "FOX",
            "schedule_line": "Tampa Bay Buccaneers @ Cincinnati Bengals: 1:00pm ET (FOX)",
        },
        {
            "away_team": "Denver Broncos",
            "home_team": "Kansas City Chiefs",
            "time_et": "8:15pm ET",
            "broadcast": "NBC",
            "schedule_line": "Denver Broncos @ Kansas City Chiefs: 8:15pm ET (NBC)",
        },
    ]

    with patch.object(NFLScreamsheet, "create_provider", return_value=mock_prov):
        sheet = NFLScreamsheet(
            output_filename=out_pdf,
            date=datetime(2026, 9, 12),
            display_date=sunday_date,
            favorite_teams=[(12, "Chiefs")],
        )
        sections = sheet.build_sections()
        assert len(sections) == 2  # Standings, NewsArticlesSection

        news_sec = sections[1]
        from screamsheet.renderers.news_articles import NewsArticlesSection
        assert isinstance(news_sec, NewsArticlesSection)
        assert news_sec.max_articles == 3
        assert len(news_sec.schedule_items) == 2
        # Verify favorite team is bolded in schedule line
        assert any("<b>" in item and "Chiefs" in item for item in news_sec.schedule_items)


def test_nfl_screamsheet_monday_recap_with_tonight_schedule(tmp_path):
    out_pdf = str(tmp_path / "nfl_monday.pdf")
    sunday_game_date = datetime(2026, 9, 13)
    monday_display_date = datetime(2026, 9, 14)

    mock_prov = MagicMock()
    mock_prov.get_all_teams_for_date.return_value = [(12, "Chiefs")]
    mock_prov.has_game.return_value = True
    mock_prov.get_game_scores.return_value = []
    mock_prov.get_standings.return_value = pd.DataFrame([
        {"conference": "AFC", "team": "Chiefs", "wins": 1, "losses": 0, "ties": 0, "winPercent": 1.0, "pointDifferential": 7, "divisionWinPercent": 1.0}
    ])
    mock_prov.get_box_score.return_value = {
        "away_team": "Chiefs",
        "away_abbrev": "KC",
        "away_score": 24,
        "away_linescores": ["7", "7", "3", "7"],
        "home_team": "Raiders",
        "home_abbrev": "LV",
        "home_score": 17,
        "home_linescores": ["3", "7", "7", "0"],
        "quarter_labels": ["1", "2", "3", "4"],
        "team_stats": [],
        "top_performers": [],
    }
    mock_prov.get_game_summary.return_value = "Chiefs won."
    mock_prov.get_day_schedule.return_value = [
        {
            "away_team": "Denver Broncos",
            "home_team": "Seattle Seahawks",
            "time_et": "8:15pm ET",
            "broadcast": "ESPN",
            "schedule_line": "Denver Broncos @ Seattle Seahawks: 8:15pm ET (ESPN)",
        }
    ]

    with patch.object(NFLScreamsheet, "create_provider", return_value=mock_prov):
        sheet = NFLScreamsheet(
            output_filename=out_pdf,
            date=sunday_game_date,
            display_date=monday_display_date,
            favorite_teams=[(12, "Chiefs")],
        )
        sections = sheet.build_sections()
        assert len(sections) == 3  # GameScoresSection, StandingsSection, BoxScoreSection

        scores_sec = sections[0]
        from screamsheet.renderers import GameScoresSection
        assert isinstance(scores_sec, GameScoresSection)
        assert len(scores_sec.upcoming_games) == 1
        assert "Denver Broncos @ Seattle Seahawks: 8:15pm ET (ESPN)" in scores_sec.upcoming_games[0]


def test_nfl_data_provider_get_day_schedule():
    from screamsheet.providers.nfl_provider import NFLDataProvider

    with patch("requests.get") as mock_init_get:
        mock_init_get.return_value.json.return_value = {}
        mock_init_get.return_value.raise_for_status.return_value = None
        provider = NFLDataProvider()

    mock_scoreboard_payload = {
        "events": [
            {
                "id": "401872931",
                "date": "2026-09-15T00:15Z",
                "competitions": [
                    {
                        "status": {"type": {"name": "STATUS_SCHEDULED"}},
                        "broadcasts": [{"names": ["ESPN", "ABC"]}],
                        "competitors": [
                            {"homeAway": "home", "team": {"displayName": "Kansas City Chiefs"}},
                            {"homeAway": "away", "team": {"displayName": "Denver Broncos"}},
                        ],
                    }
                ],
            }
        ]
    }

    with patch("requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.json.return_value = mock_scoreboard_payload
        mock_resp.raise_for_status.return_value = None
        mock_get.return_value = mock_resp

        # 2026-09-15T00:15Z is 8:15pm ET on 2026-09-14
        games = provider.get_day_schedule(date=datetime(2026, 9, 14))
        assert len(games) == 1
        assert games[0]["away_team"] == "Denver Broncos"
        assert games[0]["home_team"] == "Kansas City Chiefs"
        assert games[0]["time_et"] == "8:15pm ET"
        assert games[0]["broadcast"] == "ESPN, ABC"
        assert games[0]["schedule_line"] == "Denver Broncos @ Kansas City Chiefs: 8:15pm ET (ESPN, ABC)"


def test_nfl_news_provider_multi_source_clustering():
    from screamsheet.providers.nfl_news_provider import NFLNewsProvider

    espn_payload = {
        "articles": [
            {
                "headline": "Eagles sign star linebacker to contract extension",
                "description": "Philadelphia Eagles locked up their defensive leader on a multi-year deal.",
                "links": {"web": {"href": "https://www.espn.com/nfl/story/eagles-lb-extension"}},
                "published": "2026-09-14T15:00:00Z",
            }
        ]
    }
    nfl_rss_xml = """<?xml version="1.0" encoding="UTF-8" ?>
    <rss version="2.0"><channel>
      <item>
        <title>Eagles sign star linebacker to contract extension in Philadelphia</title>
        <link>https://www.nfl.com/news/eagles-lb-extension</link>
        <description>The Philadelphia Eagles agreed to a contract extension with their star linebacker.</description>
      </item>
    </channel></rss>
    """

    def fake_get(url: str, **kwargs):
        resp = MagicMock()
        resp.status_code = 200
        resp.raise_for_status.return_value = None
        if "site.api.espn.com" in url:
            resp.json.return_value = espn_payload
            resp.text = ""
        elif "nfl.com/rss" in url:
            resp.text = nfl_rss_xml
        else:
            resp.text = ""
        return resp

    provider = NFLNewsProvider(
        favorite_teams=["Philadelphia Eagles"],
        max_articles=1,
        sources=["espn_nfl", {"id": "nfl_com", "bonus": 25}],
    )
    with patch("requests.get", side_effect=fake_get):
        articles = provider.get_articles()
        sanitized = provider.sanitize_articles(articles)

    assert len(sanitized) == 1
    entry = sanitized[0]["entry"]
    assert "ESPN" in entry["sources"]
    assert "NFL.com" in entry["sources"]
    assert "ESPN" in entry["source"]
    assert "NFL.com" in entry["source"]
    assert len(entry["reports"]) == 2


def test_nfl_screamsheet_injury_isolated_to_thursday(mock_nfl_provider):
    """Verify NFLInjuriesComponent is ONLY included on Thursday."""
    from datetime import timedelta
    from screamsheet.components.nfl_injuries import NFLInjuriesComponent

    # 2024-09-09 is Monday, through 2024-09-15 Sunday
    start_monday = datetime(2024, 9, 9)
    with patch("screamsheet.sports.nfl.NFLDataProvider", return_value=mock_nfl_provider), \
         patch("screamsheet.sports.nfl.NFLNewsProvider") as mock_news_cls:
        for day_offset in range(7):
            cur_date = start_monday + timedelta(days=day_offset)
            sheet = NFLScreamsheet(
                output_filename=f"/tmp/test_nfl_{day_offset}.pdf",
                favorite_teams=[(21, "Philadelphia Eagles")],
                date=cur_date - timedelta(days=1),
                display_date=cur_date,
            )
            sections = sheet.build_sections()
            has_injury_comp = any(isinstance(s, NFLInjuriesComponent) for s in sections)
            passed_injury_focus = mock_news_cls.call_args.kwargs.get("injury_focus")
            if cur_date.weekday() == 3:  # Thursday
                assert has_injury_comp, f"Expected injury component on Thursday ({cur_date.strftime('%A')})"
                assert passed_injury_focus is True
            else:
                assert not has_injury_comp, f"Did not expect injury component on {cur_date.strftime('%A')}"
                assert passed_injury_focus is False


def test_nfl_news_provider_injury_focus():
    """Verify NFLNewsProvider with injury_focus=True strictly prioritizes injury stories."""
    from screamsheet.providers.nfl_news_provider import NFLNewsProvider

    mock_entries = [
        {
            "title": "Quarterback signs record five-year extension",
            "summary": "The team locked down their star quarterback with massive guarantees.",
            "link": "https://espn.com/story/contract",
            "source": "ESPN",
        },
        {
            "title": "Star receiver placed on injured reserve with hamstring strain",
            "summary": "He will miss at least four weeks following an MRI on his injured hamstring.",
            "link": "https://espn.com/story/injury-1",
            "source": "ESPN",
        },
        {
            "title": "Starting safety ruled out with knee injury and surgery scheduled",
            "summary": "He suffered a torn ligament and underwent successful surgery.",
            "link": "https://espn.com/story/injury-2",
            "source": "NFL.com",
        },
    ]

    provider = NFLNewsProvider(favorite_teams=["Philadelphia Eagles"], max_articles=2, injury_focus=True)

    with patch.object(provider, "_fetch_all_source_entries", return_value=mock_entries) if hasattr(provider, "_fetch_all_source_entries") else patch.object(provider, "_get_active_sources", return_value=[]):
        with patch.object(provider, "_score_and_cluster_entries") as mock_cluster:
            mock_cluster.return_value = [
                {"slot": "Section 1", "entry": mock_entries[1]},
                {"slot": "Section 2", "entry": mock_entries[2]},
            ]
            # Test direct is_injury_article logic
            assert NFLNewsProvider.is_injury_article(mock_entries[0]) is False
            assert NFLNewsProvider.is_injury_article(mock_entries[1]) is True
            assert NFLNewsProvider.is_injury_article(mock_entries[2]) is True


def test_nfl_data_provider_get_standings_handles_stats_without_value():
    """ESPN late-season standings include clinch/elimination date entries with displayValue only (no 'value')."""
    from screamsheet.providers.nfl_provider import NFLDataProvider

    with patch("requests.get") as mock_init_get:
        mock_init_get.return_value.json.return_value = {}
        mock_init_get.return_value.raise_for_status.return_value = None
        provider = NFLDataProvider()

    provider.current_season = 2026
    provider.current_week = {"SeasonValue": 2, "WeekValue": 15}

    teams_payload = {
        "sports": [
            {
                "leagues": [
                    {
                        "teams": [
                            {"team": {"id": "21", "displayName": "Philadelphia Eagles"}},
                            {"team": {"id": "12", "displayName": "Kansas City Chiefs"}},
                        ]
                    }
                ]
            }
        ]
    }
    nfc_payload = {
        "standings": [
            {
                "team": {"$ref": "http://sports.core.api.espn.com/v2/sports/football/leagues/nfl/seasons/2026/teams/21"},
                "records": [
                    {
                        "stats": [
                            {"name": "wins", "value": 12.0, "displayValue": "12"},
                            {"name": "losses", "value": 1.0, "displayValue": "1"},
                            {"name": "ties", "value": 0.0, "displayValue": "0"},
                            {"name": "winPercent", "value": 0.9230769, "displayValue": ".923"},
                            {"name": "pointDifferential", "value": 138.0, "displayValue": "+138"},
                            {"name": "divisionWinPercent", "value": 1.0, "displayValue": "1.000"},
                            {"name": "clinchDivisionDate", "displayValue": "2026-12-13"},
                            {"name": "clinchPlayoffDate", "displayValue": "2026-12-13"},
                        ]
                    }
                ],
            }
        ]
    }
    afc_payload = {
        "standings": [
            {
                "team": {"$ref": "http://sports.core.api.espn.com/v2/sports/football/leagues/nfl/seasons/2026/teams/12"},
                "records": [
                    {
                        "stats": [
                            {"name": "wins", "value": 10.0, "displayValue": "10"},
                            {"name": "losses", "value": 3.0, "displayValue": "3"},
                            {"name": "ties", "value": 0.0, "displayValue": "0"},
                            {"name": "winPercent", "displayValue": ".769"},
                            {"name": "pointDifferential", "value": 64.0, "displayValue": "+64"},
                            {"name": "eliminatedDate", "displayValue": "2026-12-06"},
                            {"displayValue": "malformed-no-name"},
                        ]
                    }
                ],
            }
        ]
    }

    def fake_get(url: str, **kwargs):
        resp = MagicMock()
        resp.raise_for_status.return_value = None
        if url.endswith("/teams"):
            resp.json.return_value = teams_payload
        elif "/groups/7/standings/0" in url:
            resp.json.return_value = nfc_payload
        elif "/groups/8/standings/0" in url:
            resp.json.return_value = afc_payload
        else:
            resp.json.return_value = {}
        return resp

    with patch("requests.get", side_effect=fake_get):
        df = provider.get_standings()

    assert len(df) == 2
    eagles = df[df["team"] == "Philadelphia Eagles"].iloc[0]
    assert eagles["conference"] == "NFC"
    assert eagles["wins"] == 12
    assert eagles["losses"] == 1
    assert eagles["ties"] == 0
    assert pytest.approx(eagles["winPercent"], rel=1e-4) == 0.9230769

    chiefs = df[df["team"] == "Kansas City Chiefs"].iloc[0]
    assert chiefs["conference"] == "AFC"
    assert chiefs["wins"] == 10
    assert pytest.approx(chiefs["winPercent"], rel=1e-3) == 0.769


def test_nfl_saturday_recaps_friday_game_and_prioritizes_favorite_team(tmp_path, mock_nfl_provider):
    """Saturday sheet ditches news and features favorite team's Friday game (e.g. Christmas Packers vs Bears)."""
    from screamsheet.components.box_score import NFLBoxScoreComponent
    from screamsheet.components.game_scores import NFLGameScoresComponent
    from screamsheet.components.news import NFLNewsComponent

    pdf_path = str(tmp_path / "nfl_saturday_christmas_recap.pdf")
    friday_game_date = datetime(2026, 12, 25)
    saturday_display_date = datetime(2026, 12, 26)

    mock_nfl_provider.get_all_teams_for_date.return_value = [
        (2, "Buffalo Bills"),
        (7, "Denver Broncos"),
        (9, "Green Bay Packers"),
        (3, "Chicago Bears"),
        (14, "Los Angeles Rams"),
        (26, "Seattle Seahawks"),
    ]
    mock_nfl_provider.get_day_schedule.return_value = [
        {
            "away_team": "Cincinnati Bengals",
            "home_team": "Indianapolis Colts",
            "time_et": "4:30pm ET",
            "broadcast": "NFLN",
            "schedule_line": "Cincinnati Bengals @ Indianapolis Colts: 4:30pm ET (NFLN)",
        }
    ]

    with patch("screamsheet.sports.nfl.NFLDataProvider", return_value=mock_nfl_provider):
        sheet = NFLScreamsheet(
            output_filename=pdf_path,
            favorite_teams=[(21, "Philadelphia Eagles"), (9, "Green Bay Packers")],
            date=friday_game_date,
            display_date=saturday_display_date,
        )
        assert sheet.strategy == NFLDayStrategy.WEEKEND_PREP
        sections = sheet.build_sections()
        assert sheet.get_subtitle() == "Friday Game Recaps"

        # News is ditched; scores + standings on front, Packers Box Score on back
        assert not any(isinstance(s, NFLNewsComponent) for s in sections)
        scores_sec = next(s for s in sections if isinstance(s, NFLGameScoresComponent))
        assert scores_sec.upcoming_games == ["Cincinnati Bengals @ Indianapolis Colts: 4:30pm ET (NFLN)"]

        box_sec = next(s for s in sections if isinstance(s, NFLBoxScoreComponent))
        assert box_sec.team_id == 9
        assert box_sec.title == "Green Bay Packers Box Score"
        assert box_sec.is_primary_favorite is False
        assert box_sec.page_slot == "back"

        sheet.generate()
        assert os.path.exists(pdf_path)
        assert os.path.getsize(pdf_path) > 0


def test_nfl_sunday_recaps_saturday_game_even_without_favorite(tmp_path, mock_nfl_provider):
    """Sunday sheet ditches news and features a Saturday game when games were played Saturday."""
    from screamsheet.components.box_score import NFLBoxScoreComponent
    from screamsheet.components.game_scores import NFLGameScoresComponent
    from screamsheet.components.news import NFLNewsComponent

    pdf_path = str(tmp_path / "nfl_sunday_after_saturday_games.pdf")
    saturday_game_date = datetime(2026, 12, 26)
    sunday_display_date = datetime(2026, 12, 27)

    mock_nfl_provider.get_all_teams_for_date.return_value = [
        (4, "Cincinnati Bengals"),
        (11, "Indianapolis Colts"),
    ]
    mock_nfl_provider.get_day_schedule.return_value = []

    with patch("screamsheet.sports.nfl.NFLDataProvider", return_value=mock_nfl_provider):
        sheet = NFLScreamsheet(
            output_filename=pdf_path,
            favorite_teams=[(21, "Philadelphia Eagles"), (9, "Green Bay Packers")],
            date=saturday_game_date,
            display_date=sunday_display_date,
        )
        assert sheet.strategy == NFLDayStrategy.GAMEDAY_CARD
        sections = sheet.build_sections()
        assert sheet.get_subtitle() == "Saturday Game Recaps"

        assert any(isinstance(s, NFLGameScoresComponent) for s in sections)
        assert not any(isinstance(s, NFLNewsComponent) for s in sections)
        box_sec = next(s for s in sections if isinstance(s, NFLBoxScoreComponent))
        assert box_sec.team_id in (4, 11)
        assert box_sec.page_slot == "back"


def test_nfl_provider_completed_games_filter():
    """has_game and get_all_teams_for_date only count completed (STATUS_FINAL) games."""
    from screamsheet.providers.nfl_provider import NFLDataProvider

    with patch("requests.get") as mock_init_get:
        mock_init_get.return_value.json.return_value = {}
        mock_init_get.return_value.raise_for_status.return_value = None
        provider = NFLDataProvider()

    sample_scores = [
        {
            "gameId": "1",
            "away_team": "Green Bay Packers",
            "away_team_id": 9,
            "home_team": "Chicago Bears",
            "home_team_id": 3,
            "status": "STATUS_FINAL",
        },
        {
            "gameId": "2",
            "away_team": "Philadelphia Eagles",
            "away_team_id": 21,
            "home_team": "Dallas Cowboys",
            "home_team_id": 6,
            "status": "STATUS_SCHEDULED",
        },
    ]

    with patch.object(provider, "get_game_scores", return_value=sample_scores), \
         patch.object(provider, "_get_team_name_lookup", return_value={9: "Green Bay Packers", 3: "Chicago Bears", 21: "Philadelphia Eagles", 6: "Dallas Cowboys"}):
        assert provider.has_game(9, datetime(2026, 12, 25)) is True
        assert provider.has_game(21, datetime(2026, 12, 25)) is False
        assert provider.get_all_teams_for_date(datetime(2026, 12, 25)) == [
            (3, "Chicago Bears"),
            (9, "Green Bay Packers"),
        ]







