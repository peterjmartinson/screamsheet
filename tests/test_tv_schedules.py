"""Unit tests for MLB, NHL, NBA, MLS, and NFL TV broadcast schedules."""
from __future__ import annotations

from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

from screamsheet.components import (
    ComponentRegistry,
    MLBGameScoresComponent,
    MLBTVScheduleComponent,
    MLSTVScheduleComponent,
    NBATVScheduleComponent,
    NFLTVScheduleComponent,
    NHLTVScheduleComponent,
    TVScheduleComponent,
)
from screamsheet.components.tv_schedule import filter_and_format_schedule
from screamsheet.news.mlb_news import MLBNewsScreamsheet
from screamsheet.news.mlb_trade_rumors import MLBTradeRumorsScreamsheet
from screamsheet.news.nhl_news import NHLNewsScreamsheet
from screamsheet.order import ComponentSpec
from screamsheet.providers.mlb_provider import MLBDataProvider
from screamsheet.providers.mls_provider import MLSDataProvider
from screamsheet.providers.nba_provider import NBADataProvider
from screamsheet.providers.nhl_provider import NHLDataProvider
from screamsheet.runner import _build_component_from_spec
from screamsheet.sports.mlb import MLBScreamsheet
from screamsheet.sports.mls import MLSScreamsheet
from screamsheet.sports.nba import NBAScreamsheet
from screamsheet.sports.nhl import NHLScreamsheet


# ---------------------------------------------------------------------------
# Provider get_day_schedule() tests
# ---------------------------------------------------------------------------


