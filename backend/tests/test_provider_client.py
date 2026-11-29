from datetime import datetime, timezone
from unittest.mock import Mock

import pytest
import requests

from app.providers.client import ProviderError, SportsGameOddsClient


def client_for(*responses):
    session = Mock()
    session.get.side_effect = [
        Mock(status_code=200, json=Mock(return_value=r)) for r in responses
    ]
    return SportsGameOddsClient("test-key", session=session, sleep=Mock())


def usage(used=0):
    return {
        "success": True,
        "data": {
            "tier": "amateur",
            "rateLimits": {
                "per-month": {"max-entities": 2500, "current-entities": used}
            },
        },
    }


def test_paginated_fetch_and_tracked_ids():
    client = client_for(
        usage(),
        {"success": True, "data": [{"eventID": "a"}], "nextCursor": "page2"},
        {"success": True, "data": [{"eventID": "b"}]},
        {"success": True, "data": [{"eventID": "old"}]},
    )
    data, report = client.fetch(datetime.now(timezone.utc), ["old"])
    assert [e["eventID"] for e in data["data"]] == ["a", "b", "old"]
    assert report["requests"] == 4
    calls = client.session.get.call_args_list
    assert calls[2].kwargs["params"]["cursor"] == "page2"
    assert calls[3].kwargs["params"]["eventIDs"] == "old"
    assert calls[1].kwargs["params"]["bookmakerID"] == "fanduel"
    assert client.sleep.call_count == 3


def test_quota_reserve_prevents_event_calls():
    client = client_for(usage(2400))
    with pytest.raises(ProviderError, match="reserve"):
        client.fetch(datetime.now(timezone.utc))
    assert client.session.get.call_count == 1


def test_event_budget_aborts_instead_of_truncating():
    client = client_for(
        usage(), {"success": True, "data": [{"eventID": "a"}, {"eventID": "b"}]}
    )
    with pytest.raises(ProviderError, match="budget"):
        client.fetch(datetime.now(timezone.utc), max_events=1)


def test_connection_error_does_not_expose_credentials():
    client = client_for()
    client.session.get.side_effect = requests.ConnectionError("test-key")
    with pytest.raises(ProviderError) as exc:
        client.get("events")
    assert "test-key" not in str(exc.value)
