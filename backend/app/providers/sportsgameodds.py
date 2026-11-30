"""Pure parsing and selection. No HTTP or database access."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

CATEGORIES = {
    "passing_yards": ("Passing Yards", 1),
    "passing_touchdowns": ("Passing TDs", 1),
    "rushing_yards": ("Rushing Yards", 1),
    "receiving_yards": ("Receiving Yards", 2),
}
BOOKMAKER = "fanduel"
MARKETS = ",".join(
    [f"{stat}-PLAYER_ID-game-ou-over" for stat in CATEGORIES]
    + ["points-home-game-sp-home"]
)


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Missing timestamp")
    value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("Timestamp must include timezone")
    return value.astimezone(timezone.utc)


def number(value):
    if isinstance(value, bool):
        raise ValueError("Invalid number")
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("Invalid number") from exc
    if not result.is_finite() or abs(result) > 100000:
        raise ValueError("Invalid number")
    return result


@dataclass
class Market:
    key: str
    odd_id: str
    team_id: str
    player_id: str | None
    name: str
    category: str
    line: float
    updated_at: datetime
    available: bool


@dataclass
class Event:
    event_id: str
    kickoff: datetime
    status: str
    home_id: str
    away_id: str
    home: str
    away: str
    markets: list[Market] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)


def parse_event(raw: dict) -> Event:
    """Reject invalid event identity; skip malformed markets with counted reasons."""
    if raw.get("leagueID") != "NFL" or raw.get("type") != "match":
        raise ValueError("Not an NFL game")
    status = raw["status"]
    home, away = raw["teams"]["home"], raw["teams"]["away"]
    for t in (home, away):
        if not isinstance(t.get("teamID"), str) or not 1 <= len(t["teamID"]) <= 100:
            raise ValueError("Invalid team ID")
        if (
            not isinstance(t["names"]["short"], str)
            or not 1 <= len(t["names"]["short"]) <= 3
        ):
            raise ValueError("Invalid team abbreviation")
    if (
        home["teamID"] == away["teamID"]
        or home["names"]["short"] == away["names"]["short"]
    ):
        raise ValueError("Duplicate team")
    event_id = raw["eventID"]
    if not isinstance(event_id, str) or not 1 <= len(event_id) <= 100:
        raise ValueError("Invalid event ID")
    for flag in ("started", "cancelled", "ended", "finalized"):
        if not isinstance(status.get(flag), bool):
            raise ValueError("Missing game status")
    if status["cancelled"]:
        state = "cancelled"
    elif status["finalized"] or status["ended"]:
        state = "final"
    elif status["started"]:
        state = "in_progress"
    elif status.get("delayed"):
        state = "postponed"
    else:
        state = "scheduled"
    event = Event(
        event_id,
        timestamp(status["startsAt"]),
        state,
        home["teamID"],
        away["teamID"],
        home["names"]["short"],
        away["names"]["short"],
    )
    odds, players = raw.get("odds", {}), raw.get("players", {})
    if not isinstance(odds, dict) or not isinstance(players, dict):
        raise ValueError("Invalid markets or players")
    seen = set()
    for odd_id, m in odds.items():
        try:
            if not isinstance(m, dict) or m.get("periodID") != "game":
                raise ValueError("not_full_game")
            spread = m.get("statID") == "points" and m.get("betTypeID") == "sp"
            if not spread and not (
                m.get("statID") in CATEGORIES and m.get("betTypeID") == "ou"
            ):
                raise ValueError("unsupported_market")
            if not spread and m.get("sideID") != "over":
                raise ValueError("paired_under")
            if m.get("oddID") != odd_id or len(odd_id) > 200:
                raise ValueError("invalid_market_identity")
            opposite = odds.get(m.get("opposingOddID"), {})
            if (
                opposite.get("opposingOddID") != odd_id
                or opposite.get("periodID") != "game"
                or opposite.get("statID") != m["statID"]
                or opposite.get("betTypeID") != m["betTypeID"]
            ):
                raise ValueError("invalid_opposing_market")
            if (
                m.get("scoringSupported") is not True
                or opposite.get("scoringSupported") is not True
            ):
                raise ValueError("unsupported_result")
            book = m.get("byBookmaker", {}).get(BOOKMAKER)
            other = opposite.get("byBookmaker", {}).get(BOOKMAKER)
            if not book or not other:
                raise ValueError("missing_bookmaker_pair")
            field_name = "spread" if spread else "overUnder"
            line, opposite_line = number(book.get(field_name)), number(
                other.get(field_name)
            )
            expected_opposite = -line if spread else line
            if opposite_line != expected_opposite:
                raise ValueError("mismatched_lines")
            if line * 2 != (line * 2).to_integral_value():
                raise ValueError("unsupported_line_increment")
            if spread:
                side = m.get("statEntityID")
                if side not in ("home", "away") or m.get("sideID") != side:
                    raise ValueError("invalid_spread_side")
                if opposite.get("statEntityID") != (
                    "away" if side == "home" else "home"
                ):
                    raise ValueError("invalid_opposing_market")
                team = raw["teams"][side]
                team_id, name, player_id = team["teamID"], team["names"]["long"], None
                key, category, line = "spread", "Game Outcome", -line
            else:
                player_id = m["playerID"]
                if not isinstance(player_id, str) or not 1 <= len(player_id) <= 100:
                    raise ValueError("invalid_player_id")
                if (
                    m.get("statEntityID") != player_id
                    or opposite.get("playerID") != player_id
                    or opposite.get("sideID") != "under"
                ):
                    raise ValueError("invalid_player_pair")
                player = players[player_id]
                team_id, name = player["teamID"], player["name"]
                if team_id not in (event.home_id, event.away_id):
                    raise ValueError("player_not_in_game")
                if line <= 0 or line % 1 != Decimal("0.5"):
                    raise ValueError("player_line_must_end_in_half")
                key, category = f"{m['statID']}:{player_id}", CATEGORIES[m["statID"]][0]
            if (
                not isinstance(name, str)
                or not 1 <= len(name.strip()) <= 100
                or len(key) > 200
            ):
                raise ValueError("invalid_identity")
            if (key, team_id) in seen:
                raise ValueError("duplicate_market")
            seen.add((key, team_id))
            available = book.get("available") is True and other.get("available") is True
            updated = min(
                timestamp(book["lastUpdatedAt"]), timestamp(other["lastUpdatedAt"])
            )
            event.markets.append(
                Market(
                    key,
                    odd_id,
                    team_id,
                    player_id,
                    name.strip(),
                    category,
                    float(line),
                    updated,
                    available,
                )
            )
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            reason = str(exc) if isinstance(exc, ValueError) else "malformed_market"
            event.skipped[reason] = event.skipped.get(reason, 0) + 1
    return event


def select_markets(
    event: Event, *, pinned_spread_team: str | None = None
) -> list[Market]:
    selected = []
    available = [m for m in event.markets if m.available]
    for team in (event.away_id, event.home_id):
        # One QB per team, selected by highest passing line; use that QB for TDs.
        passers = sorted(
            [
                m
                for m in available
                if m.team_id == team and m.category == "Passing Yards"
            ],
            key=lambda m: (-m.line, m.key),
        )
        qb = passers[0].player_id if passers else None
        for stat, (category, limit) in CATEGORIES.items():
            candidates = [
                m
                for m in available
                if m.team_id == team
                and m.category == category
                and (stat != "passing_touchdowns" or m.player_id == qb)
            ]
            selected.extend(sorted(candidates, key=lambda m: (-m.line, m.key))[:limit])
    spreads = [
        m
        for m in available
        if m.key == "spread"
        and (
            m.team_id == pinned_spread_team
            if pinned_spread_team
            else m.line > 0 or (m.line == 0 and m.team_id == event.home_id)
        )
    ]
    selected.extend(spreads[:1])
    return selected


def parse_response(payload: dict) -> tuple[list[Event], list[dict]]:
    if (
        not isinstance(payload, dict)
        or payload.get("success") is not True
        or not isinstance(payload.get("data"), list)
    ):
        raise ValueError("Provider response must contain success=true and a data array")
    events, errors, seen = [], [], set()
    for raw in payload["data"]:
        try:
            event = parse_event(raw)
            if event.event_id in seen:
                raise ValueError("Duplicate event ID")
            seen.add(event.event_id)
            events.append(event)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            errors.append(
                {
                    "event_id": raw.get("eventID") if isinstance(raw, dict) else None,
                    "reason": (
                        str(exc) if isinstance(exc, ValueError) else "Malformed event"
                    ),
                }
            )
    return events, errors
