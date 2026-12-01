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


def test_result_fetch_empty_skips_api():
    client = client_for()
    payload, report = client.fetch_results([])
    assert payload["data"] == []
    assert report["requests"] == 0
    client.session.get.assert_not_called()


def test_result_fetch_deduplicates_and_reports_missing():
    client = client_for(
        usage(),
        {
            "success": True,
            "data": [{"eventID": "a", "status": {"finalized": False}}],
        },
    )
    payload, report = client.fetch_results(["a", "a", "missing"])
    assert len(payload["data"]) == 1
    assert report["missing_event_ids"] == ["missing"]
    params = client.session.get.call_args_list[1].kwargs["params"]
    assert params["eventIDs"] == "a,missing"
    assert params["includeOpposingOdds"] == "true"
    assert "finalized" not in params
    assert "oddsAvailable" not in params


def test_result_fetch_batches_and_paginates():
    ids = [f"game{i:02}" for i in range(26)]
    client = client_for(
        usage(),
        {
            "success": True,
            "data": [{"eventID": i} for i in ids[:10]],
            "nextCursor": "next",
        },
        {"success": True, "data": [{"eventID": i} for i in ids[10:25]]},
        {"success": True, "data": [{"eventID": ids[25]}]},
    )
    payload, report = client.fetch_results(ids)
    assert len(payload["data"]) == 26
    assert report["missing_event_ids"] == []
    calls = client.session.get.call_args_list
    assert calls[2].kwargs["params"]["cursor"] == "next"
    assert "cursor" not in calls[3].kwargs["params"]
    assert calls[3].kwargs["params"]["eventIDs"] == ids[25]


@pytest.mark.parametrize(
    "rows",
    [
        [{"eventID": "unexpected"}],
        [{"eventID": "a"}, {"eventID": "a"}],
        [{"eventID": ["a"]}],
        None,
    ],
)
def test_result_fetch_rejects_invalid_response(rows):
    client = client_for(usage(), {"success": True, "data": rows})
    with pytest.raises(ProviderError):
        client.fetch_results(["a"])


def test_result_fetch_rejects_repeated_cursor():
    client = client_for(
        usage(),
        {"success": True, "data": [], "nextCursor": "same"},
        {"success": True, "data": [], "nextCursor": "same"},
    )
    with pytest.raises(ProviderError, match="cursor"):
        client.fetch_results(["a"])


def test_result_fetch_stops_on_quota_or_http_failure():
    client = client_for(usage(2400))
    with pytest.raises(ProviderError, match="reserve"):
        client.fetch_results(["a"])
    assert client.session.get.call_count == 1
    # A failed later page must not return a partially fetched result.
    client = client_for(
        usage(),
        {"success": True, "data": [{"eventID": "a"}], "nextCursor": "next"},
    )
    responses = list(client.session.get.side_effect)
    responses.append(Mock(status_code=503))
    client.session.get.side_effect = responses
    with pytest.raises(ProviderError, match="HTTP 503"):
        client.fetch_results(["a", "b"])


def test_fetched_saved_response_can_be_parsed():
    import json
    from pathlib import Path
    from app.providers.results import parse_prop_result

    saved = json.loads(
        (Path(__file__).parent / "fixtures/sportsgameodds-finalized.json").read_text()
    )
    ids = [e["eventID"] for e in saved["data"]]
    client = client_for(usage(), saved)
    payload, report = client.fetch_results(ids)
    game = payload["data"][0]
    result = parse_prop_result(
        game,
        event_id=game["eventID"],
        market_id="passing_yards-CJ_STROUD_1_NFL-game-ou-over",
        category="Passing Yards",
        team_id="HOUSTON_TEXANS_NFL",
        player_id="CJ_STROUD_1_NFL",
    )
    assert report["missing_event_ids"] == []
    assert result.actual_value == 194


@pytest.mark.parametrize("ids", ["game123", None, [""], ["a,b"], [42]])
def test_result_fetch_rejects_bad_input_before_api_call(ids):
    client = client_for()
    with pytest.raises(ProviderError):
        client.fetch_results(ids)
    client.session.get.assert_not_called()


def test_result_fetch_rejects_oversized_batch_before_api_call():
    client = client_for()
    with pytest.raises(ProviderError, match="100"):
        client.fetch_results([f"game{i}" for i in range(101)])
    client.session.get.assert_not_called()