class TestProviderGetDaySchedule:
    def test_mlb_get_day_schedule_parses_local_and_national_tv(self):
        payload = {
            "dates": [
                {
                    "games": [
                        {
                            "gamePk": 777001,
                            "gameDate": "2025-07-04T17:05:00Z",
                            "status": {"detailedState": "Scheduled"},
                            "teams": {
                                "away": {"team": {"id": 113, "name": "Cincinnati Reds"}},
                                "home": {"team": {"id": 143, "name": "Philadelphia Phillies"}},
                            },
                            "broadcasts": [
                                {"name": "NBCSP", "type": "TV", "language": "en", "isNational": False, "homeAway": "home"},
                                {"name": "FanDuel Sports Network Ohio", "type": "TV", "language": "en", "isNational": False, "homeAway": "away"},
                                {"name": "94 WIP", "type": "FM", "language": "en", "isNational": False, "homeAway": "home"},
                                {"name": "MLBN (out-of-market only)", "type": "TV", "language": "en", "isNational": True, "homeAway": "home"},
                            ],
                        },
                        {
                            "gamePk": 777002,
                            "gameDate": "2025-07-04T18:20:00Z",
                            "status": {"detailedState": "Scheduled"},
                            "teams": {
                                "away": {"team": {"id": 138, "name": "St. Louis Cardinals"}},
                                "home": {"team": {"id": 112, "name": "Chicago Cubs"}},
                            },
                            "broadcasts": [
                                {"name": "Apple TV", "type": "TV", "language": "en", "isNational": True, "homeAway": "home"},
                                {"name": "Apple TV", "type": "TV", "language": "en", "isNational": True, "homeAway": "away"},
                            ],
                        },
                        {
                            "gamePk": 777003,
                            "gameDate": "2025-07-04T20:10:00Z",
                            "status": {"detailedState": "Scheduled"},
                            "teams": {
                                "away": {"team": {"id": 139, "name": "Tampa Bay Rays"}},
                                "home": {"team": {"id": 142, "name": "Minnesota Twins"}},
                            },
                            "broadcasts": [
                                {"name": "Twins.TV Presented by Progressive", "type": "TV", "language": "en", "isNational": False, "homeAway": "home"},
                            ],
                        },
                        {
                            "gamePk": 777004,
                            "gameDate": "2025-07-04T21:00:00Z",
                            "status": {"detailedState": "Postponed"},
                            "teams": {
                                "away": {"team": {"id": 147, "name": "New York Yankees"}},
                                "home": {"team": {"id": 121, "name": "New York Mets"}},
                            },
                            "broadcasts": [],
                        },
                    ]
                }
            ]
        }

        provider = MLBDataProvider()
        with patch("requests.get") as mock_get:
            resp = MagicMock()
            resp.json.return_value = payload
            resp.raise_for_status.return_value = None
            mock_get.return_value = resp

            games = provider.get_day_schedule(datetime(2025, 7, 4))

        assert len(games) == 3  # Postponed game excluded
        g0 = games[0]
        assert g0["away_team"] == "Cincinnati Reds"
        assert g0["home_team"] == "Philadelphia Phillies"
        assert g0["time_et"] == "1:05pm ET"
        assert g0["is_national"] is False  # MLBN out-of-market does not mark as national
        assert g0["local_broadcasts"] == {"home": ["NBCSP"], "away": ["FanDuel Sports Network Ohio"]}
        assert "94 WIP" not in g0["broadcasts"]

        g1 = games[1]
        assert g1["is_national"] is True
        assert g1["national_broadcasts"] == ["Apple TV"]
        assert g1["broadcast"] == "Apple TV"

        g2 = games[2]
        assert g2["local_broadcasts"]["home"] == ["Twins.TV"]

    def test_nhl_get_day_schedule_separates_us_national_and_local(self):
        payload = {
            "gameWeek": [
                {
                    "date": "2025-11-20",
                    "games": [
                        {
                            "id": 2025020301,
                            "startTimeUTC": "2025-11-21T00:00:00Z",
                            "awayTeam": {"id": 19, "placeName": {"default": "St. Louis"}, "commonName": {"default": "Blues"}},
                            "homeTeam": {"id": 4, "placeName": {"default": "Philadelphia"}, "commonName": {"default": "Flyers"}},
                            "tvBroadcasts": [
                                {"market": "A", "countryCode": "US", "network": "FDSNMW"},
                                {"market": "H", "countryCode": "US", "network": "NBCSP"},
                            ],
                        },
                        {
                            "id": 2025020302,
                            "startTimeUTC": "2025-11-21T00:30:00Z",
                            "awayTeam": {"id": 22, "placeName": {"default": "Edmonton"}, "commonName": {"default": "Oilers"}},
                            "homeTeam": {"id": 14, "placeName": {"default": "Tampa Bay"}, "commonName": {"default": "Lightning"}},
                            "tvBroadcasts": [
                                {"market": "N", "countryCode": "US", "network": "ESPN+"},
                                {"market": "N", "countryCode": "US", "network": "HULU"},
                                {"market": "N", "countryCode": "CA", "network": "SN"},
                            ],
                        },
                        {
                            "id": 2025020303,
                            "startTimeUTC": "2025-11-21T00:00:00Z",
                            "awayTeam": {"id": 29, "placeName": {"default": "Columbus"}, "commonName": {"default": "Blue Jackets"}},
                            "homeTeam": {"id": 10, "placeName": {"default": "Toronto"}, "commonName": {"default": "Maple Leafs"}},
                            "tvBroadcasts": [
                                {"market": "H", "countryCode": "CA", "network": "TSN4"},
                                {"market": "A", "countryCode": "US", "network": "FDSNOH"},
                            ],
                        },
                    ],
                }
            ]
        }

        provider = NHLDataProvider()
        with patch("requests.get") as mock_get:
            resp = MagicMock()
            resp.json.return_value = payload
            resp.raise_for_status.return_value = None
            mock_get.return_value = resp

            games = provider.get_day_schedule(datetime(2025, 11, 20))

        assert len(games) == 3
        flyers = next(g for g in games if g["home_team"] == "Philadelphia Flyers")
        assert flyers["time_et"] == "7:00pm ET"
        assert flyers["is_national"] is False
        assert flyers["local_broadcasts"] == {"home": ["NBCSP"], "away": ["FDSNMW"]}

        oilers = next(g for g in games if g["away_team"] == "Edmonton Oilers")
        assert oilers["is_national"] is True
        assert oilers["national_broadcasts"] == ["ESPN+", "HULU"]  # CA 'SN' not US national

        leafs = next(g for g in games if g["home_team"] == "Toronto Maple Leafs")
        assert leafs["local_broadcasts"]["home"] == ["TSN4"]
        assert leafs["local_broadcasts"]["away"] == ["FDSNOH"]

    def test_nba_get_day_schedule_filters_league_pass_and_extracts_rsns(self):
        payload = {
            "events": [
                {
                    "id": "401810001",
                    "date": "2025-11-21T01:00Z",
                    "competitions": [
                        {
                            "broadcasts": [
                                {"market": "home", "names": ["FanDuel SN WI"]},
                                {"market": "away", "names": ["NBC Sports Phil +", "NBA League Pass"]},
                            ],
                            "competitors": [
                                {"homeAway": "home", "id": "15", "team": {"id": "15", "displayName": "Milwaukee Bucks"}},
                                {"homeAway": "away", "id": "20", "team": {"id": "20", "displayName": "Philadelphia 76ers"}},
                            ],
                        }
                    ],
                },
                {
                    "id": "401810002",
                    "date": "2025-11-21T01:00Z",
                    "competitions": [
                        {
                            "broadcasts": [
                                {"market": "away", "names": ["FanDuel SN SE"]},
                                {"market": "national", "names": ["NBA TV"]},
                                {"market": "home", "names": ["FanDuel SN SW"]},
                            ],
                            "competitors": [
                                {"homeAway": "home", "id": "24", "team": {"id": "24", "displayName": "San Antonio Spurs"}},
                                {"homeAway": "away", "id": "1", "team": {"id": "1", "displayName": "Atlanta Hawks"}},
                            ],
                        }
                    ],
                },
            ]
        }

        provider = NBADataProvider()
        with patch("screamsheet.providers.nba_provider._call_espn_endpoint", return_value=payload):
            games = provider.get_day_schedule(datetime(2025, 11, 20))

        assert len(games) == 2
        sixers = next(g for g in games if g["away_team"] == "Philadelphia 76ers")
        assert sixers["time_et"] == "8:00pm ET"
        assert sixers["away_team_id"] == 1610612755
        assert sixers["is_national"] is False
        assert sixers["local_broadcasts"] == {"home": ["FanDuel SN WI"], "away": ["NBC Sports Phil +"]}
        assert "NBA League Pass" not in sixers["broadcasts"]

        spurs = next(g for g in games if g["home_team"] == "San Antonio Spurs")
        assert spurs["is_national"] is True
        assert spurs["national_broadcasts"] == ["NBA TV"]

    def test_mls_get_day_schedule_distinguishes_linear_tv_from_season_pass(self):
        payload = {
            "events": [
                {
                    "id": "7001",
                    "date": "2025-07-05T23:15Z",
                    "competitions": [
                        {
                            "broadcasts": [{"market": "national", "names": ["FS1", "FOX Deportes", "MLS Season Pass"]}],
                            "competitors": [
                                {"homeAway": "home", "team": {"id": "21300", "displayName": "Charlotte FC"}},
                                {"homeAway": "away", "team": {"id": "12011", "displayName": "Orlando City SC"}},
                            ],
                        }
                    ],
                },
                {
                    "id": "7002",
                    "date": "2025-07-06T00:30Z",
                    "competitions": [
                        {
                            "broadcasts": [{"market": "national", "names": ["MLS Season Pass"]}],
                            "competitors": [
                                {"homeAway": "home", "team": {"id": "18986", "displayName": "Nashville SC"}},
                                {"homeAway": "away", "team": {"id": "10739", "displayName": "Philadelphia Union"}},
                            ],
                        }
                    ],
                },
            ]
        }

        provider = MLSDataProvider()
        with patch("screamsheet.providers.mls_provider._call_espn_endpoint", return_value=payload):
            games = provider.get_day_schedule(datetime(2025, 7, 5))

        assert len(games) == 2
        fs1_game = games[0]
        assert fs1_game["is_national"] is True
        assert fs1_game["national_broadcasts"] == ["FS1", "FOX Deportes"]
        assert fs1_game["time_et"] == "7:15pm ET"

        union_game = games[1]
        assert union_game["is_national"] is False
        assert union_game["broadcast"] == "MLS Season Pass"
        assert union_game["time_et"] == "8:30pm ET"


