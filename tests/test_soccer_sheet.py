"""Unit tests for SoccerScreamsheet, components, factory, and runner integration."""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest

from screamsheet.components.box_score.soccer import SoccerBoxScoreComponent
from screamsheet.components.game_scores.soccer import SoccerGameScoresComponent
from screamsheet.components.standings.soccer import SoccerStandingsComponent
from screamsheet.factory import ScreamsheetFactory
from screamsheet.order import OutputOrderOptions, ScreamsheetOrder, SoccerOrderOptions, TeamEntry
from screamsheet.runner import run_order
from screamsheet.sports.soccer import SoccerScreamsheet


@pytest.fixture
def sample_date():
    return datetime(2026, 11, 1)


@pytest.fixture(autouse=True)
def disable_live_api(monkeypatch):
    """Ensure unit tests run in offline sample mode without consuming API quota."""
    monkeypatch.delenv("APISPORTS_KEY", raising=False)
    monkeypatch.delenv("FOOTBALL_API_KEY", raising=False)
    monkeypatch.delenv("FIFA_API_KEY", raising=False)


class TestSoccerScreamsheet:
    def test_init_defaults(self, tmp_path, sample_date):
        out_file = str(tmp_path / "soccer.pdf")
        sheet = SoccerScreamsheet(out_file, date=sample_date)
        assert sheet.get_title() == "Football Screamsheet"
        assert sheet.branding == "DISTRACTEDFORTUNE.COM/SCREAMSHEET"
        assert len(sheet.favorite_teams) == 2
        assert sheet.favorite_teams[0][1] == "Al-Nassr"
        assert sheet.favorite_teams[1][1] == "Portugal"

    def test_build_sections(self, tmp_path, sample_date):
        out_file = str(tmp_path / "soccer.pdf")
        sheet = SoccerScreamsheet(out_file, date=sample_date)
        sections = sheet.build_sections()
        assert len(sections) == 3
        types = [type(s) for s in sections]
        assert SoccerGameScoresComponent in types
        assert SoccerStandingsComponent in types
        assert SoccerBoxScoreComponent in types

    def test_generate_pdf_sample_mode(self, tmp_path, sample_date):
        out_file = str(tmp_path / "soccer_sample.pdf")
        sheet = SoccerScreamsheet(out_file, date=sample_date)
        generated_path = sheet.generate()
        assert os.path.exists(generated_path)
        assert os.path.getsize(generated_path) > 1000

    def test_generate_pdf_offday_fallback(self, tmp_path, sample_date):
        out_file = str(tmp_path / "soccer_offday.pdf")
        sheet = SoccerScreamsheet(out_file, date=sample_date)
        # Mock provider returning empty scores (no games yesterday)
        with patch.object(sheet.provider, "get_game_scores", return_value=[]):
            generated_path = sheet.generate()
            assert os.path.exists(generated_path)
            assert os.path.getsize(generated_path) > 1000


class TestSoccerComponents:
    def test_game_scores_component_render(self, sample_date):
        comp = SoccerGameScoresComponent(date=sample_date)
        flowables = comp.render()
        assert len(flowables) > 0

    def test_standings_component_render(self, sample_date):
        comp = SoccerStandingsComponent(date=sample_date)
        flowables = comp.render()
        assert len(flowables) > 0

    def test_box_score_component_render(self, sample_date):
        comp = SoccerBoxScoreComponent(date=sample_date)
        flowables = comp.render()
        assert len(flowables) > 0


class TestFactoryAndRunner:
    def test_factory_creation(self, tmp_path, sample_date):
        out_file = str(tmp_path / "factory_soccer.pdf")
        sheet = ScreamsheetFactory.create_soccer_screamsheet(
            output_filename=out_file,
            date=sample_date,
        )
        assert isinstance(sheet, SoccerScreamsheet)
        path = sheet.generate()
        assert os.path.exists(path)

    def test_run_order_with_soccer(self, tmp_path, sample_date):
        out_dir = str(tmp_path)
        order = ScreamsheetOrder(
            output=OutputOrderOptions(directory=out_dir),
            soccer=SoccerOrderOptions(
                favorite_teams=[TeamEntry(id=2939, name="Al-Nassr")],
            ),
        )
        res = run_order(order, today=sample_date)
        assert len(res.errors) == 0
        assert len(res.sheets_generated) == 1
        assert "SOCCER" in res.sheets_generated[0]
        assert (tmp_path / res.sheets_generated[0]).exists()


