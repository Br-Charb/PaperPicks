import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db
from app.core.security import create_access_token, hash_password
from app.db import Base
from app.main import get_application
from app.models.user import User


@pytest.fixture
def test_db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session = Session(engine)
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture
def client(test_db_session):
    app = get_application()

    def override_get_db():
        yield test_db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _user(db, username, balance, status="active"):
    user = User(
        username=username,
        email=f"{username}@example.com",
        hashed_password=hash_password("password123"),
        balance=balance,
        account_status=status,
    )
    db.add(user)
    db.commit()
    return user


def _headers(username):
    token = create_access_token({"sub": username, "role": "member"})
    return {"Authorization": f"Bearer {token}"}


def test_requires_login(client):
    assert client.get("/api/leaderboard").status_code == 401


def test_sorted_by_balance_highest_first(client, test_db_session):
    _user(test_db_session, "low", 500)
    _user(test_db_session, "high", 20000)
    _user(test_db_session, "mid", 10000)

    res = client.get("/api/leaderboard", headers=_headers("mid"))

    assert res.status_code == 200
    entries = res.json()["entries"]
    assert [e["username"] for e in entries] == ["high", "mid", "low"]
    assert [e["rank"] for e in entries] == [1, 2, 3]


def test_suspended_users_are_left_out(client, test_db_session):
    _user(test_db_session, "me", 10000)
    _user(test_db_session, "banned", 99999, status="suspended")

    entries = client.get("/api/leaderboard", headers=_headers("me")).json()["entries"]

    assert [e["username"] for e in entries] == ["me"]


def test_suspended_users_do_not_push_down_ranks(client, test_db_session):
    _user(test_db_session, "me", 10000)
    _user(test_db_session, "banned", 99999, status="suspended")

    me = client.get("/api/leaderboard", headers=_headers("me")).json()["current_user"]

    assert me["rank"] == 1


def test_ties_share_a_rank(client, test_db_session):
    _user(test_db_session, "a", 5000)
    _user(test_db_session, "b", 5000)
    _user(test_db_session, "c", 100)

    entries = client.get("/api/leaderboard", headers=_headers("c")).json()["entries"]

    assert [e["rank"] for e in entries] == [1, 1, 3]


def test_current_user_is_flagged(client, test_db_session):
    _user(test_db_session, "other", 20000)
    _user(test_db_session, "me", 10000)

    body = client.get("/api/leaderboard", headers=_headers("me")).json()

    flags = {e["username"]: e["is_current_user"] for e in body["entries"]}
    assert flags == {"other": False, "me": True}
    assert body["current_user"] == {
        "rank": 2, "username": "me", "balance": 10000, "is_current_user": True,
    }


def test_current_user_rank_returned_outside_limit(client, test_db_session):
    for i in range(3):
        _user(test_db_session, f"top{i}", 50000 - i)
    _user(test_db_session, "me", 10)

    body = client.get("/api/leaderboard?limit=2", headers=_headers("me")).json()

    assert len(body["entries"]) == 2
    assert body["current_user"]["rank"] == 4


@pytest.mark.parametrize("limit", [0, 101])
def test_limit_must_be_in_range(client, test_db_session, limit):
    _user(test_db_session, "me", 10000)
    res = client.get(f"/api/leaderboard?limit={limit}", headers=_headers("me"))
    assert res.status_code == 422


def test_users_table_has_leaderboard_index(test_db_session):
    indexes = inspect(test_db_session.get_bind()).get_indexes("users")
    assert any(
        i["name"] == "ix_users_status_balance"
        and i["column_names"] == ["account_status", "balance"]
        for i in indexes
    )
