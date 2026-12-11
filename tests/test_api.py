"""Tests for the Gulf Standard API (api/index.py).

Everything here runs offline: the Supabase client is replaced with a small
async-context-manager stand-in, and every "today" used to build a booking
payload is derived from the current date instead of a hard-coded value, so the
suite stays deterministic.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

import pytest
from fastapi.testclient import TestClient

import index

# The form is validated against the shop's own calendar, not the machine's, so
# boundary dates are built from index.shop_today(). Plain date.today() is used
# for offsets that are safe under any timezone skew (20 days out, next Sunday).
TODAY = date.today()
SHOP_TODAY = index.shop_today()

CODE_PATTERN = re.compile(r"^GS-[A-Z2-9]{4}-[A-Z2-9]{4}$")
LOOKALIKES = set("0O1IL")

DEMO_CODES = ["GS-DEMO-0001", "GS-DEMO-0002", "GS-DEMO-0003", "GS-DEMO-0004"]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


@pytest.fixture()
def client() -> TestClient:
    return TestClient(index.app)


def check(response: Any, status: int) -> Any:
    """Assert the status and the mandatory no-store header on every response."""
    assert response.status_code == status, response.text
    assert response.headers.get("cache-control") == "no-store"
    return response


@pytest.fixture()
def db_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Supabase configured, demo mode not forced: the API talks to the fake DB."""
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")
    monkeypatch.delenv("DEMO_MODE", raising=False)


@pytest.fixture()
def demo_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """No Supabase settings and no DEMO_MODE flag: demo mode is automatic."""
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    monkeypatch.delenv("DEMO_MODE", raising=False)


def next_open_day(start: date | None = None) -> date:
    """First weekday the shop is open, always within the 13-day window."""
    day = start or SHOP_TODAY
    # index.OPEN_WEEKDAYS uses the site's numbering (Sunday = 0), like the API.
    while day.isoweekday() % 7 not in index.OPEN_WEEKDAYS:
        day += timedelta(days=1)
    return day


def next_sunday(start: date | None = None) -> date:
    """Next Sunday strictly after `start`, well inside the booking window."""
    day = start or TODAY
    offset = (6 - day.weekday()) % 7
    return day + timedelta(days=offset or 7)


def booking_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": "Ana Maria Lopez",
        "phone": "+1 (813) 555-0199",
        "email": "ana@example.com",
        "vehicle": "suv",
        "service": "wash",
        "package": "signature",
        "coating": False,
        "locationType": "mobile",
        "preferredDate": next_open_day().isoformat(),
        "timeWindow": "morning",
        "notes": "Please call at the gate, unit 4412",
    }
    body.update(overrides)
    return body


def make_fake_db(
    *,
    select: Callable[[str, Any], Any] | None = None,
    insert: Callable[[str, Any], Any] | None = None,
    update: Callable[[str, Any], Any] | None = None,
    delete: Callable[[str, Any], Any] | None = None,
) -> tuple[type, list[tuple[str, str, Any]]]:
    """Return an index.SupabaseClient stand-in plus its call log.

    Handlers receive ``(table, payload)`` and their return value is passed back
    to the API. Update payloads are ``{"params": ..., "row": ...}``. Every call
    is recorded as ``(method, table, payload)`` in the shared ``calls`` list.
    """
    calls: list[tuple[str, str, Any]] = []
    handlers: dict[str, Callable[[str, Any], Any] | None] = {
        "select": select,
        "insert": insert,
        "update": update,
        "delete": delete,
    }

    async def dispatch(method: str, table: str, payload: Any) -> Any:
        calls.append((method, table, payload))
        handler = handlers[method]
        if handler is None:
            return [] if method == "select" else None
        return handler(table, payload)

    class FakeSupabase:
        @classmethod
        def from_env(cls) -> "FakeSupabase":
            return cls()

        async def __aenter__(self) -> "FakeSupabase":
            return self

        async def __aexit__(self, exc_type: Any, exc: Any, traceback: Any) -> bool:
            return False

        async def select(self, table: str, params: dict | None = None) -> Any:
            return await dispatch("select", table, params)

        async def insert(self, table: str, row: dict, returning: bool = True) -> Any:
            return await dispatch("insert", table, row)

        async def update(self, table: str, params: dict, row: dict) -> None:
            await dispatch("update", table, {"params": params, "row": row})

        async def delete(self, table: str, params: dict) -> None:
            await dispatch("delete", table, params)

    return FakeSupabase, calls


def calls_of(calls: list[tuple[str, str, Any]], method: str) -> list[tuple[str, str, Any]]:
    return [call for call in calls if call[0] == method]


# A realistic order row: the tracking view must never echo the private columns.
PRIVATE_ORDER: dict[str, Any] = {
    "id": "9f8e7d6c-5b4a-4321-8765-0f1e2d3c4b5a",
    "tracking_code": "GS-ABCD-EFGH",
    "name": "Ana Maria Lopez",
    "phone": "+1 (813) 555-0199",
    "email": "ana.lopez@example.com",
    "notes": "Please call at the gate, unit 4412",
    "vehicle": "suv",
    "service": "wash",
    "location_type": "mobile",
    "status": "in_progress",
    "estimated_ready": "2026-12-11",
    "timeline": [
        {"status": "in_progress", "at": "2026-12-09T10:00:00Z", "note": "Work started"}
    ],
}

