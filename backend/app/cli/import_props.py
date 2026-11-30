"""Fetch NFL props from SportsGameOdds. Preview by default; --apply publishes."""

import argparse
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import config
from app.db import SessionLocal
from app.models import Game
from app.providers.client import ProviderError, SportsGameOddsClient
from app.providers.sportsgameodds import parse_response, select_markets
from app.services.prop_import import import_events


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply", action="store_true", help="Publish into the configured database"
    )
    args = parser.parse_args()
    now = datetime.now(timezone.utc)

    try:
        with SessionLocal() as db:
            ids = list(
                db.scalars(
                    select(Game.provider_event_id).where(
                        Game.provider_event_id.is_not(None),
                        Game.status.notin_(["final", "cancelled"]),
                    )
                )
            )
        client = SportsGameOddsClient(config("SPORTSGAMEODDS_API_KEY", default=""))
        payload, usage = client.fetch(now, ids)
        events, errors = parse_response(payload)
        if errors:
            raise ProviderError(
                f"Received {len(errors)} invalid events; no changes applied."
            )

        report = {
            "mode": "apply" if args.apply else "preview",
            "games_received": len(events),
            "usage": usage,
        }
        if args.apply:
            with SessionLocal() as db:
                report["database"] = import_events(db, events, now)
        else:
            report["games"] = [
                {
                    "matchup": f"{event.away} @ {event.home}",
                    "props": [
                        {"name": m.name, "category": m.category, "line": m.line}
                        for m in select_markets(event)
                    ],
                }
                for event in events
                if event.status == "scheduled"
                and now < event.kickoff <= now + timedelta(days=14)
            ]
            report["note"] = (
                "Current source candidates only; existing published lines stay fixed. "
                "Run with --apply to fetch and publish."
            )
        print(json.dumps(report, indent=2))
    except (ProviderError, ValueError, SQLAlchemyError) as exc:
        message = (
            str(exc)
            if isinstance(exc, ProviderError)
            else "Import failed: check the provider response and database migrations."
        )
        parser.exit(1, message + "\n")


if __name__ == "__main__":
    main()
