"""Read confirmed results for stored props without grading bets or writing data."""

from dataclasses import dataclass
from typing import Literal

from app.providers.sportsgameodds import number

STATS = {
    "Passing Yards": "passing_yards",
    "Passing TDs": "passing_touchdowns",
    "Rushing Yards": "rushing_yards",
    "Receiving Yards": "receiving_yards",
}


@dataclass(frozen=True)
class PropResult:
    status: Literal["ready", "pending", "cancelled", "needs_review"]
    reason: str
    actual_value: float | None = None


def _score(odds: dict, odd_id: str, stat: str, entity: str, kind: str, side: str):
    market = odds.get(odd_id)
    if not isinstance(market, dict):
        raise ValueError("missing_market")
    expected = {
        "oddID": odd_id,
        "statID": stat,
        "statEntityID": entity,
        "periodID": "game",
        "betTypeID": kind,
        "sideID": side,
    }
    if any(market.get(key) != value for key, value in expected.items()):
        raise ValueError("market_identity_mismatch")
    if kind == "ou" and market.get("playerID") != entity:
        raise ValueError("player_identity_mismatch")
    if market.get("scoringSupported") is not True:
        raise ValueError("unsupported_result")
    if market.get("score") is None:
        raise ValueError("missing_score")
    try:
        value = number(market["score"])
    except ValueError:
        raise ValueError("invalid_score") from None
    if value != value.to_integral_value():
        raise ValueError("invalid_score")
    if stat in ("points", "passing_touchdowns") and value < 0:
        raise ValueError("invalid_score")
    return float(value)


def parse_prop_result(
    event: dict,
    *,
    event_id: str,
    market_id: str,
    category: str,
    team_id: str,
    player_id: str | None = None,
) -> PropResult:
    """Match stored provider IDs; never infer a zero or void from missing data.

    A ready value is compared with BetLeg.line_snapshot by the settlement service.
    FanDuel availability and current lines are irrelevant once a game has finished.
    """
    if not event_id or not market_id or not team_id:
        return PropResult("needs_review", "missing_provider_identity")
    if not isinstance(event, dict) or event.get("eventID") != event_id:
        return PropResult("needs_review", "event_identity_mismatch")
    if event.get("leagueID") != "NFL" or event.get("type") != "match":
        return PropResult("needs_review", "unsupported_event")

    status = event.get("status")
    if not isinstance(status, dict) or not isinstance(status.get("cancelled"), bool):
        return PropResult("needs_review", "invalid_event_status")
    if status["cancelled"]:
        return PropResult("cancelled", "event_cancelled")
    if status.get("finalized") is not True or status.get("ended") is not True:
        return PropResult("pending", "awaiting_finalized_result")

    try:
        teams = event["teams"]
        home_id, away_id = teams["home"]["teamID"], teams["away"]["teamID"]
        if not home_id or not away_id or home_id == away_id:
            raise ValueError("invalid_teams")
        if team_id not in (home_id, away_id):
            raise ValueError("team_identity_mismatch")
        odds = event.get("odds")
        if not isinstance(odds, dict):
            raise ValueError("missing_markets")

        if category == "Game Outcome":
            side = "home" if team_id == home_id else "away"
            opponent = "away" if side == "home" else "home"
            expected_id = f"points-{side}-game-sp-{side}"
            if market_id != expected_id:
                raise ValueError("market_identity_mismatch")
            own = _score(odds, market_id, "points", side, "sp", side)
            other = _score(
                odds,
                f"points-{opponent}-game-sp-{opponent}",
                "points",
                opponent,
                "sp",
                opponent,
            )
            # Spread scores are team points, not winning margins.
            value = own - other
        else:
            stat = STATS.get(category)
            if not stat:
                raise ValueError("unsupported_category")
            if not player_id:
                raise ValueError("missing_player_identity")
            if event["players"][player_id]["teamID"] != team_id:
                raise ValueError("player_team_mismatch")
            if market_id != f"{stat}-{player_id}-game-ou-over":
                raise ValueError("market_identity_mismatch")
            value = _score(odds, market_id, stat, player_id, "ou", "over")
    except (KeyError, TypeError, AttributeError):
        return PropResult("needs_review", "missing_result_identity")
    except ValueError as exc:
        return PropResult("needs_review", str(exc))

    return PropResult("ready", "confirmed_result", value)