# ---------------------------------------------------------------------------
# filter_and_format_schedule() tests
# ---------------------------------------------------------------------------


class TestFilterAndFormatSchedule:
    def test_default_shows_favorite_local_channel_plus_national_games(self):
        raw_games = [
            {
                "away_team": "Boston Red Sox",
                "home_team": "Washington Nationals",
                "away_team_id": 111,
                "home_team_id": 120,
                "time_et": "11:05am ET",
                "broadcasts": ["MASN", "NESN"],
                "broadcast": "MASN, NESN",
                "national_broadcasts": [],
                "local_broadcasts": {"home": ["MASN"], "away": ["NESN"]},
                "is_national": False,
            },
            {
                "away_team": "St. Louis Cardinals",
                "home_team": "Chicago Cubs",
                "away_team_id": 138,
                "home_team_id": 112,
                "time_et": "2:20pm ET",
                "broadcasts": ["Apple TV", "Marquee", "FDSNMW"],
                "broadcast": "Apple TV, Marquee, FDSNMW",
                "national_broadcasts": ["Apple TV"],
                "local_broadcasts": {"home": ["Marquee"], "away": ["FDSNMW"]},
                "is_national": True,
            },
            {
                "away_team": "Cincinnati Reds",
                "home_team": "Philadelphia Phillies",
                "away_team_id": 113,
                "home_team_id": 143,
                "time_et": "1:05pm ET",
                "broadcasts": ["NBCSP", "FanDuel Sports Network Ohio"],
                "broadcast": "NBCSP, FanDuel Sports Network Ohio",
                "national_broadcasts": [],
                "local_broadcasts": {"home": ["NBCSP"], "away": ["FanDuel Sports Network Ohio"]},
                "is_national": False,
            },
        ]

        lines = filter_and_format_schedule(
            raw_games,
            favorite_teams=[(143, "Philadelphia Phillies")],
            include_all_games=False,
        )

        # Favorite comes first with ONLY its local channel, bolded; non-fav national follows with national only
        assert len(lines) == 2
        assert lines[0] == "<b>Cincinnati Reds @ Philadelphia Phillies: 1:05pm ET (NBCSP)</b>"
        assert lines[1] == "St. Louis Cardinals @ Chicago Cubs: 2:20pm ET (Apple TV)"

        # include_all_games=True includes the non-favorite non-national game too
        all_lines = filter_and_format_schedule(
            raw_games,
            favorite_teams=[(143, "Philadelphia Phillies")],
            include_all_games=True,
        )
        assert len(all_lines) == 3
        assert any("Boston Red Sox @ Washington Nationals: 11:05am ET (MASN, NESN)" in l for l in all_lines)

    def test_matches_short_news_team_names(self):
        raw_games = [
            {
                "away_team": "St. Louis Blues",
                "home_team": "Philadelphia Flyers",
                "time_et": "7:00pm ET",
                "broadcasts": ["NBCSP", "FDSNMW"],
                "broadcast": "NBCSP, FDSNMW",
                "national_broadcasts": [],
                "local_broadcasts": {"home": ["NBCSP"], "away": ["FDSNMW"]},
                "is_national": False,
            },
            {
                "away_team": "Charlotte Hornets",
                "home_team": "Atlanta Hawks",
                "time_et": "7:30pm ET",
                "broadcasts": ["FDSNSE"],
                "broadcast": "FDSNSE",
                "national_broadcasts": [],
                "local_broadcasts": {"home": ["FDSNSE"], "away": []},
                "is_national": False,
            },
        ]
        lines = filter_and_format_schedule(raw_games, favorite_teams=["Flyers"])
        assert lines == ["<b>St. Louis Blues @ Philadelphia Flyers: 7:00pm ET (NBCSP)</b>"]

        # Short substrings ("LA" inside Philadelphia/Atlanta, "Nets" inside Hornets) must NOT false-match
        assert filter_and_format_schedule(raw_games, favorite_teams=["LA"]) == []
        assert filter_and_format_schedule(raw_games, favorite_teams=["Nets"]) == []

    def test_escapes_ampersands_for_reportlab_and_unescapes_in_markdown(self):
        provider = MagicMock()
        provider.get_day_schedule.return_value = [
            {
                "away_team": "Cincinnati Reds",
                "home_team": "Pittsburgh Pirates",
                "away_team_id": 113,
                "home_team_id": 134,
                "time_et": "6:40pm ET",
                "broadcasts": ["AT&T SportsNet", "SNY & MSG"],
                "broadcast": "AT&T SportsNet, SNY & MSG",
                "national_broadcasts": [],
                "local_broadcasts": {"home": ["AT&T SportsNet"], "away": ["SNY & MSG"]},
                "is_national": False,
            }
        ]
        comp = MLBTVScheduleComponent(
            provider=provider,
            display_date=datetime(2026, 7, 4),
            favorite_teams=[(134, "Pittsburgh Pirates")],
        )
        flowables = comp.render()
        assert len(flowables) >= 2
        md = comp.render_markdown()
        assert "(AT&T SportsNet)" in md
        assert "&amp;" not in md

    def test_fallback_to_all_games_when_no_favorites_and_no_national(self):
        raw_games = [
            {
                "away_team": "Philadelphia Union",
                "home_team": "Nashville SC",
                "time_et": "8:30pm ET",
                "broadcasts": ["MLS Season Pass"],
                "broadcast": "MLS Season Pass",
                "national_broadcasts": [],
                "local_broadcasts": {"home": [], "away": []},
                "is_national": False,
            }
        ]
        lines = filter_and_format_schedule(raw_games, favorite_teams=[], include_all_games=False)
        assert lines == ["Philadelphia Union @ Nashville SC: 8:30pm ET (MLS Season Pass)"]


