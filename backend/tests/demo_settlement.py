"""Local presentation demo using saved API results, never the configured app DB.

Run python -m tests.demo_settlement, then repeat with --settle after viewing
pending bets. Use --database with a new file path to start a fresh demo.
"""
import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Bet, BetLeg, Game, Prop, User
from app.services.settlement import settle_pending_bets

FIXTURE = Path(__file__).parent / 'fixtures/sportsgameodds-finalized.json'


class SavedResults:
    def fetch_results(self, event_ids):
        payload = json.loads(FIXTURE.read_text())
        payload['data'] = [event for event in payload['data'] if event['eventID'] in event_ids]
        return payload, {'requests': 0, 'source': 'saved_demo_response'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, default=Path('/tmp/paperpicks-settlement-demo.db'))
    parser.add_argument('--settle', action='store_true')
    args = parser.parse_args()
    path = args.database.resolve()
    if args.settle and not path.is_file():
        parser.error('Create the demo first without --settle.')
    if not args.settle and path.exists():
        parser.error('Demo already exists. Use --settle, or --database with a new path.')
    engine = create_engine(f'sqlite:///{path}')
    if args.settle:
        with Session(engine) as db:
            users = db.query(User).all()
            if len(users) != 1 or users[0].username != 'settlementdemo':
                parser.error('This is not an isolated settlement demo database.')
            _, _, report = settle_pending_bets(db, SavedResults())
            print(json.dumps(report, indent=2))
            print('Balance:', db.get(User, users[0].id).balance)
        return
    cfg = Config(str(Path(__file__).parents[1] / 'alembic.ini'))
    with engine.connect() as connection:
        cfg.attributes['connection'] = connection
        command.upgrade(cfg, 'head')
    raw = json.loads(FIXTURE.read_text())['data'][0]
    with Session(engine) as db:
        user = User(username='settlementdemo', email='settlementdemo@example.com',
                    hashed_password=hash_password('DemoPass123!'), balance=9700)
        game = Game(away_team='IND', home_team='HOU', status='final',
                    kickoff_at=datetime.now(timezone.utc) - timedelta(days=2),
                    provider_event_id=raw['eventID'],
                    home_provider_id=raw['teams']['home']['teamID'],
                    away_provider_id=raw['teams']['away']['teamID'])
        passing = Prop(game=game, player_name='C.J. Stroud', stat_category='Passing Yards',
                       line=193.5, status='locked', provider_key='passing_yards:CJ_STROUD_1_NFL',
                       provider_market_id='passing_yards-CJ_STROUD_1_NFL-game-ou-over',
                       provider_player_id='CJ_STROUD_1_NFL', provider_team_id=game.home_provider_id)
        spread = Prop(game=game, player_name='Houston Texans', stat_category='Game Outcome',
                      line=23, status='locked', provider_key='spread',
                      provider_market_id='points-home-game-sp-home', provider_team_id=game.home_provider_id)
        db.add_all([user, passing, spread])
        db.flush()
        for prop, pick in [(passing, 'over'), (passing, 'under'), (spread, 'over')]:
            db.add(Bet(user_id=user.id, wager=100, multiplier=1.5, potential_payout=150,
                       legs=[BetLeg(prop_id=prop.id, pick=pick, line_snapshot=prop.line)]))
        db.commit()
    print(f'DATABASE_URL=sqlite:///{path}')
    print('Login: settlementdemo / DemoPass123!')
    print('Three pending bets; balance 9700. Run with --settle to apply saved results.')
    print('Expected: one win (150), one loss (0), one push/refund (100); balance 9950.')


if __name__ == '__main__':
    main()
