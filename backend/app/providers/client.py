"""Bounded server-side access. Error messages never include credentials or URLs."""

import time
from datetime import datetime, timedelta
import requests
from app.providers.sportsgameodds import BOOKMAKER, MARKETS


class ProviderError(RuntimeError):
    pass


class SportsGameOddsClient:
    def __init__(
        self, api_key: str, *, session=None, sleep=time.sleep, max_requests=10
    ):
        if not api_key.strip():
            raise ProviderError("SPORTSGAMEODDS_API_KEY is missing")
        self.session = session or requests.Session()
        self.api_key = api_key.strip()
        self.sleep = sleep
        self.requests = 0
        self.max_requests = max_requests

    def get(self, path, params=None):
        if self.requests >= self.max_requests:
            raise ProviderError("Import request budget reached; no changes applied")
        if self.requests:
            self.sleep(6.1)  # Free account: at most 10 requests per minute.
        self.requests += 1
        try:
            response = self.session.get(
                "https://api.sportsgameodds.com/v2/" + path,
                headers={"x-api-key": self.api_key},
                params=params,
                timeout=(5, 30),
            )
        except requests.RequestException:
            raise ProviderError(
                "Provider connection failed; retry the import later"
            ) from None
        if response.status_code != 200:
            raise ProviderError(
                f"Provider returned HTTP {response.status_code}; no changes applied"
            )
        try:
            result = response.json()
        except ValueError:
            raise ProviderError("Provider returned invalid JSON") from None
        if not isinstance(result, dict) or result.get("success") is not True:
            raise ProviderError("Provider returned an unsuccessful response")
        return result

    def fetch(self, now: datetime, known_ids=(), horizon_days=14, max_events=64):
        usage = self.get("account/usage").get("data")
        if not isinstance(usage, dict):
            raise ProviderError("Missing account usage information")
        limits = usage.get("rateLimits", {}).get("per-month", {})
        maximum, used = limits.get("max-entities"), limits.get("current-entities")
        if not isinstance(maximum, int) or not isinstance(used, int):
            raise ProviderError(
                "Cannot verify monthly quota; refusing unbounded import"
            )
        if maximum - used < max_events + len(known_ids) + 100:
            raise ProviderError("Monthly quota reserve reached; import stopped")
        params = {
            "leagueID": "NFL",
            "startsAfter": now.isoformat(),
            "startsBefore": (now + timedelta(days=horizon_days)).isoformat(),
            "oddID": MARKETS,
            "includeOpposingOdds": "true",
            "bookmakerID": BOOKMAKER,
            "limit": min(max_events, 50),
        }
        events, seen, cursors = [], set(), set()
        while True:
            page = self.get("events", params)
            rows = page.get("data")
            if not isinstance(rows, list):
                raise ProviderError("Missing event list")
            if len(events) + len(rows) > max_events:
                raise ProviderError("Event budget reached; no partial import applied")
            for row in rows:
                if (
                    not isinstance(row, dict)
                    or not row.get("eventID")
                    or row["eventID"] in seen
                ):
                    raise ProviderError(
                        "Invalid or duplicated event identity across pages"
                    )
                seen.add(row["eventID"])
                events.append(row)
            cursor = page.get("nextCursor")
            if not cursor:
                break
            if cursor in cursors:
                raise ProviderError("Provider repeated its pagination cursor")
            cursors.add(cursor)
            params = {**params, "cursor": cursor}
        missing = sorted(set(known_ids) - seen)
        # Explicit IDs ignore date/status filters: the parser checks every returned status.
        for start in range(0, len(missing), 25):
            page = self.get(
                "events",
                {
                    "eventIDs": ",".join(missing[start : start + 25]),
                    "oddID": MARKETS,
                    "includeOpposingOdds": "true",
                    "bookmakerID": BOOKMAKER,
                    "limit": 50,
                },
            )
            if not isinstance(page.get("data"), list) or page.get("nextCursor"):
                raise ProviderError("Incomplete tracked-event response")
            events.extend(page["data"])
        return {"success": True, "data": events}, {
            "tier": usage.get("tier"),
            "monthly_used_before": used,
            "monthly_limit": maximum,
            "event_objects_received": len(events),
            "requests": self.requests,
        }
