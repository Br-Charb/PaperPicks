"""Preview outcomes for pending bet legs; settlement and payouts are separate."""

from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import Bet, BetLeg, Prop
from app.providers.client import SportsGameOddsClient
from app.providers.results import PropResult
from app.services.prop_results import fetch_prop_results

Outcome = Literal["won", "lost", "push", "pending", "cancelled", "needs_review"]


@dataclass(frozen=True)
class BetLegResult:
    bet_id: int
    leg_id: int
    prop_id: int
    pick: str
    line_snapshot: float
    actual_value: float | None
    outcome: Outcome
    reason: str


def compare_pick(pick: str, line: float, result: PropResult) -> tuple[Outcome, str]:
    """Compare against the accepted line, never the prop's current line."""
    if result.status != "ready":
        return result.status, result.reason
    value = result.actual_value
    if (
        pick not in ("over", "under")
        or isinstance(line, bool)
        or not isinstance(line, (int, float))
        or not isfinite(line)
        or line < 0
        or isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not isfinite(value)
    ):
        return "needs_review", "invalid_comparison"
    if value == line:
        return "push", "result_equals_saved_line"
    won = value > line if pick == "over" else value < line
    return ("won" if won else "lost"), "compared_with_saved_line"


def preview_bet_results(
    db: Session, client: SportsGameOddsClient, now: datetime | None = None
) -> tuple[list[BetLegResult], dict]:
    """Return proposed leg outcomes without updating statuses or balances.

    Cancelled/missing results are passed through, not automatically refunded.
    Only pending legs belonging to pending slips need evaluation here.
    """
    with db.no_autoflush:
        legs = list(
            db.scalars(
                select(BetLeg)
                .join(BetLeg.bet)
                .options(joinedload(BetLeg.prop).joinedload(Prop.game))
                .where(BetLeg.status == "pending", Bet.status == "pending")
                .order_by(BetLeg.bet_id, BetLeg.id)
            )
        )
        if not legs:
            return [], {"event_objects_received": 0, "requests": 0}
        matches, report = fetch_prop_results(
            db, client, now, prop_ids={leg.prop_id for leg in legs}
        )
    by_prop = {match.prop_id: match.result for match in matches}
    previews = []
    for leg in legs:
        result = by_prop.get(leg.prop_id)
        if result is None:
            if not leg.prop.provider_key:
                result = PropResult("needs_review", "manual_prop")
            elif leg.prop.status not in ("published", "locked"):
                result = PropResult("needs_review", "prop_already_closed")
            else:
                result = PropResult("pending", "game_not_started")
        outcome, reason = compare_pick(leg.pick, leg.line_snapshot, result)
        previews.append(
            BetLegResult(
                bet_id=leg.bet_id,
                leg_id=leg.id,
                prop_id=leg.prop_id,
                pick=leg.pick,
                line_snapshot=leg.line_snapshot,
                actual_value=result.actual_value,
                outcome=outcome,
                reason=reason,
            )
        )
    return previews, report
