"""Fetch and preview pending bet outcomes. Does not settle bets or pay users."""

import argparse
import json
from dataclasses import asdict

from sqlalchemy.exc import SQLAlchemyError

from app.core.config import config
from app.db import SessionLocal
from app.providers.client import ProviderError, SportsGameOddsClient
from app.services.bet_results import preview_bet_results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        client = SportsGameOddsClient(config("SPORTSGAMEODDS_API_KEY", default=""))
        with SessionLocal() as db:
            previews, usage = preview_bet_results(db, client)
        print(
            json.dumps(
                {
                    "mode": "preview",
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