class TestConfigurableSoccerAndDB:
    def test_soccer_db_resolution(self, tmp_path):
        from screamsheet.db import (
            resolve_soccer_league,
            resolve_soccer_player,
            resolve_soccer_team,
            seed_soccer_db,
        )

        db_file = tmp_path / "soccer_test.db"
        count = seed_soccer_db(db_path=db_file)
        assert count > 30

        # Leagues
        npfl = resolve_soccer_league("NPFL", db_path=db_file, allow_api_fallback=False)
        assert npfl is not None
        assert npfl["league_id"] == 399

        afcon = resolve_soccer_league("afcon", db_path=db_file, allow_api_fallback=False)
        assert afcon is not None
        assert afcon["league_id"] == 6

        # Teams
        enyimba = resolve_soccer_team("Peoples Elephant", db_path=db_file, allow_api_fallback=False)
        assert enyimba is not None
        assert enyimba["team_id"] == 5177
        assert enyimba["full_name"] == "Enyimba"

        nigeria = resolve_soccer_team("Super Eagles", db_path=db_file, allow_api_fallback=False)
        assert nigeria is not None
        assert nigeria["team_id"] == 19
        assert nigeria["full_name"] == "Nigeria"

        arsenal = resolve_soccer_team("Gunners", db_path=db_file, allow_api_fallback=False)
        assert arsenal is not None
        assert arsenal["team_id"] == 42

        # Players
        osimhen = resolve_soccer_player("Osimhen", db_path=db_file, allow_api_fallback=False)
        assert osimhen is not None
        assert osimhen["player_id"] == 2393
        assert osimhen["full_name"] == "Victor Osimhen"

        cr7 = resolve_soccer_player("CR7", db_path=db_file, allow_api_fallback=False)
        assert cr7 is not None
        assert cr7["player_id"] == 874

    def test_nigeria_subscriber_configuration(self, tmp_path, sample_date):
        from screamsheet.order import build_custom_sheet_options_from_dict

        raw_yaml = {
            "screamsheet_title": "Football Screamsheet",
            "teams": ["Arsenal", "Enyimba", "Super Eagles"],
            "players": ["Victor Osimhen"],
            "leagues": ["Premier League", "NPFL", "CAF Champions League", "AFCON"],
            "standings": ["Premier League", "NPFL"],
            "components": [
                {"type": "soccer_game_scores"},
                {"type": "soccer_standings"},
                {"type": "soccer_box_score"},
            ],
        }
        custom_opts = build_custom_sheet_options_from_dict("soccer", raw_yaml)
        order = ScreamsheetOrder(
            output=OutputOrderOptions(directory=str(tmp_path)),
            custom_sheets=[custom_opts],
        )
        res = run_order(order, today=sample_date)
        assert len(res.errors) == 0
        assert len(res.sheets_generated) == 1
        assert (tmp_path / res.sheets_generated[0]).exists()

        # Also verify off-day fallback for Osimhen + Arsenal
        box_comp = SoccerBoxScoreComponent(
            date=sample_date,
            favorite_teams=["Arsenal", "Enyimba"],
            favorite_players=["Victor Osimhen"],
            standings=["Premier League", "NPFL"],
        )
        with patch.object(box_comp.provider, "get_game_scores", return_value=[]):
            flowables = box_comp.render()
            assert len(flowables) > 0
            assert "VICTOR OSIMHEN" in flowables[0].text

    def test_man_of_the_match_spotlight_when_no_players_configured(self, sample_date):
        box_comp = SoccerBoxScoreComponent(
            date=sample_date,
            favorite_teams=["Arsenal"],
            favorite_players=[],
        )
        spot = box_comp.provider._build_spotlight_for_match(
            home_name="Arsenal",
            away_name="Chelsea",
            home_xi=[{"number": 7, "name": "B. Saka", "pos": "F", "rating": "8.9"}],
            away_xi=[{"number": 20, "name": "C. Palmer", "pos": "M", "rating": "7.8"}],
            key_events=[{"minute": "22'", "type": "GOAL", "team": "home", "player": "B. Saka", "detail": "Normal Goal"}],
        )
        assert spot["featured"] is True
        assert spot["label"] == "MAN OF THE MATCH"
        assert spot["player_name"] == "B. Saka"
        assert spot["goals"] == 1

    def test_sync_soccer_teams_from_api_prunes_stale_ids_and_rebinds_aliases(self, tmp_path):
        from unittest.mock import MagicMock

        from screamsheet.db import (
            resolve_soccer_player,
            resolve_soccer_team,
            seed_soccer_db,
            sync_soccer_teams_from_api,
            upsert_soccer_aliases,
            upsert_soccer_players,
            upsert_soccer_teams,
        )

        db_file = tmp_path / "live_sync_test.db"
        seed_soccer_db(db_path=db_file)

        # Simulate a stale DB poisoned with the old wrong Saudi IDs (1005/1007/1003)
        upsert_soccer_teams(
            [
                {"team_id": 1005, "full_name": "Al-Nassr", "abbrev": "ALN", "country": "Saudi-Arabia", "is_national": 0, "primary_league_id": 307},
                {"team_id": 1007, "full_name": "Al-Hilal", "abbrev": "HIL", "country": "Saudi-Arabia", "is_national": 0, "primary_league_id": 307},
            ],
            db_path=db_file,
        )
        upsert_soccer_aliases(
            [
                {"entity_type": "team", "entity_id": 1005, "alias": "al-nassr", "alias_type": "canonical"},
                {"entity_type": "team", "entity_id": 1005, "alias": "nassr", "alias_type": "nickname"},
            ],
            db_path=db_file,
        )
        upsert_soccer_players(
            [{"player_id": 874, "full_name": "Cristiano Ronaldo", "current_team_id": 1005, "current_team_name": "Al-Nassr"}],
            db_path=db_file,
        )

        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = {
            "response": [
                {"team": {"id": 2939, "name": "Al-Nassr", "code": "NAS", "country": "Saudi-Arabia", "national": False}},
                {"team": {"id": 2932, "name": "Al-Hilal Saudi FC", "code": "HIL", "country": "Saudi-Arabia", "national": False}},
                {"team": {"id": 2938, "name": "Al-Ittihad FC", "code": "ITT", "country": "Saudi-Arabia", "national": False}},
                {"team": {"id": 24884, "name": "Al Nassr W", "code": None, "country": "Saudi-Arabia", "national": False}},
            ]
        }

        with patch("screamsheet.db.soccer_db.requests.get", return_value=mock_resp):
            synced = sync_soccer_teams_from_api(
                db_path=db_file,
                api_key="test-key",
                countries=["Saudi-Arabia"],
            )

        assert synced == 4
        # Stale ID 1005 is pruned and aliases point to live ID 2939 (not Al Nassr W)
        assert resolve_soccer_team(1005, db_path=db_file, allow_api_fallback=False) is None
        nassr = resolve_soccer_team("Al-Nassr", db_path=db_file, allow_api_fallback=False)
        assert nassr is not None
        assert nassr["team_id"] == 2939
        assert nassr["primary_league_id"] == 307

        nassr_nick = resolve_soccer_team("nassr", db_path=db_file, allow_api_fallback=False)
        assert nassr_nick is not None
        assert nassr_nick["team_id"] == 2939

        hilal = resolve_soccer_team("Al-Hilal", db_path=db_file, allow_api_fallback=False)
        assert hilal is not None
        assert hilal["team_id"] == 2932

        # Cristiano Ronaldo's current_team_id is automatically rebound to 2939
        cr7 = resolve_soccer_player("CR7", db_path=db_file, allow_api_fallback=False)
        assert cr7 is not None
        assert cr7["current_team_id"] == 2939

    def test_box_score_selects_al_nassr_and_renders_markdown_with_fixture_id(self, sample_date):
        from screamsheet.providers.soccer_provider import AL_NASSR_TEAM_ID, SoccerDataProvider

        assert AL_NASSR_TEAM_ID == 2939

        provider = SoccerDataProvider(api_key="")
        live_like_scores = [
            {
                "fixture_id": 5001,
                "date": "2026-11-01",
                "league_id": 2,
                "league_name": "UEFA Champions League",
                "home_id": 541,
                "home_team": "Real Madrid",
                "away_id": 529,
                "away_team": "Barcelona",
                "home_score": 4,
                "away_score": 3,
                "status": "Match Finished",
                "status_short": "FT",
            },
            {
                "fixture_id": 5002,
                "date": "2026-11-01",
                "league_id": 307,
                "league_name": "Saudi Pro League",
                "home_id": 2939,
                "home_team": "Al-Nassr",
                "away_id": 2932,
                "away_team": "Al-Hilal Saudi FC",
                "home_score": 2,
                "away_score": 1,
                "status": "Match Finished",
                "status_short": "FT",
            },
        ]

        # Even if a subscriber still has an outdated numeric ID with name "Al-Nassr", name fallback catches it
        comp = SoccerBoxScoreComponent(
            date=sample_date,
            provider=provider,
            favorite_teams=[(1005, "Al-Nassr")],
        )
        with patch.object(provider, "get_game_scores", return_value=live_like_scores):
            comp.fetch_data()
        assert comp.fixture_id == 5002

        md = comp.render_markdown()
        assert "Al-Nassr" in md
        assert "Game Recap" in md
        assert "Home 0" not in md