# ---------------------------------------------------------------------------
# Component Registry, Runner, and Rendering tests
# ---------------------------------------------------------------------------


class TestTVScheduleComponentsAndRunner:
    @pytest.mark.parametrize(
        "key,expected_cls",
        [
            ("nfl_tv_schedule", NFLTVScheduleComponent),
            ("mlb_tv_schedule", MLBTVScheduleComponent),
            ("nhl_tv_schedule", NHLTVScheduleComponent),
            ("nba_tv_schedule", NBATVScheduleComponent),
            ("mls_tv_schedule", MLSTVScheduleComponent),
        ],
    )
    def test_all_tv_schedule_components_registered(self, key, expected_cls):
        assert ComponentRegistry.get(key) is expected_cls
        assert issubclass(expected_cls, TVScheduleComponent)

    def test_runner_sets_display_date_to_today_for_tv_schedule(self):
        today = datetime(2026, 7, 4)
        comp = _build_component_from_spec(
            ComponentSpec(
                type="mlb_tv_schedule",
                teams=["Philadelphia Phillies"],
                options={"include_all_games": True},
            ),
            today=today,
        )
        assert isinstance(comp, MLBTVScheduleComponent)
        assert comp.display_date == today
        assert comp._get_target_schedule_date() == today
        assert comp.include_all_games is True

    def test_singular_title_and_two_column_render(self):
        provider = MagicMock()
        provider.get_day_schedule.return_value = [
            {
                "away_team": "Cincinnati Reds",
                "home_team": "Philadelphia Phillies",
                "time_et": "1:05pm ET",
                "broadcasts": ["NBCSP"],
                "broadcast": "NBCSP",
                "national_broadcasts": [],
                "local_broadcasts": {"home": ["NBCSP"], "away": []},
                "is_national": False,
            }
        ]
        comp = MLBTVScheduleComponent(
            provider=provider,
            display_date=datetime(2026, 7, 4),
            favorite_teams=[(143, "Philadelphia Phillies")],
        )
        comp.fetch_data()
        assert comp.title == "Tonight's MLB Broadcast"
        md = comp.render_markdown()
        assert "### Tonight's MLB Broadcast" in md
        assert "**Cincinnati Reds @ Philadelphia Phillies: 1:05pm ET (NBCSP)**" in md

        # Verify 2-column rendering when > 5 items
        comp_many = MLBTVScheduleComponent(
            provider=MagicMock(),
            schedule_items=[f"Team A{i} @ Team B{i}: 7:00pm ET (ESPN)" for i in range(8)],
        )
        flowables = comp_many.render(max_width=540)
        from reportlab.platypus import Table
        assert any(isinstance(f, Table) for f in flowables)


