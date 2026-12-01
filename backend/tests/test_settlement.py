from dataclasses import replace

import pytest
from sqlalchemy import event

from app.models import BetLeg, Prop
from app.services.bet_results import BetLegResult
from app.services.settlement import settle_pending_bets
from tests.test_bet_results import NOW, add_bet, setup


def test_confirmed_results_pay_winner_once_and_save_evidence(setup):
    db, user, prop, client, _ = setup
    winner = add_bet(db, user, prop, 193.5)
    loser = add_bet(db, user, prop, 194.5)
    _, _, report = settle_pending_bets(db, client, NOW)
    assert report['credited_points'] == 150
    assert (winner.status, loser.status, user.balance) == ('won', 'lost', 1050)
    assert winner.legs[0].actual_value == 194
    assert winner.legs[0].checked_at is not None
    assert winner.legs[0].line_snapshot == 193.5
    assert prop.line == 250.5
    client.reset_mock()
    _, _, again = settle_pending_bets(db, client, NOW)
    assert again['credited_points'] == 0
    assert user.balance == 1050
    client.fetch_results.assert_not_called()


@pytest.mark.parametrize('wager', [100, 3])
@pytest.mark.parametrize('outcomes,status,payout', [
    (['won', 'push'], 'won', 150),
    (['won', 'cancelled'], 'won', 150),
    (['push', 'cancelled'], 'cancelled', 100),
    (['lost', 'push'], 'lost', 0),
    (['won', 'pending'], 'pending', 0),
    (['won', 'needs_review'], 'pending', 0),
    (['lost', 'pending'], 'pending', 0),
])
def test_voids_and_unconfirmed_results(setup, monkeypatch, outcomes, status, payout, wager):
    payout = round(payout * wager / 100)
    db, user, prop, client, _ = setup
    bet = add_bet(db, user, prop)
    other = Prop(game=prop.game, player_name='Other Player', stat_category='Receiving Yards',
                 line=20.5, status='published', provider_key='other')
    db.add(other)
    db.flush()
    bet.legs.append(BetLeg(prop_id=other.id, pick='over', line_snapshot=20.5))
    bet.wager = wager
    bet.multiplier, bet.potential_payout = 2, 2 * wager
    db.commit()
    results = [BetLegResult(bet.id, leg.id, leg.prop_id, leg.pick, leg.line_snapshot,
                           194 if outcome in ('won', 'lost', 'push') else None,
                           outcome, 'test_result') for leg, outcome in zip(bet.legs, outcomes)]
    monkeypatch.setattr('app.services.settlement.preview_bet_results', lambda *a: (results, {}))
    settle_pending_bets(db, client, NOW)
    assert bet.status == status
    assert bet.actual_payout == payout
    assert user.balance == 900 + payout
    assert bet.multiplier == 2
    assert bet.potential_payout == 2 * wager
    if status == 'pending':
        assert bet.settled_at is None
        results[1] = replace(results[1], outcome='won', actual_value=25)
        settle_pending_bets(db, client, NOW)
        assert bet.status == ('lost' if outcomes[0] == 'lost' else 'won')


def test_payout_failure_rolls_back_legs_and_bet(setup):
    db, user, prop, client, _ = setup
    bet = add_bet(db, user, prop)
    engine = db.get_bind()
    def fail_credit(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith('UPDATE users'):
            raise RuntimeError('simulated credit failure')
    event.listen(engine, 'before_cursor_execute', fail_credit)
    try:
        with pytest.raises(RuntimeError, match='simulated'):
            settle_pending_bets(db, client, NOW)
    finally:
        event.remove(engine, 'before_cursor_execute', fail_credit)
    assert bet.status == 'pending'
    assert bet.legs[0].status == 'pending'
    assert bet.legs[0].checked_at is None
    assert user.balance == 900


def test_provider_failure_does_not_change_bets(setup):
    from app.providers.client import ProviderError
    db, user, prop, client, _ = setup
    bet = add_bet(db, user, prop)
    client.fetch_results.side_effect = ProviderError('unavailable')
    with pytest.raises(ProviderError):
        settle_pending_bets(db, client, NOW)
    assert bet.status == 'pending'
    assert user.balance == 900


def test_concurrent_runs_credit_once(setup, tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from app.db import Base
    from app.models import User
    from app.services.bet_results import preview_bet_results

    db, user, prop, client, _ = setup
    add_bet(db, user, prop)
    engine = create_engine(f"sqlite:///{tmp_path / 'concurrent.db'}")
    Base.metadata.create_all(engine)
    # Copy the fixture to a file database shared by independent worker sessions.
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            rows = [dict(row) for row in db.execute(select(table)).mappings()]
            if rows:
                conn.execute(table.insert(), rows)
    barrier = Barrier(2)
    def synchronized_preview(*args):
        results = preview_bet_results(*args)
        barrier.wait(timeout=10)
        return results
    monkeypatch.setattr('app.services.settlement.preview_bet_results', synchronized_preview)
    def run():
        with Session(engine) as session:
            return settle_pending_bets(session, client, NOW)[2]['credited_points']
    with ThreadPoolExecutor(max_workers=2) as pool:
        credits = list(pool.map(lambda _: run(), range(2)))
    assert sorted(credits) == [0, 150]
    with Session(engine) as session:
        assert session.get(User, user.id).balance == 1050
    engine.dispose()
