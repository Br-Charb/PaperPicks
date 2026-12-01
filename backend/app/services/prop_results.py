"""Fetch and match results for stored props without settling bets."""

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from app.models import Game, Prop
from app.providers.client import SportsGameOddsClient
from app.providers.results import PropResult, parse_prop_result


@dataclass(frozen=True)
class MatchedPropResult:
    prop_id: int
    event_id: str | None
    result: PropResult


def fetch_prop_results(
    db: Session,
    client: SportsGameOddsClient,
    now: datetime | None = None,
    *,
    prop_ids: set[int] | None = None,
) -> tuple[list[MatchedPropResult], dict]:
    """Check started/cancelled games with published or locked imported props.

    Include final games and unavailable/unselected props: existing bets still need
    their results. Manual props require a separate admin settlement path.
    No results, statuses, or balances are written by this service.
    """
    now = now or datetime.now(timezone.utc)
    query = (
        select(Prop)
        .join(Prop.game)
        .options(joinedload(Prop.game))
        .where(
            Prop.provider_key.is_not(None),
            Prop.status.in_(["published", "locked"]),
            or_(Game.kickoff_at <= now, Game.status == "cancelled"),
        )
        .order_by(Game.kickoff_at, Game.id, Prop.id)
    )
    if prop_ids is not None:
        query = query.where(Prop.id.in_(prop_ids))
    props = list(db.scalars(query))

    # Overrides need review before provider results can be applied to edited terms.
    fetchable = [
        p
        for p in props
        if not p.manual_override
        and p.game.provider_event_id
        and p.provider_market_id
        and p.provider_team_id
    ]
    ids = sorted({p.game.provider_event_id for p in fetchable})
    payload, report = client.fetch_results(ids)
    events = {event["eventID"]: event for event in payload["data"]}

    matches = []
    for prop in props:
        game = prop.game
        event_id = game.provider_event_id
        if prop.manual_override:
            result = PropResult("needs_review", "manual_override")
        elif not event_id or not prop.provider_market_id or not prop.provider_team_id:
            result = PropResult("needs_review", "missing_provider_identity")
        elif event_id not in events:
            result = PropResult("pending", "event_not_returned")
        else:
            event = events[event_id]
            teams = event.get("teams")
            home = teams.get("home") if isinstance(teams, dict) else None
            away = teams.get("away") if isinstance(teams, dict) else None
            if (
                not isinstance(home, dict)
                or not isinstance(away, dict)
                or not game.home_provider_id
                or not game.away_provider_id
                or home.get("teamID") != game.home_provider_id
                or away.get("teamID") != game.away_provider_id
            ):
                result = PropResult("needs_review", "game_team_identity_mismatch")
            else:
                result = parse_prop_result(
                    event,
                    event_id=event_id,
                    market_id=prop.provider_market_id,
                    category=prop.stat_category,
                    team_id=prop.provider_team_id,
                    player_id=prop.provider_player_id,
                )
        matches.append(MatchedPropResult(prop.id, event_id, result))
    return matches, report
