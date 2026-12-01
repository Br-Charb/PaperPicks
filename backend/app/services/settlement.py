"""Apply confirmed results and credit payouts in one transaction."""
from datetime import datetime, timezone

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session, selectinload

from app.models import Bet, BetLeg, Prop, User
from app.models.bet import multiplier_for_picks
from app.services.bet_results import preview_bet_results


def _identity(prop):
    game = prop.game
    return (
        prop.provider_key, prop.provider_market_id, prop.provider_player_id,
        prop.provider_team_id, prop.stat_category, prop.manual_override,
        prop.status, game.provider_event_id, game.home_provider_id, game.away_provider_id,
    )


def settle_pending_bets(db: Session, client, now: datetime | None = None):
    """Own the transaction; callers must not have unsaved changes.

    Fetch outside the write transaction. Recheck accepted terms and provider
    identity under locks before applying. Repeat runs skip already resolved bets.
    """
    if db.new or db.dirty or db.deleted:
        raise ValueError("Settlement requires a session without unsaved changes.")
    checked_at = now or datetime.now(timezone.utc)
    previews, usage = preview_bet_results(db, client, checked_at)
    identities = {r.prop_id: _identity(db.get(Prop, r.prop_id)) for r in previews}
    db.rollback()  # End the read transaction before taking write locks.
    report = {"settled_bets": [], "legs_updated": 0, "credited_points": 0}
    if not previews:
        return previews, usage, report
    try:
        if db.get_bind().dialect.name == "sqlite":
            db.execute(text("BEGIN IMMEDIATE"))
        bets = list(db.scalars(
            select(Bet).where(Bet.id.in_({r.bet_id for r in previews}))
            .order_by(Bet.id).with_for_update().options(selectinload(Bet.legs))
        ))
        props = {p.id: p for p in db.scalars(
            select(Prop).where(Prop.id.in_(identities)).order_by(Prop.id).with_for_update()
        )}
        by_leg = {r.leg_id: r for r in previews}
        credits = {}
        for bet in bets:
            if bet.status != "pending":
                continue
            for leg in bet.legs:
                result = by_leg.get(leg.id)
                if not result or leg.status != "pending":
                    continue
                if (leg.prop_id != result.prop_id or leg.pick != result.pick
                    or leg.line_snapshot != result.line_snapshot
                    or _identity(props[leg.prop_id]) != identities[result.prop_id]):
                    continue  # Terms changed during the request; check again next run.
                leg.checked_at = checked_at
                leg.result_reason = result.reason
                leg.actual_value = result.actual_value
                if result.outcome in ("won", "lost", "push", "cancelled"):
                    leg.status = result.outcome
                report["legs_updated"] += 1
            statuses = [leg.status for leg in bet.legs]
            if not statuses or "pending" in statuses:
                continue
            active_count = sum(s in ("won", "lost") for s in statuses)
            if "lost" in statuses:
                bet.status, payout = "lost", 0
            elif active_count == 0:
                bet.status, payout = "cancelled", bet.wager
            else:
                bet.status = "won"
                payout = (bet.potential_payout if active_count == len(statuses)
                          else round(bet.wager * multiplier_for_picks(active_count)))
            bet.actual_payout = payout
            bet.settled_at = checked_at
            credits[bet.user_id] = credits.get(bet.user_id, 0) + payout
            report["settled_bets"].append({"bet_id": bet.id, "status": bet.status, "payout": payout})
        db.flush()
        for user_id, payout in sorted(credits.items()):
            if payout:
                db.execute(update(User).where(User.id == user_id).values(balance=User.balance + payout))
                report["credited_points"] += payout
        db.commit()
    except Exception:
        db.rollback()
        raise
    return previews, usage, report