PRIVATE_VALUES = (
    "Lopez",
    "Maria Lopez",
    PRIVATE_ORDER["phone"],
    "8135550199",
    PRIVATE_ORDER["email"],
    PRIVATE_ORDER["notes"],
    "4412",
    PRIVATE_ORDER["id"],
)


# ---------------------------------------------------------------------------
# 1. Validation
# ---------------------------------------------------------------------------


def test_empty_body_reports_every_required_field(client: TestClient) -> None:
    response = check(client.post("/api/bookings", json={}), 400)
    body = response.json()
    assert body["ok"] is False
    assert body["error"] == "validation"
    for field in (
        "name",
        "phone",
        "vehicle",
        "service",
        "locationType",
        "preferredDate",
        "timeWindow",
    ):
        assert field in body["fields"], field
        assert body["fields"][field] == "required"


def test_bad_phone_is_rejected(client: TestClient) -> None:
    response = check(client.post("/api/bookings", json=booking_body(phone="abc")), 400)
    body = response.json()
    assert body["error"] == "validation"
    assert body["fields"] == {"phone": "invalid"}


def test_unknown_vehicle_is_rejected(client: TestClient) -> None:
    response = check(
        client.post("/api/bookings", json=booking_body(vehicle="rocketship")), 400
    )
    body = response.json()
    assert body["fields"] == {"vehicle": "invalid"}


def test_preferred_date_far_future_and_past_are_out_of_range(client: TestClient) -> None:
    offsets = (TODAY + timedelta(days=20), SHOP_TODAY - timedelta(days=1))
    for when in offsets:
        response = check(
            client.post("/api/bookings", json=booking_body(preferredDate=when.isoformat())),
            400,
        )
        body = response.json()
        assert body["fields"]["preferredDate"] == "out_of_range", when.isoformat()


def test_sunday_within_window_is_closed(client: TestClient) -> None:
    """The shop is closed on Sundays (site hours + js/main.js agree).

    The date is always a future Sunday inside the booking window. If this
    fails with 200, the weekday numbering in api/index.py drifted from the
    site data (date.weekday() is Monday-based, the site data is Sunday-based).
    """
    sunday = next_sunday()
    # sanity: the chosen Sunday really is inside the shop's booking window
    assert sunday.strftime("%A") == "Sunday"
    assert SHOP_TODAY <= sunday <= SHOP_TODAY + timedelta(days=index.BOOKING_DAYS_AHEAD + 1)

    response = client.post(
        "/api/bookings", json=booking_body(preferredDate=sunday.isoformat())
    )
    assert response.status_code == 400, (
        f"Sunday {sunday.isoformat()} must be rejected as closed; got "
        f"{response.status_code} {response.json()}"
    )
    assert response.headers.get("cache-control") == "no-store"
    body = response.json()
    assert body["fields"]["preferredDate"] == "closed"


def test_non_json_content_type_is_415(client: TestClient) -> None:
    response = check(
        client.post(
            "/api/bookings",
            content=b"{}",
            headers={"Content-Type": "text/plain; charset=utf-8"},
        ),
        415,
    )
    assert response.json() == {"ok": False, "error": "content_type"}


def test_malformed_json_is_400(client: TestClient) -> None:
    response = check(
        client.post(
            "/api/bookings",
            content=b'{"name": "Ana" ',
            headers={"Content-Type": "application/json"},
        ),
        400,
    )
    body = response.json()
    assert body["ok"] is False
    assert body["error"] == "validation"
    assert body["fields"] == {"body": "invalid"}


# ---------------------------------------------------------------------------
# 2. Tracking codes: shape, alphabet, normalisation
# ---------------------------------------------------------------------------


def test_generate_code_shape_and_alphabet() -> None:
    for _ in range(300):
        code = index.generate_code()
        assert CODE_PATTERN.fullmatch(code), code
        assert not (set(code) & LOOKALIKES), code
        assert set(code[3:7] + code[8:12]) <= set(index.CODE_ALPHABET)


@pytest.mark.parametrize(
    "raw",
    [
        "GS-ABCD-EFGH",
        "gs-abcd-efgh",
        "Gs-AbCd-EfGh",
        "  gs abcd efgh  ",
        "gsabcd efgh",
        "G S A B C D E F G H",
        "gs demo 0002",
    ],
)
def test_normalize_code_accepts_messy_input(raw: str) -> None:
    expected = "GS-DEMO-0002" if "demo" in raw.lower() else "GS-ABCD-EFGH"
    assert index.normalize_code(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        None,
        12345,
        "",
        "   ",
        "hello there",
        "GS-ABCD-EFG",
        "GS-ABCD-EFGH-EXTRA",
        "not a tracking code",
    ],
)
def test_normalize_code_rejects_garbage(raw: Any) -> None:
    assert index.normalize_code(raw) is None


