"""Saved provider response tests: no API credentials or calls required."""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.db import Base
from app.models import Game, Prop
from app.providers.sportsgameodds import parse_response, select_markets
from app.services.prop_import import import_events

NOW = datetime(2026, 11, 28, tzinfo=timezone.utc)


@pytest.fixture
def payload():
    return json.loads(
        (Path(__file__).parent / "fixtures/sportsgameodds.json").read_text()
    )


@pytest.fixture
def engine():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


def test_real_snapshot_selection(payload):
    events, errors = parse_response(payload)
    assert not errors
    assert len(events) == 2
    for event in events:
        selected = select_markets(event)
        assert len(selected) == 11
        for team in (event.home_id, event.away_id):
            markets = [m for m in selected if m.team_id == team]
            assert len([m for m in markets if m.category == "Rushing Yards"]) == 1
            assert len([m for m in markets if m.category == "Receiving Yards"]) == 2
            qb = next(m for m in markets if m.category == "Passing Yards")
            assert (
                next(m for m in markets if m.category == "Passing TDs").player_id
                == qb.player_id
            )
        assert all("-game-" in m.odd_id for m in selected)
    by_name = {
        m.name: m.line
        for m in select_markets(events[0])
        if m.category == "Receiving Yards"
    }
    assert by_name == {
        "Zay Flowers": 74.5,
        "Rashod Bateman": 32.5,
        "Nico Collins": 60.5,
        "Tank Dell": 33.5,
    }


def test_malformed_unavailable_and_non_full_game_excluded(payload):
    events, _ = parse_response(payload)
    target = select_markets(events[0])[0]
    raw = payload["data"][0]
    market = raw["odds"][target.odd_id]
    market["byBookmaker"]["fanduel"]["available"] = False
    parsed, _ = parse_response(payload)
    assert target.key not in {m.key for m in select_markets(parsed[0])}
    market["byBookmaker"]["fanduel"]["available"] = True
    market["byBookmaker"]["fanduel"]["overUnder"] = "NaN"
    parsed, _ = parse_response(payload)
    assert target.key not in {m.key for m in parsed[0].markets}
    market["periodID"] = "1h"
    parsed, _ = parse_response(payload)
    assert target.key not in {m.key for m in parsed[0].markets}


@pytest.mark.parametrize("handicap", [0, -7])
def test_integer_spread(payload, handicap):
    raw = payload["data"][0]
    for market in raw["odds"].values():
        if market["statID"] == "points" and market["periodID"] == "game":
            book = market["byBookmaker"].get("fanduel")
            if book:
                book["spread"] = (
                    handicap if market["statEntityID"] == "home" else -handicap
                )
    events, errors = parse_response(payload)
    assert not errors
    spread = next(m for m in select_markets(events[0]) if m.key == "spread")
    assert spread.line == -handicap
    assert spread.team_id == events[0].home_id


def test_repeat_import_preserves_original_line_and_identity(engine, payload):
    events, _ = parse_response(payload)
    with Session(engine) as db:
        assert import_events(db, events, NOW)["props_created"] == 22
        before = {
            p.provider_key + str(p.game_id): (p.id, p.line, p.player_name)
            for p in db.scalars(select(Prop))
        }
        db.rollback()
        for event in events:
            for market in event.markets:
                market.line += 10 if market.category != "Game Outcome" else 0
        assert import_events(db, events, NOW)["props_created"] == 0
        after = {
            p.provider_key + str(p.game_id): (p.id, p.line, p.player_name)
            for p in db.scalars(select(Prop))
        }
        assert before == after


def test_unavailable_manual_override_and_disabled(engine, payload):
    events, _ = parse_response(payload)
    with Session(engine) as db:
        import_events(db, events, NOW)
        props = list(db.scalars(select(Prop).order_by(Prop.id)))
        paused_id, override_id, disabled_id = [p.id for p in props[:3]]
        props[1].manual_override = True
        props[2].import_disabled = True
        db.commit()
        for event in events:
            for market in event.markets:
                market.available = False
        import_events(db, events, NOW)
        assert not db.get(Prop, paused_id).is_open_for_picks(NOW)
        assert db.get(Prop, override_id).is_open_for_picks(NOW)
        assert not db.get(Prop, disabled_id).is_open_for_picks(NOW)
        assert len(list(db.scalars(select(Prop)))) == 22


def test_cancelled_game_closes_props_without_settling(engine, payload):
    events, _ = parse_response(payload)
    with Session(engine) as db:
        import_events(db, events, NOW)
        events[0].status = "cancelled"
        import_events(db, events, NOW)
        game = db.scalar(
            select(Game).where(Game.provider_event_id == events[0].event_id)
        )
        assert all(
            p.status == "published" and not p.is_open_for_picks(NOW) for p in game.props
        )


def test_migration_preserves_legacy_and_accepts_new_categories(tmp_path):
    engine = create_engine("sqlite:///" + str(tmp_path / "migration.db"))
    config = Config("alembic.ini")
    with engine.connect() as conn:
        config.attributes["connection"] = conn
        command.upgrade(config, "0001")
        conn.execute(
            text(
                "INSERT INTO games (id,away_team,home_team,kickoff_at) VALUES (1,'BUF','KC','2026-12-01 12:00:00')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO props (id,game_id,player_name,stat_category,line) VALUES (1,1,'Legacy','TDs',1.5)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO users (id,username,email,hashed_password) VALUES (1,'legacy','legacy@example.com','unused')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO bets (id,user_id,wager,multiplier,potential_payout) VALUES (1,1,100,1.5,150)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO bet_legs (id,bet_id,prop_id,pick,line_snapshot) VALUES (1,1,1,'over',1.5)"
            )
        )
        conn.commit()
        command.upgrade(config, "head")
        assert conn.execute(
            text("SELECT prop_id,line_snapshot,status FROM bet_legs WHERE id=1")
        ).one() == (1, 1.5, "pending")
        assert conn.execute(
            text("SELECT stat_category,line,source_available FROM props WHERE id=1")
        ).one() == ("TDs", 1.5, 1)
        conn.execute(
            text(
                "INSERT INTO props (game_id,player_name,stat_category,line) VALUES (1,'QB','Passing TDs',1.5),(1,'KC','Game Outcome',0)"
            )
        )
        assert conn.execute(text("PRAGMA foreign_key_check")).all() == []
        conn.commit()
    engine.dispose()


def test_older_snapshot_cannot_restore_availability(engine, payload):
    from datetime import timedelta

    events, _ = parse_response(payload)
    with Session(engine) as db:
        import_events(db, events, NOW)
        target = select_markets(events[0])[0]
        for market in events[0].markets:
            market.updated_at += timedelta(hours=1)
            if market.key == target.key:
                market.available = False
        import_events(db, events, NOW)
        older, _ = parse_response(payload)
        assert (
            import_events(db, older, NOW)["skipped"][0]["reason"]
            == "older_market_snapshot"
        )
        prop = db.scalar(select(Prop).where(Prop.provider_key == target.key))
        assert not prop.source_available
