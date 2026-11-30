"""Atomic imports; published lines and identities are immutable to the importer."""

from datetime import datetime, timedelta, timezone
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from app.models import Game, Prop
from app.providers.sportsgameodds import Event, select_markets


def utc(value):
    return (
        value.replace(tzinfo=timezone.utc)
        if value.tzinfo is None
        else value.astimezone(timezone.utc)
    )


def import_events(
    db: Session, events: list[Event], now: datetime, horizon_days: int = 14
):
    report = {
        "games_created": 0,
        "props_created": 0,
        "props_refreshed": 0,
        "skipped": [],
    }
    with db.begin():
        # Serialize manual importer runs. Provider calls happen before this transaction.
        if db.bind.dialect.name == "postgresql":
            db.execute(text("SELECT pg_advisory_xact_lock(731194002)"))
        elif db.bind.dialect.name == "sqlite":
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        for event in events:
            game = db.scalar(
                select(Game).where(Game.provider_event_id == event.event_id)
            )
            if game is None:
                if (
                    event.status != "scheduled"
                    or not now < event.kickoff <= now + timedelta(days=horizon_days)
                ):
                    continue
                # Do not claim manually created games based on name/time guesses.
                collision = db.scalar(
                    select(Game.id).where(
                        Game.home_team == event.home,
                        Game.away_team == event.away,
                        Game.kickoff_at == event.kickoff,
                    )
                )
                if collision:
                    report["skipped"].append(
                        {"event_id": event.event_id, "reason": "manual_game_collision"}
                    )
                    continue
                game = Game(
                    provider_event_id=event.event_id,
                    home_provider_id=event.home_id,
                    away_provider_id=event.away_id,
                    home_team=event.home,
                    away_team=event.away,
                    kickoff_at=event.kickoff,
                    status=event.status,
                )
                db.add(game)
                db.flush()
                report["games_created"] += 1
            elif (game.home_provider_id, game.away_provider_id) != (
                event.home_id,
                event.away_id,
            ):
                report["skipped"].append(
                    {"event_id": event.event_id, "reason": "event_identity_changed"}
                )
                continue
            # Never reopen a game which has already started or become terminal.
            if game.status in ("final", "cancelled") or (
                game.status == "in_progress" and event.status == "scheduled"
            ):
                continue
            if game.has_kicked_off(now) and event.status == "scheduled":
                game.status = "postponed"
            else:
                game.kickoff_at, game.status = event.kickoff, event.status
            existing = list(db.scalars(select(Prop).where(Prop.game_id == game.id)))
            by_key = {p.provider_key: p for p in existing if p.provider_key}
            # Treat an older market snapshot as a whole rather than mixing old
            # selection with new availability and exceeding the per-game cap.
            if any(
                p.source_updated_at and m.updated_at < utc(p.source_updated_at)
                for m in event.markets
                if (p := by_key.get(m.key)) is not None
                and p.provider_team_id == m.team_id
            ):
                report["skipped"].append(
                    {"event_id": event.event_id, "reason": "older_market_snapshot"}
                )
                continue
            spread = by_key.get("spread")
            selected = select_markets(
                event, pinned_spread_team=spread.provider_team_id if spread else None
            )
            selected_keys = {m.key for m in selected}
            markets = {(m.key, m.team_id): m for m in event.markets}
            for prop in by_key.values():
                if prop.manual_override or prop.import_disabled:
                    continue
                market = markets.get((prop.provider_key, prop.provider_team_id))
                prop.import_selected = prop.provider_key in selected_keys
                # Missing/invalid source data pauses new picks, not existing bets.
                prop.source_available = bool(market and market.available)
                if market:
                    prop.source_updated_at = market.updated_at
                report["props_refreshed"] += 1
            if (
                game.status != "scheduled"
                or not now < event.kickoff <= now + timedelta(days=horizon_days)
            ):
                continue
            for market in selected:
                if market.key in by_key:
                    continue
                if any(
                    p.player_name == market.name and p.stat_category == market.category
                    for p in existing
                ):
                    report["skipped"].append(
                        {
                            "event_id": event.event_id,
                            "market": market.key,
                            "reason": "manual_prop_collision",
                        }
                    )
                    continue
                prop = Prop(
                    game_id=game.id,
                    player_name=market.name,
                    stat_category=market.category,
                    line=market.line,
                    status="published",
                    provider_key=market.key,
                    provider_market_id=market.odd_id,
                    provider_player_id=market.player_id,
                    provider_team_id=market.team_id,
                    source_updated_at=market.updated_at,
                    imported_at=now,
                    source_available=True,
                    import_selected=True,
                )
                db.add(prop)
                existing.append(prop)
                by_key[market.key] = prop
                report["props_created"] += 1
    return report