# ---------------------------------------------------------------------------
# Built-in Sports & News Screamsheets integration tests
# ---------------------------------------------------------------------------


class TestBuiltInSheetsTVScheduleIntegration:
    @pytest.mark.parametrize(
        "sheet_cls,favs",
        [
            (MLBScreamsheet, [(143, "Philadelphia Phillies")]),
            (NHLScreamsheet, [(4, "Philadelphia Flyers")]),
            (NBAScreamsheet, [(1610612755, "Philadelphia 76ers")]),
            (MLSScreamsheet, [(10739, "Philadelphia Union")]),
        ],
    )
    def test_sports_screamsheet_wires_lazy_upcoming_schedule(self, sheet_cls, favs):
        sheet = sheet_cls(
            "out.pdf",
            date=datetime(2026, 7, 3),
            display_date=datetime(2026, 7, 4),
            favorite_teams=favs,
        )
        comp = sheet.create_game_scores_component()
        assert comp.include_upcoming_schedule is True
        assert comp.display_date == datetime(2026, 7, 4)
        assert comp.favorite_teams == favs

    def test_game_scores_component_lazily_fetches_and_renders_multiple_broadcasts(self):
        provider = MagicMock()
        provider.get_game_scores.return_value = [
            {"away_team": "Mets", "away_score": 2, "home_team": "Phillies", "home_score": 5, "status": "Final"}
        ]
        provider.get_day_schedule.return_value = [
            {
                "away_team": "Cincinnati Reds",
                "home_team": "Philadelphia Phillies",
                "away_team_id": 113,
                "home_team_id": 143,
                "time_et": "1:05pm ET",
                "broadcasts": ["NBCSP", "FanDuel SN OH"],
                "broadcast": "NBCSP, FanDuel SN OH",
                "national_broadcasts": [],
                "local_broadcasts": {"home": ["NBCSP"], "away": ["FanDuel SN OH"]},
                "is_national": False,
            },
            {
                "away_team": "St. Louis Cardinals",
                "home_team": "Chicago Cubs",
                "away_team_id": 138,
                "home_team_id": 112,
                "time_et": "2:20pm ET",
                "broadcasts": ["Apple TV"],
                "broadcast": "Apple TV",
                "national_broadcasts": ["Apple TV"],
                "local_broadcasts": {"home": [], "away": []},
                "is_national": True,
            },
        ]

        comp = MLBGameScoresComponent(
            provider=provider,
            date=datetime(2026, 7, 3),
            display_date=datetime(2026, 7, 4),
            favorite_teams=[(143, "Philadelphia Phillies")],
            include_upcoming_schedule=True,
        )
        flowables = comp.render()
        assert len(flowables) > 1
        md = comp.render_markdown()
        assert "### Today's Broadcasts" in md
        assert "**Cincinnati Reds @ Philadelphia Phillies: 1:05pm ET (NBCSP)**" in md
        assert "St. Louis Cardinals @ Chicago Cubs: 2:20pm ET (Apple TV)" in md
        provider.get_day_schedule.assert_called_once_with(datetime(2026, 7, 4))

    def test_game_scores_component_has_content_when_only_upcoming_broadcasts_exist(self):
        provider = MagicMock()
        provider.get_game_scores.return_value = []
        provider.get_day_schedule.return_value = [
            {
                "away_team": "Cincinnati Reds",
                "home_team": "Philadelphia Phillies",
                "time_et": "4:05pm ET",
                "broadcasts": ["NBCSP"],
                "broadcast": "NBCSP",
                "national_broadcasts": [],
                "local_broadcasts": {"home": ["NBCSP"], "away": []},
                "is_national": False,
            }
        ]
        comp = MLBGameScoresComponent(
            provider=provider,
            date=datetime(2026, 3, 25),
            display_date=datetime(2026, 3, 26),
            favorite_teams=[(143, "Philadelphia Phillies")],
            include_upcoming_schedule=True,
        )
        assert comp.has_content() is True
        assert len(comp.render()) > 0
        md = comp.render_markdown()
        assert "**Tonight:** **Cincinnati Reds @ Philadelphia Phillies: 4:05pm ET (NBCSP)**" in md

    @pytest.mark.parametrize(
        "sheet_cls,expected_provider_cls",
        [
            (MLBNewsScreamsheet, MLBDataProvider),
            (NHLNewsScreamsheet, NHLDataProvider),
            (MLBTradeRumorsScreamsheet, MLBDataProvider),
        ],
    )
    def test_news_screamsheets_wire_lazy_schedule_on_back_section(self, sheet_cls, expected_provider_cls):
        sheet = sheet_cls("out.pdf", favorite_teams=["Phillies", "Flyers"], include_weather=False)
        sections = sheet.build_sections()
        assert len(sections) == 2
        back = sections[1]
        assert isinstance(back.schedule_provider, expected_provider_cls)
        assert back.schedule_items == []  # Lazy — not fetched during build_sections()

    def test_news_component_render_then_render_markdown_does_not_refetch_on_zero_articles(self):
        from screamsheet.components.news import MLBNewsComponent

        news_provider = MagicMock()
        news_provider.get_articles.return_value = []
        sched_provider = MagicMock()
        sched_provider.get_day_schedule.return_value = [
            {
                "away_team": "Cincinnati Reds",
                "home_team": "Pittsburgh Pirates",
                "time_et": "6:40pm ET",
                "broadcasts": ["AT&T SportsNet"],
                "broadcast": "AT&T SportsNet",
                "national_broadcasts": [],
                "local_broadcasts": {"home": ["AT&T SportsNet"], "away": []},
                "is_national": False,
            }
        ]
        comp = MLBNewsComponent(
            provider=news_provider,
            schedule_provider=sched_provider,
            schedule_date=datetime(2026, 7, 4),
            schedule_favorite_teams=["Pirates"],
        )
        assert len(comp.render()) > 0
        md = comp.render_markdown()
        assert "AT&T SportsNet" in md
        assert "&amp;" not in md
        assert news_provider.get_articles.call_count == 1
        assert sched_provider.get_day_schedule.call_count == 1
