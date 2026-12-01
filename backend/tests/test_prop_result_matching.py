import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db import Base
from app.models import Game, Prop
from app.providers.client import ProviderError
from app.services.prop_results import fetch_prop_results

NOW = datetime(2026, 11, 30, tzinfo=timezone.utc)


@pytest.fixture
def data():
    return json.loads(
        (Path(__file__).parent / "fixtures/sportsgameodds-finalized.json").read_text()
    )


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def make_game(db, data, **changes):
    event = data["data"][0]
    fields = dict(
        provider_event_id=event["eventID"],
        home_provider_id=event["teams"]["home"]["teamID"],
        away_provider_id=event["teams"]["away"]["teamID"],
        home_team="HOU",
        away_team="IND",
        kickoff_at=NOW - timedelta(days=2),
        status="final",
    )
    fields.update(changes)
    game = Game(**fields)
    db.add(game)
    db.flush()
    return game


def make_prop(db, game, **changes):
    fields = dict(
        game=game,
        player_name="C.J. Stroud",
        stat_category="Passing Yards",
        line=200.5,
        status="published",
        provider_key="passing_yards:CJ_STROUD_1_NFL",
        provider_market_id="passing_yards-CJ_STROUD_1_NFL-game-ou-over",
        provider_player_id="CJ_STROUD_1_NFL",
        provider_team_id=game.home_provider_id,
    )
    fields.update(changes)
    prop = Prop(**fields)
    db.add(prop)
    db.flush()
    return prop


def client_for(data):
    client = Mock()
    client.fetch_results.return_value = (data, {"requests": 2})
    return client


def test_matches_multiple_props_with_one_game_request_and_no_writes(db, data):
    game = make_game(db, data)
    first = make_prop(
        db, game, source_available=False, import_selected=False, import_disabled=True
    )
    second = make_prop(
        db,
        game,
        stat_category="Passing TDs",
        line=1.5,
        status="locked",
        provider_key="passing_touchdowns:CJ_STROUD_1_NFL",
        provider_market_id="passing_touchdowns-CJ_STROUD_1_NFL-game-ou-over",
    )
    db.commit()
    client = client_for(data)
    matches, report = fetch_prop_results(db, client, NOW)
    client.fetch_results.assert_called_once_with([game.provider_event_id])
    assert [(m.prop_id, m.result.actual_value) for m in matches] == [
        (first.id, 194),
        (second.id, 3),
    ]
    assert all(m.result.status == "ready" for m in matches)
    assert report["requests"] == 2
    assert not db.dirty and not db.new and not db.deleted
    assert first.line == 200.5 and first.status == "published"
    assert second.status == "locked"


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "draft"},
        {"status": "settled"},
        {"status": "cancelled"},
        {"provider_key": None},
    ],
)
def test_ineligible_props_are_not_checked(db, data, changes):
    make_prop(db, make_game(db, data), **changes)
    db.commit()
    client = client_for({"success": True, "data": []})
    matches, _ = fetch_prop_results(db, client, NOW)
    assert matches == []
    client.fetch_results.assert_called_once_with([])


def test_future_games_are_not_checked(db, data):
    make_prop(
        db, make_game(db, data, kickoff_at=NOW + timedelta(days=1), status="scheduled")
    )
    db.commit()
    client = client_for({"success": True, "data": []})
    assert fetch_prop_results(db, client, NOW)[0] == []
    client.fetch_results.assert_called_once_with([])


def test_cancelled_future_game_is_checked(db, data):
    game = make_game(db, data, kickoff_at=NOW + timedelta(days=1), status="cancelled")
    make_prop(db, game)
    db.commit()
    data["data"][0]["status"]["cancelled"] = True
    matches, _ = fetch_prop_results(db, client_for(data), NOW)
    assert matches[0].result.status == "cancelled"


def test_missing_event_waits_without_changing_prop(db, data):
    prop = make_prop(db, make_game(db, data))
    db.commit()
    matches, _ = fetch_prop_results(db, client_for({"success": True, "data": []}), NOW)
    assert matches[0].result.reason == "event_not_returned"
    assert matches[0].result.actual_value is None
    assert prop.status == "published"


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"manual_override": True}, "manual_override"),
        ({"provider_market_id": None}, "missing_provider_identity"),
    ],
)
def test_admin_override_or_missing_identity_needs_review(db, data, changes, reason):
    make_prop(db, make_game(db, data), **changes)
    db.commit()
    client = client_for({"success": True, "data": []})
    matches, _ = fetch_prop_results(db, client, NOW)
    assert matches[0].result.reason == reason
    client.fetch_results.assert_called_once_with([])


def test_changed_teams_are_not_matched(db, data):
    make_prop(db, make_game(db, data, away_provider_id="WRONG_TEAM"))
    db.commit()
    matches, _ = fetch_prop_results(db, client_for(data), NOW)
    assert matches[0].result.reason == "game_team_identity_mismatch"


def test_api_failure_leaves_stored_prop_untouched(db, data):
    prop = make_prop(db, make_game(db, data))
    db.commit()
    client = Mock()
    client.fetch_results.side_effect = ProviderError("Request failed")
    with pytest.raises(ProviderError):
        fetch_prop_results(db, client, NOW)
    assert prop.status == "published" and prop.line == 200.5
    assert not db.dirty
