"""Check pending bet outcomes; use --apply to save results and pay settled bets."""

import argparse
import json
from dataclasses import asdict

from sqlalchemy.exc import SQLAlchemyError

from app.core.config import config
from app.db import SessionLocal
from app.providers.client import ProviderError, SportsGameOddsClient
from app.services.bet_results import preview_bet_results
from app.services.settlement import settle_pending_bets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Save results and credit payouts")
    args = parser.parse_args()
    try:
        client = SportsGameOddsClient(config("SPORTSGAMEODDS_API_KEY", default=""))
        with SessionLocal() as db:
            settlement = None
            if args.apply:
                previews, usage, settlement = settle_pending_bets(db, client)
            else:
                previews, usage = preview_bet_results(db, client)
        print(
            json.dumps(
                {
                    "mode": "apply" if args.apply else "preview",
                    "settlement": settlement,
                    "usage": usage,
                    "legs": [asdict(result) for result in previews],
                },
                indent=2,
            )
        )
    except (ProviderError, SQLAlchemyError) as exc:
        message = (
            str(exc)
            if isinstance(exc, ProviderError)
            else "Result check failed: verify the database connection and migrations."
        )
        parser.exit(1, message + "\n")


if __name__ == "__main__":
    main()
