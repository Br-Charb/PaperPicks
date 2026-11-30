import json
from pathlib import Path

import pytest

from app.providers.results import parse_prop_result


@pytest.fixture
def game():
    payload = json.loads(
        (Path(__file__).parent / "fixtures/sportsgameodds-finalized.json").read_text()
    )
    return payload["data"][0]


def target(
    game, stat="passing_yards", player="CJ_STROUD_1_NFL", category="Passing Yards"
):
    return {
        "event_id": game["eventID"],
        "market_id": f"{stat}-{player}-game-ou-over",
        "category": category,
        "team_id": game["players"][player]["teamID"],
        "player_id": player,
    }


@pytest.mark.parametrize(
    "stat,player,category,expected",
    [
        ("passing_yards", "CJ_STROUD_1_NFL", "Passing Yards", 194),
        ("passing_touchdowns", "CJ_STROUD_1_NFL", "Passing TDs", 3),
        ("rushing_yards", "CJ_STROUD_1_NFL", "Rushing Yards", 27),
        ("receiving_yards", "JONATHAN_TAYLOR_1_NFL", "Receiving Yards", 6),
    ],
)
def test_saved_player_results(game, stat, player, category, expected):
    result = parse_prop_result(game, **target(game, stat, player, category))
    assert result.status == "ready"
    assert result.actual_value == expected


@pytest.mark.parametrize("side,expected", [("home", 23), ("away", -23)])
def test_saved_spread_is_margin_not_team_score(game, side, expected):
    result = parse_prop_result(
        game,
        event_id=game["eventID"],
        market_id=f"points-{side}-game-sp-{side}",
        category="Game Outcome",
        team_id=game["teams"][side]["teamID"],
    )
    assert result.status == "ready"
    assert result.actual_value == expected


def test_ended_but_unfinalized_waits(game):
    game["status"]["finalized"] = False
    result = parse_prop_result(game, **target(game))
    assert result.status == "pending"
    assert result.actual_value is None


def test_cancelled_is_not_a_zero_or_a_loss(game):
    game["status"]["cancelled"] = True
    result = parse_prop_result(game, **target(game))
    assert result.status == "cancelled"
    assert result.actual_value is None


@pytest.mark.parametrize("score", [None, True, "NaN", "Infinity", 1.25])
def test_missing_or_invalid_score_cannot_be_graded(game, score):
    args = target(game)
    game["odds"][args["market_id"]]["score"] = score
    result = parse_prop_result(game, **args)
    assert result.status == "needs_review"
    assert result.actual_value is None


@pytest.mark.parametrize("score", [0, -2, "194"])
def test_explicit_zero_negative_yardage_and_numeric_strings(game, score):
    args = target(game)
    game["odds"][args["market_id"]]["score"] = score
    result = parse_prop_result(game, **args)
    assert result.status == "ready"
    assert result.actual_value == float(score)


@pytest.mark.parametrize(
    "field,value",
    [
        ("event_id", "another-game"),
        ("team_id", "another-team"),
        ("player_id", "another-player"),
        ("category", "TDs"),
        ("market_id", "passing_yards-CJ_STROUD_1_NFL-1h-ou-over"),
    ],
)
def test_stored_identity_mismatch_never_grades(game, field, value):
    args = target(game)
    args[field] = value
    result = parse_prop_result(game, **args)
    assert result.status == "needs_review"
    assert result.actual_value is None


@pytest.mark.parametrize(
    "field,value",
    [
        ("periodID", "1h"),
        ("statID", "rushing_yards"),
        ("playerID", "someone-else"),
        ("scoringSupported", False),
    ],
)
def test_provider_market_metadata_must_match(game, field, value):
    args = target(game)
    game["odds"][args["market_id"]][field] = value
    assert parse_prop_result(game, **args).status == "needs_review"


def test_missing_score_does_not_fall_back_to_raw_stats(game):
    args = target(game)
    del game["odds"][args["market_id"]]["score"]
    game["results"] = {"game": {args["player_id"]: {"passing_yards": 194}}}
    assert parse_prop_result(game, **args).reason == "missing_score"


def test_closed_bookmaker_and_changed_line_do_not_affect_result(game):
    args = target(game)
    game["odds"][args["market_id"]]["byBookmaker"] = {
        "fanduel": {"available": False, "overUnder": "999.5"}
    }
    assert parse_prop_result(game, **args).actual_value == 194


def test_second_saved_game():
    game = json.loads(
        (Path(__file__).parent / "fixtures/sportsgameodds-finalized.json").read_text()
    )["data"][1]
    result = parse_prop_result(game, **target(game, player="JOSH_ALLEN_1_NFL"))
    assert result.status == "ready"
    assert result.actual_value == 304
