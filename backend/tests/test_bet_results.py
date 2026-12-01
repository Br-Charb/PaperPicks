import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db import Base
from app.models import Bet, BetLeg, Game, Prop, User
from app.providers.client import ProviderError
from app.providers.results import PropResult
from app.services.bet_results import compare_pick, preview_bet_results

NOW = datetime(2026, 11, 30, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "pick,line,value,expected",
    [
        ("over", 193.5, 194, "won"),
        ("under", 193.5, 194, "lost"),
        ("over", 194.5, 194, "lost"),
        ("under", 194.5, 194, "won"),
        ("over", 23, 23, "push"),
        ("under", 23, 23, "push"),
        ("over", 0, 0, "push"),
        ("under", 0, 0, "push"),
        ("under", 0, -7, "won"),
        ("over", 0, -7, "lost"),
    ],
)
def test_saved_line_comparison(pick, line, value, expected):
    assert (
        compare_pick(pick, line, PropResult("ready", "confirmed_result", value))[0]
        == expected
    )


@pytest.mark.parametrize("status", ["pending", "needs_review", "cancelled"])
def test_unresolved_results_are_not_graded(status):
    assert compare_pick("over", 1.5, PropResult(status, "explanation")) == (
        status,
        "explanation",
    )


@pytest.mark.parametrize(
    "pick,line,value",
    [
        ("invalid", 1.5, 1),
        ("over", float("nan"), 1),
        ("over", 1.5, None),
        ("over", 1.5, float("inf")),
        ("over", -1, 1),
    ],
)
def test_invalid_comparison_needs_review(pick, line, value):
    assert (
        compare_pick(pick, line, PropResult("ready", "confirmed_result", value))[0]
        == "needs_review"
    )


@pytest.fixture
def setup():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    payload = json.loads(
        (Path(__file__).parent / "fixtures/sportsgameodds-finalized.json").read_text()
    )
    raw = payload["data"][0]
    with Session(engine) as db:
        user = User(
            username="tester",
            email="tester@example.com",
            hashed_password="unused",
            balance=900,
        )
        game = Game(
            home_team="HOU",
            away_team="IND",
            kickoff_at=NOW - timedelta(days=2),
            status="final",
            provider_event_id=raw["eventID"],
            home_provider_id=raw["teams"]["home"]["teamID"],
            away_provider_id=raw["teams"]["away"]["teamID"],
        )
        prop = Prop(
            game=game,
            player_name="C.J. Stroud",
            stat_category="Passing Yards",
            line=250.5,
            status="published",
            provider_key="passing_yards:CJ_STROUD_1_NFL",
            provider_market_id="passing_yards-CJ_STROUD_1_NFL-game-ou-over",
            provider_player_id="CJ_STROUD_1_NFL",
            provider_team_id=game.home_provider_id,
        )
        db.add_all([user, prop])
        db.commit()
        client = Mock()
        client.fetch_results.return_value = (payload, {"requests": 2})
        yield db, user, prop, client, payload
    engine.dispose()


def add_bet(db, user, prop, line=193.5, status="pending", leg_status="pending"):
    bet = Bet(
        user_id=user.id,
        wager=100,
        multiplier=1.5,
        potential_payout=150,
        status=status,
        legs=[
            BetLeg(prop_id=prop.id, pick="over", line_snapshot=line, status=leg_status)
        ],
    )
    db.add(bet)
    db.commit()
    return bet


def test_pipeline_uses_snapshots_and_never_changes_balance_or_status(setup):
    db, user, prop, client, payload = setup
    first = add_bet(db, user, prop, line=193.5)
    second = add_bet(db, user, prop, line=194.5)
    before = (user.balance, first.status, second.status, prop.status)
    previews, _ = preview_bet_results(db, client, NOW)
    assert [r.outcome for r in previews] == ["won", "lost"]
    assert [r.actual_value for r in previews] == [194, 194]
    assert [r.line_snapshot for r in previews] == [193.5, 194.5]
    client.fetch_results.assert_called_once_with([prop.game.provider_event_id])
    assert not db.dirty
    db.expire_all()
    assert (user.balance, first.status, second.status, prop.status) == before
    assert all(leg.status == "pending" for leg in db.scalars(select(BetLeg)))
    again, _ = preview_bet_results(db, client, NOW)
    assert again == previews and user.balance == 900


def test_resolved_bets_and_legs_are_skipped_without_fetching(setup):
    db, user, prop, client, _ = setup
    add_bet(db, user, prop, status="lost")
    add_bet(db, user, prop, leg_status="won")
    assert preview_bet_results(db, client, NOW)[0] == []
    client.fetch_results.assert_not_called()