# ---------------------------------------------------------------------------
# 3. Uniqueness retry
# ---------------------------------------------------------------------------


def test_create_booking_retries_once_on_code_collision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts = {"insert": 0}

    def insert(table: str, row: dict) -> list[dict]:
        attempts["insert"] += 1
        if attempts["insert"] == 1:
            raise index.SupabaseError(409)
        return [{"id": "b1", "tracking_code": "GS-ABCD-EFGH"}]

    fake, calls = make_fake_db(insert=insert)
    monkeypatch.setattr(index, "SupabaseClient", fake)

    result = asyncio.run(index.create_booking_with_code({"name": "Ana"}))

    assert result == {"id": "b1", "tracking_code": "GS-ABCD-EFGH"}
    inserts = calls_of(calls, "insert")
    assert attempts["insert"] == 2
    assert len(inserts) == 2
    assert all(item[1] == "bookings" for item in inserts)
    assert all(CODE_PATTERN.fullmatch(item[2]["tracking_code"]) for item in inserts)


def test_create_booking_gives_up_after_five_collisions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def insert(table: str, row: dict) -> list[dict]:
        raise index.SupabaseError(409, "23505")

    fake, calls = make_fake_db(insert=insert)
    monkeypatch.setattr(index, "SupabaseClient", fake)

    with pytest.raises(index.SupabaseError) as excinfo:
        asyncio.run(index.create_booking_with_code({"name": "Ana"}))

    assert excinfo.value.status == 409
    assert index.CODE_ATTEMPTS == 5
    assert len(calls_of(calls, "insert")) == 5


def test_create_booking_does_not_retry_other_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def insert(table: str, row: dict) -> list[dict]:
        raise index.SupabaseError(500)

    fake, calls = make_fake_db(insert=insert)
    monkeypatch.setattr(index, "SupabaseClient", fake)

    with pytest.raises(index.SupabaseError) as excinfo:
        asyncio.run(index.create_booking_with_code({"name": "Ana"}))

    assert excinfo.value.status == 500
    assert len(calls_of(calls, "insert")) == 1


# ---------------------------------------------------------------------------
# 4. Tracking redaction
# ---------------------------------------------------------------------------


def test_tracking_payload_hides_personal_data() -> None:
    payload = index._tracking_payload(dict(PRIVATE_ORDER), demo=False)
    text = json.dumps(payload)

    assert payload["first_name"] == "Ana"
    assert "Ana" in text
    assert "tracking_code" in payload and payload["tracking_code"] == "GS-ABCD-EFGH"
    assert "demo" not in payload
    for secret in PRIVATE_VALUES:
        assert secret not in text, secret


def test_track_route_hides_personal_data(
    client: TestClient,
    db_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    event = {
        "status": "in_progress",
        "created_at": "2026-12-09T10:00:00Z",
        "note": "Work started",
    }

    def select(table: str, params: Any) -> list[dict]:
        return {
            "bookings": [dict(PRIVATE_ORDER)],
            "booking_events": [event],
            "rate_limits": [],
        }.get(table, [])

    fake, calls = make_fake_db(select=select)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    monkeypatch.setattr(index.random, "random", lambda: 1.0)  # no housekeeping

    response = check(client.get("/api/track/gs-abcd-efgh"), 200)
    body = response.json()

    assert body["ok"] is True
    assert body["tracking_code"] == "GS-ABCD-EFGH"
    assert body["first_name"] == "Ana"
    assert body["status"] == "in_progress"
    assert body["timeline"] == [
        {"status": "in_progress", "at": "2026-12-09T10:00:00Z", "note": "Work started"}
    ]
    assert "demo" not in body
    assert "Ana" in response.text
    for secret in PRIVATE_VALUES:
        assert secret not in response.text, secret

    booking_selects = [
        call for call in calls if call[0] == "select" and call[1] == "bookings"
    ]
    assert booking_selects


def test_track_route_404_when_code_is_unknown(
    client: TestClient,
    db_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake, calls = make_fake_db(select=lambda table, params: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)
    monkeypatch.setattr(index.random, "random", lambda: 1.0)

    response = check(client.get("/api/track/GS-ZZZZ-ZZZZ"), 404)
    assert response.json() == {"ok": False, "error": "not_found"}
    assert any(call[1] == "bookings" for call in calls)


# ---------------------------------------------------------------------------
# 5. Rate limit logic
# ---------------------------------------------------------------------------


def run_rate_limit(
    monkeypatch: pytest.MonkeyPatch,
    rows: list[dict] | None,
    *,
    key: str = "k",
    limit: int = 5,
    window: int = 600,
) -> tuple[bool, list[tuple[str, str, Any]]]:
    """Run check_rate_limit against a fake DB returning `rows` from select."""
    monkeypatch.setattr(index, "is_demo", lambda: False)
    monkeypatch.setattr(index.random, "random", lambda: 1.0)  # no housekeeping

    fake, calls = make_fake_db(select=lambda table, params: list(rows or []))
    monkeypatch.setattr(index, "SupabaseClient", fake)
    allowed = asyncio.run(index.check_rate_limit(key, limit, window))
    return allowed, calls


def recent_window_start() -> str:
    return index._iso_timestamp(datetime.now(timezone.utc))


def test_rate_limit_blocks_at_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    allowed, calls = run_rate_limit(
        monkeypatch,
        [{"key": "k", "count": 5, "window_start": recent_window_start()}],
    )
    assert allowed is False
    assert calls_of(calls, "insert") == []
    assert calls_of(calls, "update") == []


def test_rate_limit_counts_up_below_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    allowed, calls = run_rate_limit(
        monkeypatch,
        [{"key": "k", "count": 4, "window_start": recent_window_start()}],
    )
    assert allowed is True
    updates = calls_of(calls, "update")
    assert len(updates) == 1
    assert updates[0][1] == "rate_limits"
    assert updates[0][2]["row"] == {"count": 5}
    assert updates[0][2]["params"] == {"key": "eq.k"}


def test_rate_limit_inserts_first_hit(monkeypatch: pytest.MonkeyPatch) -> None:
    allowed, calls = run_rate_limit(monkeypatch, [])
    assert allowed is True
    inserts = calls_of(calls, "insert")
    assert len(inserts) == 1
    insert_row = inserts[0][2]
    assert inserts[0][1] == "rate_limits"
    assert insert_row["key"] == "k"
    assert insert_row["count"] == 1
    assert isinstance(insert_row["window_start"], str)


def test_rate_limit_resets_stale_window(monkeypatch: pytest.MonkeyPatch) -> None:
    stale = index._iso_timestamp(
        datetime.now(timezone.utc) - timedelta(seconds=7200)
    )
    allowed, calls = run_rate_limit(
        monkeypatch,
        [{"key": "k", "count": 5, "window_start": stale}],
    )
    assert allowed is True
    updates = calls_of(calls, "update")
    assert len(updates) == 1
    assert updates[0][2]["row"]["count"] == 1
    assert updates[0][2]["row"]["window_start"] != stale


def test_rate_limit_skips_database_in_demo_mode(
    monkeypatch: pytest.MonkeyPatch, demo_env: None
) -> None:
    def explode(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("demo mode must not touch the database")

    fake, calls = make_fake_db(select=explode, insert=explode, update=explode)
    monkeypatch.setattr(index, "SupabaseClient", fake)

    assert asyncio.run(index.check_rate_limit("k", 5, 600)) is True
    assert calls == []


# ---------------------------------------------------------------------------
# 6. Demo mode
# ---------------------------------------------------------------------------


def test_demo_booking_returns_sample_code(client: TestClient, demo_env: None) -> None:
    response = check(client.post("/api/bookings", json=booking_body()), 200)
    assert response.json() == {
        "ok": True,
        "tracking_code": "GS-DEMO-0001",
        "demo": True,
    }


def test_demo_tracking_returns_seeded_order(client: TestClient, demo_env: None) -> None:
    body = check(client.get("/api/track/GS-DEMO-0002"), 200).json()
    assert body["ok"] is True
    assert body["tracking_code"] == "GS-DEMO-0002"
    assert body["status"] == "in_progress"
    assert body["demo"] is True
    assert body["first_name"] == "Ana"
    assert body["timeline"]
    assert "phone" not in body and "email" not in body and "notes" not in body


def test_demo_tracking_accepts_lowercase_and_spaces(
    client: TestClient, demo_env: None
) -> None:
    canonical = check(client.get("/api/track/GS-DEMO-0002"), 200).json()
    messy = check(client.get("/api/track/gs%20demo%200002"), 200).json()
    dashed = check(client.get("/api/track/gs-demo-0002"), 200).json()

    def stable(body: dict) -> dict:
        # Demo timestamps are rebuilt per request, so compare the public shape
        # and the statuses rather than the exact clock values.
        copy = dict(body)
        copy["timeline"] = [event["status"] for event in body.get("timeline", [])]
        return copy

    assert stable(messy) == stable(canonical)
    assert stable(dashed) == stable(canonical)


def test_demo_unknown_and_malformed_codes_are_identical(
    client: TestClient, demo_env: None
) -> None:
    unknown = check(client.get("/api/track/GS-ZZZZ-ZZZZ"), 404)
    malformed = check(client.get("/api/track/definitely-not-a-code"), 404)

    assert unknown.json() == {"ok": False, "error": "not_found"}
    assert malformed.json() == unknown.json()
    assert malformed.text == unknown.text


def test_demo_config_lists_sample_codes(client: TestClient, demo_env: None) -> None:
    body = check(client.get("/api/config"), 200).json()
    assert body["demo"] is True
    assert body["tracking_prefix"] == "GS"
    assert body["sample_codes"] == DEMO_CODES
    assert list(index.DEMO_CODES) == DEMO_CODES


def test_config_without_database_hides_sample_codes(
    client: TestClient, db_env: None
) -> None:
    body = check(client.get("/api/config"), 200).json()
    assert body["demo"] is False
    assert body["sample_codes"] == []


# ---------------------------------------------------------------------------
# Booking route with a database (fake) present
# ---------------------------------------------------------------------------


def test_booking_saved_with_database_writes_row_and_event(
    client: TestClient,
    db_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def select(table: str, params: Any) -> list[dict]:
        return []  # empty rate_limits table: first hit for this IP

    def insert(table: str, row: dict) -> list[dict]:
        if table == "bookings":
            return [{"id": "b1", "tracking_code": row["tracking_code"]}]
        return []

    fake, calls = make_fake_db(select=select, insert=insert)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    monkeypatch.setattr(index.random, "random", lambda: 1.0)

    response = check(client.post("/api/bookings", json=booking_body(notes="unit 4412")), 200)
    body = response.json()

    assert body["ok"] is True
    assert CODE_PATTERN.fullmatch(body["tracking_code"])
    assert "demo" not in body

    inserts = calls_of(calls, "insert")
    tables = [item[1] for item in inserts]
    assert tables.count("bookings") == 1
    assert tables.count("booking_events") == 1

    booking_row = next(item[2] for item in inserts if item[1] == "bookings")
    event_row = next(item[2] for item in inserts if item[1] == "booking_events")
    assert booking_row["tracking_code"] == body["tracking_code"]
    assert booking_row["status"] == "new"
    assert event_row["booking_id"] == "b1"
    assert event_row["status"] == "new"
    assert event_row["customer_visible"] is True


# ---------------------------------------------------------------------------
# 7. Idempotency keys
# ---------------------------------------------------------------------------


def _keyed_select(stored: dict[str, dict]) -> Callable[[str, Any], list[dict]]:
    """Select handler that resolves booking lookups by idempotency_key."""

    def select(table: str, params: Any) -> list[dict]:
        if table == "bookings" and params and "idempotency_key" in params:
            key = params["idempotency_key"].removeprefix("eq.")
            row = stored.get(key)
            return [{"tracking_code": row["tracking_code"]}] if row else []
        return []

    return select


def test_booking_double_submit_returns_same_code(
    client: TestClient,
    db_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stored: dict[str, dict] = {}

    def insert(table: str, row: dict) -> list[dict]:
        if table == "bookings":
            stored[row["idempotency_key"]] = {"tracking_code": row["tracking_code"]}
            return [{"id": f"b{len(stored)}", "tracking_code": row["tracking_code"]}]
        return []

    fake, calls = make_fake_db(select=_keyed_select(stored), insert=insert)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    monkeypatch.setattr(index.random, "random", lambda: 1.0)

    payload = booking_body(idempotencyKey="submit-1")
    first = check(client.post("/api/bookings", json=payload), 200)
    second = check(client.post("/api/bookings", json=payload), 200)

    assert first.json()["ok"] is True
    assert second.json() == {
        "ok": True,
        "tracking_code": first.json()["tracking_code"],
    }
    booking_inserts = [c for c in calls_of(calls, "insert") if c[1] == "bookings"]
    event_inserts = [c for c in calls_of(calls, "insert") if c[1] == "booking_events"]
    assert len(booking_inserts) == 1
    assert booking_inserts[0][2]["idempotency_key"] == "submit-1"
    assert len(event_inserts) == 1  # the duplicate wrote no second event


def test_booking_unique_violation_on_retry_returns_existing_code(
    client: TestClient,
    db_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lookups = {"count": 0}

    def select(table: str, params: Any) -> list[dict]:
        if table == "bookings" and params and "idempotency_key" in params:
            lookups["count"] += 1
            # First check misses, the check after the 409 finds the winner.
            if lookups["count"] >= 2:
                return [{"tracking_code": "GS-AAAA-BBBB"}]
        return []

    def insert(table: str, row: dict) -> list[dict]:
        if table == "bookings":
            raise index.SupabaseError(409, "23505")
        return []

    fake, calls = make_fake_db(select=select, insert=insert)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    monkeypatch.setattr(index.random, "random", lambda: 1.0)

    response = check(
        client.post("/api/bookings", json=booking_body(idempotencyKey="race-1")), 200
    )
    assert response.json() == {"ok": True, "tracking_code": "GS-AAAA-BBBB"}
    booking_inserts = [c for c in calls_of(calls, "insert") if c[1] == "bookings"]
    assert len(booking_inserts) == 1
    # No event row: the lost-race path returned the winner's code untouched.
    assert not [c for c in calls_of(calls, "insert") if c[1] == "booking_events"]


@pytest.mark.parametrize(
    "bad_key",
    [
        "bad key!",
        "x" * (index.IDEMPOTENCY_KEY_MAX + 1),
        "semi;colon",
        12345,
    ],
)
def test_invalid_idempotency_key_is_ignored_and_booking_saves(
    client: TestClient,
    db_env: None,
    monkeypatch: pytest.MonkeyPatch,
    bad_key: Any,
) -> None:
    saved: dict[str, Any] = {}

    def insert(table: str, row: dict) -> list[dict]:
        if table == "bookings":
            saved.update(row)
            return [{"id": "b1", "tracking_code": row["tracking_code"]}]
        return []

    fake, calls = make_fake_db(insert=insert)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    monkeypatch.setattr(index.random, "random", lambda: 1.0)

    response = check(
        client.post("/api/bookings", json=booking_body(idempotencyKey=bad_key)), 200
    )
    assert CODE_PATTERN.fullmatch(response.json()["tracking_code"])
    assert saved["idempotency_key"] is None
    booking_lookups = [
        c for c in calls_of(calls, "select") if c[1] == "bookings"
    ]
    assert booking_lookups == []


# ---------------------------------------------------------------------------
# 8. Rate limit failure policy: public endpoints fail open
# ---------------------------------------------------------------------------


def test_booking_succeeds_when_rate_limit_check_raises(
    client: TestClient,
    db_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def select(table: str, params: Any) -> list[dict]:
        if table == "rate_limits":
            raise index.SupabaseError(503)
        return []

    def insert(table: str, row: dict) -> list[dict]:
        if table == "bookings":
            return [{"id": "b1", "tracking_code": row["tracking_code"]}]
        return []

    fake, calls = make_fake_db(select=select, insert=insert)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    monkeypatch.setattr(index.random, "random", lambda: 1.0)

    response = check(client.post("/api/bookings", json=booking_body()), 200)
    body = response.json()
    assert body["ok"] is True
    assert CODE_PATTERN.fullmatch(body["tracking_code"])
    assert "demo" not in body
    assert len([c for c in calls_of(calls, "insert") if c[1] == "bookings"]) == 1


def test_tracking_succeeds_when_rate_limit_check_raises(
    client: TestClient,
    db_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def select(table: str, params: Any) -> list[dict]:
        if table == "rate_limits":
            raise index.SupabaseError(503)
        return {
            "bookings": [dict(PRIVATE_ORDER)],
            "booking_events": [
                {
                    "status": "in_progress",
                    "created_at": "2026-12-09T10:00:00Z",
                    "note": "Work started",
                }
            ],
        }.get(table, [])

    fake, _ = make_fake_db(select=select)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    monkeypatch.setattr(index.random, "random", lambda: 1.0)

    response = check(client.get("/api/track/GS-ABCD-EFGH"), 200)
    body = response.json()
    assert body["ok"] is True
    assert body["tracking_code"] == "GS-ABCD-EFGH"
    assert body["status"] == "in_progress"
    assert body["first_name"] == "Ana"


# ---------------------------------------------------------------------------
# 9. /api/health
# ---------------------------------------------------------------------------


def test_health_in_demo_mode_reports_demo_and_no_tables(
    client: TestClient,
    demo_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def explode(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("health must not touch the database in demo mode")

    fake, calls = make_fake_db(select=explode, insert=explode)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.delenv("VERCEL_GIT_COMMIT_SHA", raising=False)
    for env_name in ("ANALYTICS_SALT", "CRON_SECRET", "META_CAPI_TOKEN", "GTM_API_SECRET"):
        monkeypatch.delenv(env_name, raising=False)

    response = check(client.get("/api/health"), 200)
    body = response.json()
    assert body["ok"] is True
    assert body["mode"] == "demo"
    assert body["tables"] is None
    assert body["admin_ready"] is False
    assert body["env"] == {
        "SUPABASE_URL": False,
        "SUPABASE_SERVICE_ROLE_KEY": False,
        "JWT_SECRET": False,
        "ANALYTICS_SALT": False,
        "CRON_SECRET": False,
        "META_CAPI_TOKEN": False,
        "GTM_API_SECRET": False,
        "DEMO_MODE": "unset",
    }
    assert body["vercel_env"] == "production"
    assert body["commit"] == "unset"
    assert body["reason"] == "missing_supabase_url"
    assert calls == []


def test_health_live_probes_each_table_independently(
    client: TestClient,
    db_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def select(table: str, params: Any) -> list[dict]:
        if table == "admins":
            raise index.SupabaseError(404)
        return [{"ok": 1}]

    fake, calls = make_fake_db(select=select)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.delenv("JWT_SECRET", raising=False)

    response = check(client.get("/api/health"), 200)
    body = response.json()
    assert body["ok"] is True
    assert body["mode"] == "live"
    assert body["tables"] == {
        "bookings": True,
        "booking_events": True,
        "admins": False,
        "rate_limits": True,
        "analytics_events": True,
        "facebook_events": True,
        "settings": True,
    }
    # Live, but no JWT secret and no admins table, so admin is not ready.
    assert body["admin_ready"] is False
    assert body["reason"] == "live"
    probed = [c[1] for c in calls_of(calls, "select")]
    assert set(probed) == set(index.HEALTH_TABLES)


def test_health_live_returns_false_booleans_when_probes_raise(
    client: TestClient,
    db_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def select(table: str, params: Any) -> list[dict]:
        raise index.SupabaseError(503)

    fake, _ = make_fake_db(select=select)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    monkeypatch.setenv("VERCEL_ENV", "production")

    response = check(client.get("/api/health"), 200)
    body = response.json()
    assert body["ok"] is True
    assert body["mode"] == "live"
    assert body["tables"] == {
        "bookings": False,
        "booking_events": False,
        "admins": False,
        "rate_limits": False,
        "analytics_events": False,
        "facebook_events": False,
        "settings": False,
    }
    assert body["admin_ready"] is False
    assert "error" not in response.text.lower()


# ---------------------------------------------------------------------------
# 9b. Health diagnostics (safe, non-secret)
# ---------------------------------------------------------------------------


def test_clean_env_strips_quotes_and_newlines() -> None:
    assert index._clean_env('" https://x.supabase.co "\n') == "https://x.supabase.co"
    assert index._clean_env("'abc'") == "abc"
    assert index._clean_env("  plain  ") == "plain"
    assert index._clean_env(None) == ""
    assert index._clean_env(123) == ""
    assert index._clean_env('"\n') == '"\n'.strip()  # too short after strip to unquote oddly


def test_health_preview_diagnostics_show_reason_live(
    client: TestClient,
    db_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.setenv("VERCEL_GIT_COMMIT_SHA", "abcdef1234567890")

    def select(table: str, params: Any) -> list[dict]:
        return [{"ok": 1}]

    fake, _ = make_fake_db(select=select)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    for env_name in ("ANALYTICS_SALT", "CRON_SECRET", "META_CAPI_TOKEN", "GTM_API_SECRET"):
        monkeypatch.delenv(env_name, raising=False)

    response = check(client.get("/api/health"), 200)
    body = response.json()
    assert body["ok"] is True
    assert body["mode"] == "live"
    assert isinstance(body["tables"], dict)
    assert body["env"] == {
        "SUPABASE_URL": True,
        "SUPABASE_SERVICE_ROLE_KEY": True,
        "JWT_SECRET": False,
        "ANALYTICS_SALT": False,
        "CRON_SECRET": False,
        "META_CAPI_TOKEN": False,
        "GTM_API_SECRET": False,
        "DEMO_MODE": "unset",
    }
    assert body["vercel_env"] == "preview"
    assert body["commit"] == "abcdef1"
    assert body["reason"] == "live"
    assert body["admin_ready"] is False


def test_health_admin_ready_needs_live_jwt_and_admins_table(
    client: TestClient,
    db_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JWT_SECRET", "test-jwt-secret")
    fake, _ = make_fake_db(select=lambda table, params: [{"ok": 1}])
    monkeypatch.setattr(index, "SupabaseClient", fake)

    body = check(client.get("/api/health"), 200).json()
    assert body["mode"] == "live"
    assert body["tables"]["admins"] is True
    assert body["admin_ready"] is True

    # A failing admins probe makes admin_ready false even with a JWT secret.
    def select(table: str, params: Any) -> list[dict]:
        if table == "admins":
            raise index.SupabaseError(503)
        return [{"ok": 1}]

    fake2, _ = make_fake_db(select=select)
    monkeypatch.setattr(index, "SupabaseClient", fake2)
    assert check(client.get("/api/health"), 200).json()["admin_ready"] is False


def test_health_commit_is_seven_safe_characters(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VERCEL_GIT_COMMIT_SHA", "abc-123/def456")
    assert index._vercel_commit() == "abc123d"
    monkeypatch.setenv("VERCEL_GIT_COMMIT_SHA", "   ")
    assert index._vercel_commit() == "unset"
    monkeypatch.delenv("VERCEL_GIT_COMMIT_SHA", raising=False)
    assert index._vercel_commit() == "unset"


def test_health_bad_url_reason_and_never_leaks_url(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bad_url = "http://example.supabase.co"
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv("SUPABASE_URL", bad_url)
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")
    monkeypatch.delenv("DEMO_MODE", raising=False)

    # bad_url means config is present but URL scheme is wrong; is_demo() is false
    # (url and key present, demo flag not set) so health will probe. We fake probes.
    fake, _ = make_fake_db(select=lambda table, params: [{"ok": 1}])
    monkeypatch.setattr(index, "SupabaseClient", fake)

    response = check(client.get("/api/health"), 200)
    body = response.json()
    assert body["mode"] == "live"
    assert body["reason"] == "bad_url"
    assert bad_url not in response.text
    assert "http://example.supabase.co" not in response.text


def test_health_safe_fields_are_present_in_production(
    client: TestClient,
    demo_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.delenv("VERCEL_GIT_COMMIT_SHA", raising=False)

    response = check(client.get("/api/health"), 200)
    body = response.json()
    assert body["ok"] is True
    assert body["mode"] == "demo"
    assert body["tables"] is None
    assert body["admin_ready"] is False
    assert body["vercel_env"] == "production"
    assert body["commit"] == "unset"
    assert body["reason"] == "missing_supabase_url"
    assert isinstance(body["env"], dict)


def test_health_never_leaks_secrets(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret_key = "super-secret-service-role-XYZ-987"
    secret_jwt = "jwt-signing-secret-ABC-123"
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", secret_key)
    monkeypatch.setenv("JWT_SECRET", secret_jwt)
    monkeypatch.delenv("DEMO_MODE", raising=False)

    fake, _ = make_fake_db(select=lambda table, params: [{"ok": 1}])
    monkeypatch.setattr(index, "SupabaseClient", fake)

    response = check(client.get("/api/health"), 200)
    text = response.text
    assert secret_key not in text
    assert secret_jwt not in text
    # also ensure no partials/prefixes
    assert "super-secret-service-role" not in text
    assert "jwt-signing-secret" not in text
    body = response.json()
    assert body["env"]["SUPABASE_SERVICE_ROLE_KEY"] is True
    assert body["env"]["JWT_SECRET"] is True


def test_health_integration_env_booleans_never_leak_values(
    client: TestClient,
    db_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sentinels = {
        "ANALYTICS_SALT": "sentinel-analytics-salt-111",
        "CRON_SECRET": "sentinel-cron-secret-222",
        "META_CAPI_TOKEN": "sentinel-meta-token-333",
        "GTM_API_SECRET": "sentinel-gtm-secret-444",
    }
    fake, _ = make_fake_db(select=lambda table, params: [{"ok": 1}])
    monkeypatch.setattr(index, "SupabaseClient", fake)

    for env_name in sentinels:
        monkeypatch.delenv(env_name, raising=False)
    unset = check(client.get("/api/health"), 200)
    unset_body = unset.json()
    for env_name in sentinels:
        assert unset_body["env"][env_name] is False
    # All seven probed tables appear as booleans in live mode.
    assert set(unset_body["tables"]) == {
        "bookings",
        "booking_events",
        "admins",
        "rate_limits",
        "analytics_events",
        "facebook_events",
        "settings",
    }
    assert all(unset_body["tables"].values())

    for env_name, sentinel in sentinels.items():
        monkeypatch.setenv(env_name, sentinel)
    response = check(client.get("/api/health"), 200)
    body = response.json()
    for env_name, sentinel in sentinels.items():
        assert body["env"][env_name] is True
        assert sentinel not in response.text
        assert sentinel[:-4] not in response.text  # no prefix leaks either


def test_health_demo_mode_flag_reason_and_state(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

    response = check(client.get("/api/health"), 200)
    body = response.json()
    assert body["mode"] == "demo"
    assert body["reason"] == "demo_mode_flag"
    assert body["env"]["DEMO_MODE"] == "true"
    assert body["env"]["SUPABASE_URL"] is True
    assert body["env"]["SUPABASE_SERVICE_ROLE_KEY"] is True
    assert body["admin_ready"] is False


def test_health_missing_key_reason(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    monkeypatch.delenv("DEMO_MODE", raising=False)

    response = check(client.get("/api/health"), 200)
    body = response.json()
    assert body["mode"] == "demo"
    assert body["reason"] == "missing_supabase_key"
    assert body["env"]["SUPABASE_URL"] is True
    assert body["env"]["SUPABASE_SERVICE_ROLE_KEY"] is False


# ---------------------------------------------------------------------------
# 10. DEMO_MODE overrides configured Supabase settings
# ---------------------------------------------------------------------------


def test_demo_mode_flag_overrides_supabase_settings(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")
    monkeypatch.setenv("VERCEL_ENV", "production")

    def explode(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("DEMO_MODE=true must not touch the database")

    fake, calls = make_fake_db(
        select=explode, insert=explode, update=explode, delete=explode
    )
    monkeypatch.setattr(index, "SupabaseClient", fake)

    assert index.is_demo() is True

    booking = check(client.post("/api/bookings", json=booking_body()), 200).json()
    assert booking == {
        "ok": True,
        "tracking_code": "GS-DEMO-0001",
        "demo": True,
    }

    config = check(client.get("/api/config"), 200).json()
    assert config["demo"] is True
    assert config["sample_codes"] == DEMO_CODES

    health = check(client.get("/api/health"), 200).json()
    assert health["ok"] is True
    assert health["mode"] == "demo"
    assert health["tables"] is None
    assert health["admin_ready"] is False
    assert health["env"]["DEMO_MODE"] == "true"

    assert calls == []


# ---------------------------------------------------------------------------
# 11. 404 handling: API paths stay JSON; other paths get friendly HTML
# ---------------------------------------------------------------------------


def test_unknown_page_returns_friendly_html_404(client: TestClient) -> None:
    response = check(client.get("/definitely-not-a-page"), 404)
    content_type = response.headers.get("content-type", "")
    assert "text/html" in content_type
    assert "application/json" not in content_type
    body = response.text
    assert "Page not found" in body
    assert 'href="/"' in body
    # Must not be the API JSON error shape.
    assert '"ok"' not in body
    assert '"error"' not in body


def test_unknown_api_route_returns_json_404(client: TestClient) -> None:
    response = check(client.get("/api/definitely-not-a-route"), 404)
    assert response.json() == {"ok": False, "error": "not_found"}