@pytest.mark.parametrize(
    "kind,expected",
    [
        ("missing", "pending"),
        ("unfinished", "pending"),
        ("cancelled", "cancelled"),
        ("missing_score", "needs_review"),
        ("override", "needs_review"),
    ],
)
def test_unresolved_pipeline_results_preserve_bets(setup, kind, expected):
    db, user, prop, client, payload = setup
    bet = add_bet(db, user, prop)
    event = payload["data"][0]
    if kind == "missing":
        payload["data"] = []
    elif kind == "unfinished":
        event["status"]["finalized"] = False
    elif kind == "cancelled":
        event["status"]["cancelled"] = True
    elif kind == "missing_score":
        event["odds"][prop.provider_market_id].pop("score")
    else:
        prop.manual_override = True
        db.commit()
    results, _ = preview_bet_results(db, client, NOW)
    assert results[0].outcome == expected
    assert results[0].actual_value is None
    assert bet.status == "pending" and user.balance == 900


def test_no_fetch_for_unrelated_props(setup):
    db, user, prop, client, _ = setup
    add_bet(db, user, prop)
    other = Game(
        home_team="BUF",
        away_team="MIA",
        kickoff_at=NOW - timedelta(days=1),
        provider_event_id="unrelated",
        status="final",
    )
    db.add(
        Prop(
            game=other,
            player_name="Other QB",
            stat_category="Passing Yards",
            line=250.5,
            status="published",
            provider_key="other",
            provider_market_id="other",
            provider_team_id="other",
        )
    )
    db.commit()
    preview_bet_results(db, client, NOW)
    client.fetch_results.assert_called_once_with([prop.game.provider_event_id])


def test_api_failure_produces_no_partial_outcomes_or_writes(setup):
    db, user, prop, client, _ = setup
    bet = add_bet(db, user, prop)
    client.fetch_results.side_effect = ProviderError("Request failed")
    with pytest.raises(ProviderError):
        preview_bet_results(db, client, NOW)
    assert bet.status == "pending" and user.balance == 900 and not db.dirty


def test_integer_spread_push_is_previewed_without_payout(setup):
    db, user, prop, client, _ = setup
    prop.player_name = "Houston Texans"
    prop.stat_category = "Game Outcome"
    prop.provider_key = "spread"
    prop.provider_market_id = "points-home-game-sp-home"
    prop.provider_player_id = None
    prop.line = 23
    db.commit()
    bet = add_bet(db, user, prop, line=23)
    results, _ = preview_bet_results(db, client, NOW)
    assert results[0].outcome == "push" and results[0].actual_value == 23
    assert bet.status == "pending" and user.balance == 900


@pytest.mark.parametrize(
    "kind,outcome,reason",
    [
        ("manual", "needs_review", "manual_prop"),
        ("closed", "needs_review", "prop_already_closed"),
        ("future", "pending", "game_not_started"),
    ],
)
def test_ineligible_props_are_explained(setup, kind, outcome, reason):
    db, user, prop, client, _ = setup
    add_bet(db, user, prop)
    if kind == "manual":
        prop.provider_key = None
    elif kind == "closed":
        prop.status = "settled"
    else:
        prop.game.status = "scheduled"
        prop.game.kickoff_at = NOW + timedelta(days=1)
    db.commit()
    previews, _ = preview_bet_results(db, client, NOW)
    assert previews[0].outcome == outcome and previews[0].reason == reason
    client.fetch_results.assert_called_once_with([])


def test_actual_bet_submission_then_result_preview(setup):
    from app.schemas.bet import BetCreate, BetLegCreate
    from app.services.betting import place_bet

    db, user, prop, client, _ = setup
    prop.game.status = "scheduled"
    prop.line = 193.5
    db.commit()
    before_kickoff = NOW - timedelta(days=3)
    bet, balance = place_bet(
        db,
        user,
        BetCreate(wager=100, legs=[BetLegCreate(prop_id=prop.id, pick="over")]),
        now=before_kickoff,
    )
    assert balance == 800 and bet.legs[0].line_snapshot == 193.5
    prop.line = 250.5
    prop.game.status = "final"
    db.commit()
    previews, _ = preview_bet_results(db, client, NOW)
    assert previews[0].outcome == "won"
    assert previews[0].line_snapshot == 193.5
    assert bet.status == "pending" and user.balance == 800
