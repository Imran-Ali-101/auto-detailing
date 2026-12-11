"""Facebook/Meta Conversions API tests (api/index.py).

Offline only: Supabase is replaced with a small stateful fake (same pattern
as test_analytics.py) and Meta is replaced by capturing the send helper or a
fake httpx client. No real Meta or Supabase calls are made.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import httpx
import pytest
from fastapi.testclient import TestClient

import index

TOKEN = "meta-secret-token-XYZ-987"
PIXEL = "1234567890123456"
VISITOR_ID = "33333333-3333-4333-8333-333333333333"
FB_EVENT_ID = "22222222-2222-4222-8222-222222222222"
FULL_IP = "203.0.113.42"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0"
ADMIN_ROW = {
    "id": "admin-1",
    "email": "owner@example.com",
    "password_hash": "unused",
    "token_version": 0,
    "must_change_password": False,
}


def days_ago(days: int) -> str:
    return index._iso_timestamp(datetime.now(timezone.utc) - timedelta(days=days))


def make_store() -> dict[str, Any]:
    return {
        "bookings": [],
        "settings": [],
        "facebook_events": [],
        "admins": [dict(ADMIN_ROW)],
        "next_fb_id": 1,
    }


def seed_settings(store: dict[str, Any], *, pixel: str = PIXEL, mode: str = "auto", test_code: str = "") -> None:
    store["settings"] = [
        {"key": "fb_pixel_id", "value": pixel, "updated_at": days_ago(1)},
        {"key": "fb_mode", "value": mode, "updated_at": days_ago(1)},
        {"key": "fb_test_event_code", "value": test_code, "updated_at": days_ago(1)},
    ]


def booking_row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": "11111111-1111-4111-8111-111111111111",
        "tracking_code": "GS-ABCD-EFGH",
        "name": "Ana Maria Lopez",
        "phone": "+1 (813) 555-0147",
        "email": "Ana@Example.com",
        "vehicle": "suv",
        "service": "wash",
        "status": "new",
        "created_at": days_ago(0),
        "visitor_id": VISITOR_ID,
        "city": "St. Petersburg",
        "state": "FL",
        "zip": "33601-1234",
        "country": "US",
        "marketing_consent": True,
        "consent_at": days_ago(0),
        "fb_event_id": FB_EVENT_ID,
        "fbp": "fb.1.1700000000.123456789",
        "fbc": "fb.1.1700000000.AbCdEf",
        "client_ip": FULL_IP,
        "client_user_agent": UA,
        "fb_status": "not_sent",
        "fb_sent_at": None,
        "fb_last_error": None,
    }
    row.update(overrides)
    return row


def make_fake_db(store: dict[str, Any]):
    calls: list[tuple[str, str, Any]] = []

    def apply_limit_offset(rows: list[dict[str, Any]], params: dict[str, Any]) -> list[dict[str, Any]]:
        offset = int(params.get("offset") or 0)
        if offset:
            rows = rows[offset:]
        if params.get("limit"):
            rows = rows[: int(params["limit"])]
        return rows

    def select(table: str, params: Any) -> list[dict[str, Any]]:
        params = params or {}
        if table == "admins":
            return copy.deepcopy(store["admins"])
        if table == "settings":
            rows = copy.deepcopy(store["settings"])
            key = safe_key(params.get("key", ""))
            if key.startswith("in.("):
                wanted = key[4:-1].split(",")
                return [row for row in rows if row.get("key") in wanted]
            if key.startswith("eq."):
                return [row for row in rows if row.get("key") == key[3:]][:1]
            return rows
        if table == "rate_limits":
            return []
        if table == "bookings":
            rows = copy.deepcopy(store["bookings"])
            if "idempotency_key" in params:
                wanted = str(params["idempotency_key"]).removeprefix("eq.")
                return [
                    {"tracking_code": row.get("tracking_code")}
                    for row in rows
                    if row.get("idempotency_key") == wanted
                ]
            if "id" in params:
                wanted = str(params["id"]).removeprefix("eq.")
                rows = [row for row in rows if str(row.get("id")) == wanted]
            if params.get("order", "").startswith("created_at"):
                rows.sort(key=lambda row: row.get("created_at") or "", reverse=True)
            rows = apply_limit_offset(rows, params)
            if params.get("select") == "fb_status":
                return [{"fb_status": row.get("fb_status")} for row in rows]
            if params.get("select") == "id":
                return [{"id": row.get("id")} for row in rows]
            return rows
        if table == "facebook_events":
            rows = copy.deepcopy(store["facebook_events"])
            if "event_name" in params:
                pattern = str(params["event_name"])
                prefix = pattern.removeprefix("like.").rstrip("*")
                rows = [row for row in rows if str(row.get("event_name", "")).startswith(prefix)]
            if "status" in params:
                wanted = str(params["status"]).removeprefix("eq.")
                rows = [row for row in rows if row.get("status") == wanted]
            if params.get("order") == "ts.desc":
                rows.sort(key=lambda row: row.get("ts") or "", reverse=True)
            return apply_limit_offset(rows, params)
        return []

    def safe_key(value: Any) -> str:
        return value if isinstance(value, str) else ""

    def insert(table: str, row: dict[str, Any]) -> list[dict[str, Any]]:
        stored = copy.deepcopy(row)
        if table == "bookings":
            stored.setdefault("id", str(uuid.uuid4()))
            stored.setdefault("created_at", index._iso_timestamp(datetime.now(timezone.utc)))
            store["bookings"].append(stored)
            return [copy.deepcopy(stored)]
        if table == "settings":
            existing = [r for r in store["settings"] if r.get("key") == stored.get("key")]
            if existing:
                existing[0].update(stored)
            else:
                store["settings"].append(stored)
            return [copy.deepcopy(stored)]
        if table == "facebook_events":
            stored.setdefault("id", store["next_fb_id"])
            store["next_fb_id"] += 1
            stored.setdefault("ts", index._iso_timestamp(datetime.now(timezone.utc)))
            store["facebook_events"].append(stored)
            return [copy.deepcopy(stored)]
        return []

    def update(table: str, payload: dict[str, Any]) -> None:
        params = payload.get("params") or {}
        changes = payload.get("row") or {}
        if table == "bookings":
            if "or" in params:
                for row in store["bookings"]:
                    row.update(copy.deepcopy(changes))
                return None
            wanted = str(params.get("id", "")).removeprefix("eq.")
            for row in store["bookings"]:
                if str(row.get("id")) == wanted:
                    row.update(copy.deepcopy(changes))
            return None
        if table == "settings":
            wanted = str(params.get("key", "")).removeprefix("eq.")
            for row in store["settings"]:
                if row.get("key") == wanted:
                    row.update(copy.deepcopy(changes))
            return None
        return None

    async def dispatch(method: str, table: str, payload: Any) -> Any:
        calls.append((method, table, payload))
        handler = {"select": select, "insert": insert, "update": update, "delete": lambda t, p: None}[method]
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


def calls_of(calls: list, method: str, table: str | None = None) -> list:
    return [c for c in calls if c[0] == method and (table is None or c[1] == table)]


@pytest.fixture()
def client() -> TestClient:
    return TestClient(index.app)


@pytest.fixture(autouse=True)
def _no_housekeeping(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(index.random, "random", lambda: 1.0)


@pytest.fixture()
def db_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")
    monkeypatch.setenv("JWT_SECRET", "test-jwt-secret-for-facebook")
    monkeypatch.setenv("META_CAPI_TOKEN", TOKEN)
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.delenv("SITE_ORIGIN", raising=False)
    monkeypatch.delenv("CRON_SECRET", raising=False)


@pytest.fixture()
def store() -> dict[str, Any]:
    return make_store()


def use_store(monkeypatch: pytest.MonkeyPatch, store: dict[str, Any]):
    fake, calls = make_fake_db(store)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    return calls


@pytest.fixture()
def admin_headers(db_env: None) -> dict[str, str]:
    token = index._issue_admin_token({"id": "admin-1", "token_version": 0})
    assert token
    return {"Cookie": f"{index.ADMIN_COOKIE}={token}"}


def csrf_headers() -> dict[str, str]:
    return {"Origin": "http://testserver", "X-Admin-Action": "1", "Content-Type": "application/json"}


def auth_csrf_headers(admin_headers: dict[str, str]) -> dict[str, str]:
    return {**csrf_headers(), **admin_headers}


def check_json(response: Any, status: int) -> Any:
    assert response.status_code == status, response.text
    assert response.headers.get("cache-control") == "no-store"
    return response


def check_admin(response: Any, status: int) -> Any:
    check_json(response, status)
    assert response.headers.get("x-robots-tag") == "noindex"
    assert response.headers.get("x-frame-options") == "DENY"
    return response


def install_send(monkeypatch: pytest.MonkeyPatch, result=("sent", {"events_received": 1, "fbtrace_id": "trace-1"}, "")):
    sent: list[dict[str, Any]] = []

    async def fake_send(event, pixel_id, token, test_event_code=None):
        sent.append(
            {
                "event": copy.deepcopy(event),
                "pixel_id": pixel_id,
                "token": token,
                "test_event_code": test_event_code,
            }
        )
        return result

    monkeypatch.setattr(index, "_fb_send_event", fake_send)
    return sent


def booking_body(**overrides: Any) -> dict[str, Any]:
    day = index.shop_today()
    for _ in range(14):
        if day.isoweekday() % 7 in index.OPEN_WEEKDAYS:
            break
        day += timedelta(days=1)
    body: dict[str, Any] = {
        "name": "Ana Maria Lopez",
        "phone": "+1 (813) 555-0147",
        "email": "Ana@Example.com",
        "vehicle": "suv",
        "service": "wash",
        "package": "signature",
        "coating": False,
        "locationType": "mobile",
        "preferredDate": day.isoformat(),
        "timeWindow": "morning",
        "notes": "Please call at the gate",
    }
    body.update(overrides)
    return body


def post_booking(client: TestClient, body: dict[str, Any]) -> Any:
    return client.post(
        "/api/bookings",
        json=body,
        headers={
            "Content-Type": "application/json",
            "X-Forwarded-For": FULL_IP,
            "User-Agent": UA,
        },
    )


def sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Normalization + hashing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("  Ana@Example.COM ", "ana@example.com"),
        ("test@example.com", "test@example.com"),
        ("", ""),
    ],
)
def test_fb_norm_email(raw: str, expected: str) -> None:
    assert index._fb_norm_email(raw) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("813-555-0147", "18135550147"),
        ("+1 (813) 555-0147", "18135550147"),
        ("18135550147", "18135550147"),
        ("5550147", "5550147"),
        ("", ""),
        ("no digits here", ""),
    ],
)
def test_fb_norm_phone(raw: str, expected: str) -> None:
    assert index._fb_norm_phone(raw) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Ana Maria Lopez", ("ana", "lopez")),
        ("Jose", ("jose", "")),
        ("  JOSE   MARIA  ", ("jose", "maria")),
        ("Mary Jane Watson Smith", ("mary", "smith")),
        ("", ("", "")),
        ("   ", ("", "")),
    ],
)
def test_fb_split_name(raw: str, expected: tuple[str, str]) -> None:
    assert index._fb_split_name(raw) == expected


def test_fb_norm_geo_and_zip() -> None:
    assert index._fb_norm_city("St. Petersburg") == "stpetersburg"
    assert index._fb_norm_city(" New York ") == "newyork"
    assert index._fb_norm_state("FL") == "fl"
    assert index._fb_norm_state("Florida") == "fl"
    assert index._fb_norm_state("") == ""
    assert index._fb_norm_zip("33601-1234") == "33601"
    assert index._fb_norm_zip("33601") == "33601"
    assert index._fb_norm_country("US") == "us"
    assert index._fb_norm_country("USA") == "us"
    assert index._fb_norm_country("") == "us"
    assert index._fb_norm_country(None) == "us"


def test_fb_sha256_known_vector_and_empty() -> None:
    assert index._fb_sha256("") == ""
    assert index._fb_sha256("test@example.com") == sha("test@example.com")
    assert index._fb_sha256("test@example.com") == hashlib.sha256(b"test@example.com").hexdigest()


def test_fb_build_user_data_hashes_and_raw_fields() -> None:
    booking = booking_row()
    data = index._fb_build_user_data(
        booking,
        client_ip_address=FULL_IP,
        client_user_agent=UA,
        fbp="fb.1.1700000000.123456789",
        fbc="fb.1.1700000000.AbCdEf",
    )
    assert data["em"] == sha("ana@example.com")
    assert data["ph"] == sha("18135550147")
    assert data["fn"] == sha("ana")
    assert data["ln"] == sha("lopez")
    assert data["ct"] == sha("stpetersburg")
    assert data["st"] == sha("fl")
    assert data["zp"] == sha("33601")
    assert data["country"] == sha("us")
    assert data["external_id"] == sha(VISITOR_ID)
    assert data["client_ip_address"] == FULL_IP
    assert data["client_user_agent"] == UA
    assert data["fbp"] == "fb.1.1700000000.123456789"
    assert data["fbc"] == "fb.1.1700000000.AbCdEf"
    serialized = json.dumps(data)
    assert "Ana@Example.com" not in serialized
    assert "813" not in serialized.replace("18135550147", "")


def test_fb_build_user_data_external_fallback_and_omissions() -> None:
    booking = {"name": "Jose", "email": "", "phone": "", "tracking_code": "GS-ABCD-EFGH"}
    data = index._fb_build_user_data(booking)
    assert set(data) == {"fn", "country", "external_id"}
    assert data["fn"] == sha("jose")
    assert data["country"] == sha("us")
    assert data["external_id"] == sha("gs-abcd-efgh")


def test_fb_build_lead_event_and_log_payload() -> None:
    event = index._fb_build_lead_event(
        booking_row(),
        event_time=1700000000,
        event_id=FB_EVENT_ID,
        event_source_url="https://shop.example.com/booking.html",
        client_ip_address=FULL_IP,
        client_user_agent=UA,
    )
    assert event["event_name"] == "Lead"
    assert event["event_time"] == 1700000000
    assert event["event_id"] == FB_EVENT_ID
    assert event["action_source"] == "website"
    assert event["event_source_url"] == "https://shop.example.com/booking.html"
    assert event["custom_data"] == {"content_name": "booking", "currency": "usd"}

    payload = index._fb_log_payload(event)
    assert payload["user_data"]["em"] == sha("ana@example.com")
    assert "client_ip_address" not in payload["user_data"]
    assert "client_user_agent" not in payload["user_data"]
    assert "fbp" not in payload["user_data"]
    serialized = json.dumps(payload)
    assert "Ana@Example.com" not in serialized
    assert FULL_IP not in serialized
    assert UA not in serialized


def test_validate_booking_marketing_fields() -> None:
    values, errors = index.validate_booking(
        booking_body(
            marketing_consent=True,
            fb_event_id=FB_EVENT_ID.upper(),
            fbp="fb.1.1700000000.123",
            fbc="fb.1.1700000000.AbC",
        )
    )
    assert errors == {}
    assert values["marketing_consent"] is True
    assert values["fb_event_id"] == FB_EVENT_ID
    assert values["fbp"] == "fb.1.1700000000.123"

    values, errors = index.validate_booking(
        booking_body(marketing_consent="yes", fb_event_id="nope", fbp="bad value!", fbc=123)
    )
    assert errors == {}
    assert values["marketing_consent"] is False
    assert values["fb_event_id"] is None
    assert values["fbp"] is None
    assert values["fbc"] is None


# ---------------------------------------------------------------------------
# _fb_send_event with a fake httpx client
# ---------------------------------------------------------------------------


class _FakeResponse:
    def __init__(self, status_code: int, payload: Any) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> Any:
        return self._payload


def _install_fake_httpx(monkeypatch: pytest.MonkeyPatch, outcome: Any):
    captured: dict[str, Any] = {}

    class FakeClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            captured["timeout"] = kwargs.get("timeout")

        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *args: Any) -> bool:
            return False

        async def post(self, url: str, json: Any = None) -> Any:
            captured["url"] = url
            captured["json"] = json
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

    monkeypatch.setattr(index.httpx, "AsyncClient", FakeClient)
    return captured


def test_fb_send_event_success(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    captured = _install_fake_httpx(
        monkeypatch,
        _FakeResponse(200, {"events_received": 1, "fbtrace_id": "trace-9"}),
    )
    event = {"event_name": "Lead", "event_id": "eid-1"}
    status, response, error = asyncio.run(
        index._fb_send_event(event, PIXEL, TOKEN, test_event_code="TEST-1234")
    )
    assert status == "sent"
    assert response == {"events_received": 1, "fbtrace_id": "trace-9"}
    assert error == ""
    assert captured["timeout"] == 3.0
    assert captured["url"] == f"https://graph.facebook.com/v27.0/{PIXEL}/events"
    assert captured["json"] == {
        "data": [event],
        "access_token": TOKEN,
        "test_event_code": "TEST-1234",
    }


def test_fb_send_event_http_error_scrubs_token(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    _install_fake_httpx(
        monkeypatch,
        _FakeResponse(400, {"error": {"message": f"bad token {TOKEN} here"}, "fbtrace_id": "t-2"}),
    )
    status, response, error = asyncio.run(index._fb_send_event({"event_name": "Lead"}, PIXEL, TOKEN))
    assert status == "failed"
    assert response == {"fbtrace_id": "t-2"}
    assert TOKEN not in error
    assert "[redacted]" in error
    assert error.startswith("http_400")


def test_fb_send_event_network_error(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    _install_fake_httpx(monkeypatch, RuntimeError("boom"))
    status, response, error = asyncio.run(index._fb_send_event({"event_name": "Lead"}, PIXEL, TOKEN))
    assert status == "failed"
    assert response == {}
    assert error == "network:RuntimeError"
    assert TOKEN not in error


def test_fb_send_event_missing_config(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    status, response, error = asyncio.run(index._fb_send_event({}, "", ""))
    assert (status, response, error) == ("failed", {}, "not_configured")


# ---------------------------------------------------------------------------
# Booking flow: consent gating, event_id propagation, auto mode
# ---------------------------------------------------------------------------


def test_booking_without_marketing_consent_stores_no_match_data_and_sends_nothing(
    client: TestClient, db_env: None, store: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_settings(store, mode="auto")
    use_store(monkeypatch, store)
    sent = install_send(monkeypatch)

    response = check_json(
        post_booking(
            client,
            booking_body(
                marketing_consent=False,
                fb_event_id=FB_EVENT_ID,
                fbp="fb.1.1700000000.123",
                fbc="fb.1.1700000000.AbC",
            ),
        ),
        200,
    )
    assert response.json()["ok"] is True
    assert sent == []
    assert store["facebook_events"] == []
    row = store["bookings"][0]
    assert row["marketing_consent"] is False
    assert row["consent_at"] is None
    assert row["client_ip"] is None
    assert row["client_user_agent"] is None
    assert row["fbp"] is None
    assert row["fbc"] is None
    assert row["fb_status"] == "not_sent"


def test_booking_with_consent_auto_sends_with_posted_event_id(
    client: TestClient, db_env: None, store: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_settings(store, mode="auto", test_code="TEST-1234")
    use_store(monkeypatch, store)
    sent = install_send(monkeypatch)

    response = check_json(
        post_booking(
            client,
            booking_body(
                marketing_consent=True,
                fb_event_id=FB_EVENT_ID,
                fbp="fb.1.1700000000.123",
                fbc="fb.1.1700000000.AbC",
                visitor_id=VISITOR_ID,
            ),
        ),
        200,
    )
    assert response.json()["ok"] is True
    assert len(sent) == 1
    call = sent[0]
    assert call["pixel_id"] == PIXEL
    assert call["token"] == TOKEN
    assert call["test_event_code"] == "TEST-1234"
    event = call["event"]
    assert event["event_name"] == "Lead"
    assert event["event_id"] == FB_EVENT_ID
    assert event["event_source_url"].endswith("/booking.html")
    assert event["user_data"]["em"] == sha("ana@example.com")
    assert event["user_data"]["external_id"] == sha(VISITOR_ID)
    assert event["user_data"]["client_ip_address"] == FULL_IP
    assert event["user_data"]["client_user_agent"] == UA
    assert event["user_data"]["fbp"] == "fb.1.1700000000.123"

    row = store["bookings"][0]
    assert row["marketing_consent"] is True
    assert row["consent_at"] is not None
    assert row["client_ip"] == FULL_IP
    assert row["client_user_agent"] == UA
    assert row["fbp"] == "fb.1.1700000000.123"
    assert row["fbc"] == "fb.1.1700000000.AbC"
    assert row["fb_status"] == "sent"
    assert row["fb_sent_at"] is not None
    assert row["fb_last_error"] is None

    assert len(store["facebook_events"]) == 1
    log = store["facebook_events"][0]
    assert log["status"] == "sent"
    assert log["source"] == "server"
    assert log["event_id"] == FB_EVENT_ID
    assert log["response"] == {"events_received": 1, "fbtrace_id": "trace-1"}
    assert log["payload"]["user_data"]["em"] == sha("ana@example.com")
    assert "client_ip_address" not in log["payload"]["user_data"]
    assert FULL_IP not in json.dumps(log["payload"])


def test_booking_auto_failure_never_fails_booking(
    client: TestClient, db_env: None, store: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_settings(store, mode="auto")
    use_store(monkeypatch, store)
    install_send(monkeypatch, result=("failed", {}, "http_500: meta said no"))

    response = check_json(
        post_booking(client, booking_body(marketing_consent=True, fb_event_id=FB_EVENT_ID)),
        200,
    )
    assert response.json()["ok"] is True
    assert response.json()["tracking_code"]
    row = store["bookings"][0]
    assert row["fb_status"] == "failed"
    assert row["fb_last_error"] == "http_500: meta said no"
    assert row["fb_sent_at"] is None
    assert store["facebook_events"][0]["status"] == "failed"


def test_booking_manual_mode_does_not_auto_send(
    client: TestClient, db_env: None, store: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_settings(store, mode="manual")
    use_store(monkeypatch, store)
    sent = install_send(monkeypatch)

    response = check_json(post_booking(client, booking_body(marketing_consent=True)), 200)
    assert response.json()["ok"] is True
    assert sent == []
    row = store["bookings"][0]
    assert row["fb_status"] == "not_sent"
    assert row["client_ip"] == FULL_IP  # consent given, identifiers kept for manual send


def test_booking_invalid_marketing_metadata_is_ignored(
    client: TestClient, db_env: None, store: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_settings(store, mode="auto")
    use_store(monkeypatch, store)
    sent = install_send(monkeypatch)

    response = check_json(
        post_booking(
            client,
            booking_body(marketing_consent="yes", fb_event_id="nope", fbp="bad value!", fbc=123),
        ),
        200,
    )
    assert response.json()["ok"] is True
    assert sent == []
    row = store["bookings"][0]
    assert row["marketing_consent"] is False
    assert row["fb_event_id"] is None
    assert row["fbp"] is None
    assert row["fbc"] is None


# ---------------------------------------------------------------------------
# Admin endpoints: auth + CSRF
# ---------------------------------------------------------------------------

ADMIN_FB_GET_URLS = [
    "/api/admin/facebook/overview",
    "/api/admin/facebook/customers?page=1&perPage=20",
    "/api/admin/facebook/events?page=1&perPage=20",
    "/api/admin/facebook/settings",
    "/api/admin/facebook/checklist",
]


@pytest.mark.parametrize("url", ADMIN_FB_GET_URLS)
def test_facebook_gets_without_cookie_are_401(
    client: TestClient, db_env: None, store: dict[str, Any], monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    calls = use_store(monkeypatch, store)
    response = check_admin(client.get(url), 401)
    assert response.json() == {"ok": False, "error": "unauthorized"}
    assert calls == []


@pytest.mark.parametrize(
    "method,url",
    [
        ("POST", "/api/admin/facebook/send"),
        ("POST", "/api/admin/facebook/test"),
        ("PUT", "/api/admin/facebook/settings"),
        ("DELETE", f"/api/admin/facebook/booking/{FB_EVENT_ID}/match-data"),
    ],
)
def test_facebook_mutations_without_cookie_are_401_with_csrf(
    client: TestClient,
    db_env: None,
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    url: str,
) -> None:
    calls = use_store(monkeypatch, store)
    response = check_admin(
        client.request(method, url, json={}, headers=csrf_headers()), 401
    )
    assert response.json() == {"ok": False, "error": "unauthorized"}
    assert calls == []


@pytest.mark.parametrize(
    "method,url,body",
    [
        ("POST", "/api/admin/facebook/send", {"booking_ids": [FB_EVENT_ID]}),
        ("POST", "/api/admin/facebook/test", {}),
        ("PUT", "/api/admin/facebook/settings", {"pixel_id": PIXEL, "mode": "auto", "test_event_code": ""}),
        ("DELETE", f"/api/admin/facebook/booking/{FB_EVENT_ID}/match-data", None),
    ],
)
def test_facebook_mutations_without_csrf_are_403(
    client: TestClient,
    db_env: None,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    url: str,
    body: Any,
) -> None:
    seed_settings(store, mode="auto")
    store["bookings"].append(booking_row())
    use_store(monkeypatch, store)
    sent = install_send(monkeypatch)

    response = check_admin(
        client.request(method, url, json=body, headers=admin_headers), 403
    )
    assert response.json() == {"ok": False, "error": "forbidden"}
    assert sent == []
    assert store["facebook_events"] == []


# ---------------------------------------------------------------------------
# Admin endpoints: overview / customers / events / checklist
# ---------------------------------------------------------------------------


def test_facebook_overview(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, mode="manual")
    store["bookings"] = [
        booking_row(id="00000000-0000-4000-8000-000000000001", fb_status="sent"),
        booking_row(id="00000000-0000-4000-8000-000000000002", fb_status="failed"),
        booking_row(id="00000000-0000-4000-8000-000000000003", fb_status="skipped"),
        booking_row(id="00000000-0000-4000-8000-000000000004", fb_status=None),
    ]
    store["facebook_events"] = [
        {
            "id": 1,
            "ts": days_ago(2),
            "booking_id": store["bookings"][0]["id"],
            "event_name": "Lead",
            "event_id": "evt-old",
            "source": "server",
            "status": "sent",
            "payload": {},
            "response": {},
            "error": None,
        },
        {
            "id": 2,
            "ts": days_ago(0),
            "booking_id": None,
            "event_name": "Lead",
            "event_id": "evt-new",
            "source": "server",
            "status": "sent",
            "payload": {},
            "response": {"events_received": 1},
            "error": None,
        },
    ]
    use_store(monkeypatch, store)

    response = check_admin(
        client.get("/api/admin/facebook/overview", headers=admin_headers), 200
    )
    assert TOKEN not in response.text
    body = response.json()
    assert body["ok"] is True
    assert body["pixel_id"] == PIXEL
    assert body["token_set"] is True
    assert body["mode"] == "manual"
    assert body["counts"] == {"sent": 1, "failed": 1, "skipped": 1, "not_sent": 1}
    assert body["last_event"]["event_id"] == "evt-new"
    assert body["last_event"]["status"] == "sent"


def test_facebook_customers_pagination_and_quality(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    full = booking_row(created_at=days_ago(0))
    middle = booking_row(id="00000000-0000-4000-8000-000000000002", created_at=days_ago(1))
    minimal = booking_row(
        id="00000000-0000-4000-8000-000000000003",
        created_at=days_ago(8),
        name="Jose",
        email="",
        phone="8135550147",
        city=None,
        state=None,
        zip=None,
        country=None,
        visitor_id=None,
        tracking_code="GS-WXYZ-9999",
        fb_event_id=None,
        fbp=None,
        fbc=None,
        client_ip=None,
        client_user_agent=None,
        fb_status="failed",
        fb_last_error="http_500: no",
    )
    store["bookings"] = [minimal, full, middle]
    use_store(monkeypatch, store)

    page1 = check_admin(
        client.get("/api/admin/facebook/customers?page=1&perPage=2", headers=admin_headers), 200
    )
    assert FULL_IP not in page1.text
    assert "ip_hash" not in page1.text
    assert "ua_hash" not in page1.text
    body = page1.json()
    assert body["page"] == 1 and body["perPage"] == 2 and body["hasMore"] is True
    assert [item["booking_id"] for item in body["items"]] == [full["id"], middle["id"]]
    first = body["items"][0]
    assert set(first) == {
        "booking_id", "tracking_code", "name", "email", "phone", "city", "state", "zip",
        "country", "created_at", "marketing_consent", "consent_at", "fb_status",
        "fb_sent_at", "fb_last_error", "data_quality", "has_event_id", "too_old",
    }
    assert first["data_quality"] == 100
    assert first["has_event_id"] is True
    assert first["too_old"] is False
    assert first["client_ip"] if "client_ip" in first else True
    assert "client_ip" not in first

    page2 = check_admin(
        client.get("/api/admin/facebook/customers?page=2&perPage=2", headers=admin_headers), 200
    )
    body2 = page2.json()
    assert body2["hasMore"] is False
    assert len(body2["items"]) == 1
    last = body2["items"][0]
    assert last["too_old"] is True
    assert last["has_event_id"] is False
    # present: ph, fn, country (default us), external_id (tracking) = 4/13
    assert last["data_quality"] == 31


def test_facebook_events_never_returns_payload(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store["facebook_events"] = [
        {
            "id": 1,
            "ts": days_ago(1),
            "booking_id": FB_EVENT_ID,
            "event_name": "Lead",
            "event_id": "evt-1",
            "source": "server",
            "status": "sent",
            "payload": {"user_data": {"em": "secret-hash-value"}},
            "response": {"events_received": 1, "fbtrace_id": "trace-a"},
            "error": None,
        },
        {
            "id": 2,
            "ts": days_ago(0),
            "booking_id": None,
            "event_name": "Lead",
            "event_id": "evt-2",
            "source": "server",
            "status": "failed",
            "payload": {"raw": "secret-hash-value"},
            "response": {},
            "error": "http_500: no",
        },
    ]
    use_store(monkeypatch, store)

    page1 = check_admin(
        client.get("/api/admin/facebook/events?page=1&perPage=1", headers=admin_headers), 200
    )
    assert "secret-hash-value" not in page1.text
    assert "payload" not in page1.json()["items"][0]
    body = page1.json()
    assert body["hasMore"] is True
    assert body["items"][0]["event_id"] == "evt-2"
    assert body["items"][0]["error"] == "http_500: no"

    page2 = check_admin(
        client.get("/api/admin/facebook/events?page=2&perPage=1", headers=admin_headers), 200
    )
    assert page2.json()["items"][0]["response"] == {"events_received": 1, "fbtrace_id": "trace-a"}
    assert page2.json()["hasMore"] is False


def test_facebook_checklist(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, mode="manual", test_code="TEST-1234")
    store["facebook_events"].append(
        {
            "id": 1,
            "ts": days_ago(0),
            "booking_id": None,
            "event_name": "Lead",
            "event_id": "evt-1",
            "source": "server",
            "status": "sent",
            "payload": {},
            "response": {},
            "error": None,
        }
    )
    use_store(monkeypatch, store)

    body = check_admin(
        client.get("/api/admin/facebook/checklist", headers=admin_headers), 200
    ).json()
    steps = {step["id"]: step for step in body["steps"]}
    assert [step["id"] for step in body["steps"]] == [
        "pixel_created",
        "pixel_id_copied",
        "token_added",
        "test_code",
        "test_event_sent",
        "domain_verified",
        "consent_banner_live",
    ]
    assert steps["pixel_created"]["done"] is True
    assert steps["pixel_id_copied"]["done"] is True
    assert steps["token_added"]["done"] is True
    assert steps["test_code"]["done"] is True
    assert steps["test_event_sent"]["done"] is True
    assert steps["domain_verified"]["done"] is False
    assert "vercel.app" in steps["domain_verified"]["note"]
    assert steps["consent_banner_live"]["done"] is False

    monkeypatch.setenv("SITE_ORIGIN", "https://shop.example.com")
    body2 = check_admin(
        client.get("/api/admin/facebook/checklist", headers=admin_headers), 200
    ).json()
    steps2 = {step["id"]: step for step in body2["steps"]}
    assert steps2["consent_banner_live"]["done"] is True


# ---------------------------------------------------------------------------
# Admin endpoints: settings GET/PUT
# ---------------------------------------------------------------------------


def test_facebook_settings_get_and_put(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, pixel="9999999999", mode="off", test_code="")
    use_store(monkeypatch, store)

    got = check_admin(
        client.get("/api/admin/facebook/settings", headers=admin_headers), 200
    )
    assert TOKEN not in got.text
    assert got.json() == {
        "ok": True,
        "pixel_id": "9999999999",
        "mode": "off",
        "test_event_code": "",
        "token_set": True,
    }

    put = check_admin(
        client.put(
            "/api/admin/facebook/settings",
            json={"pixel_id": PIXEL, "mode": "manual", "test_event_code": "TEST-1234"},
            headers=auth_csrf_headers(admin_headers),
        ),
        200,
    )
    assert put.json() == {
        "ok": True,
        "pixel_id": PIXEL,
        "mode": "manual",
        "test_event_code": "TEST-1234",
        "token_set": True,
    }
    stored = {row["key"]: row["value"] for row in store["settings"]}
    assert stored == {
        "fb_pixel_id": PIXEL,
        "fb_mode": "manual",
        "fb_test_event_code": "TEST-1234",
    }

    # Insert path: clear the table, then save again.
    store["settings"] = []
    put2 = check_admin(
        client.put(
            "/api/admin/facebook/settings",
            json={"pixel_id": PIXEL, "mode": "auto", "test_event_code": ""},
            headers=auth_csrf_headers(admin_headers),
        ),
        200,
    )
    assert put2.json()["mode"] == "auto"
    assert {row["key"] for row in store["settings"]} == set(index.FB_SETTINGS_KEYS)


@pytest.mark.parametrize(
    "field,value",
    [
        ("pixel_id", "abc123"),
        ("pixel_id", "123"),
        ("pixel_id", "123456789012345678901"),
        ("mode", "sometimes"),
        ("mode", ""),
        ("test_event_code", "ab"),
        ("test_event_code", "bad code!"),
    ],
)
def test_facebook_settings_put_validation(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    field: str,
    value: str,
) -> None:
    seed_settings(store, mode="off")
    before = copy.deepcopy(store["settings"])
    use_store(monkeypatch, store)
    body_payload = {"pixel_id": PIXEL, "mode": "auto", "test_event_code": "TEST-1234"}
    body_payload[field] = value

    response = check_admin(
        client.put(
            "/api/admin/facebook/settings",
            json=body_payload,
            headers=auth_csrf_headers(admin_headers),
        ),
        400,
    )
    assert response.json()["error"] == "validation"
    assert response.json()["fields"][field] == "invalid"
    assert store["settings"] == before


# ---------------------------------------------------------------------------
# Admin endpoints: manual send
# ---------------------------------------------------------------------------


def test_facebook_manual_send_guards_and_retry(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, mode="manual")
    no_consent = booking_row(
        id="00000000-0000-4000-8000-000000000001", marketing_consent=False, fb_event_id=None
    )
    already_sent = booking_row(
        id="00000000-0000-4000-8000-000000000002", fb_status="sent", fb_sent_at=days_ago(0)
    )
    failed_once = booking_row(
        id="00000000-0000-4000-8000-000000000003",
        fb_status="failed",
        fb_event_id="44444444-4444-4444-8444-444444444444",
    )
    fresh = booking_row(
        id="00000000-0000-4000-8000-000000000004", fb_status="not_sent", fb_event_id=None
    )
    store["bookings"] = [no_consent, already_sent, failed_once, fresh]
    use_store(monkeypatch, store)
    sent = install_send(monkeypatch)
    missing_id = "00000000-0000-4000-8000-000000000099"

    response = check_admin(
        client.post(
            "/api/admin/facebook/send",
            json={
                "booking_ids": [
                    no_consent["id"],
                    already_sent["id"],
                    missing_id,
                    failed_once["id"],
                    fresh["id"],
                ]
            },
            headers=auth_csrf_headers(admin_headers),
        ),
        200,
    )
    assert TOKEN not in response.text
    assert response.json() == {
        "ok": True,
        "results": [
            {"booking_id": no_consent["id"], "status": "skipped", "error": "no_consent"},
            {"booking_id": already_sent["id"], "status": "skipped", "error": "already_sent"},
            {"booking_id": missing_id, "status": "not_found", "error": "not_found"},
            {"booking_id": failed_once["id"], "status": "sent"},
            {"booking_id": fresh["id"], "status": "sent"},
        ],
    }
    assert len(sent) == 2
    # Failed retry reuses the stored dedupe id; fresh booking gets one persisted.
    assert sent[0]["event"]["event_id"] == "44444444-4444-4444-8444-444444444444"
    generated_id = sent[1]["event"]["event_id"]
    uuid.UUID(generated_id)  # parses as a UUID
    assert fresh["fb_event_id"] == generated_id
    assert fresh["fb_status"] == "sent"
    assert len(store["facebook_events"]) == 2


def test_facebook_manual_send_no_pixel_and_no_token(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    booking = booking_row()
    store["bookings"] = [booking]
    use_store(monkeypatch, store)
    sent = install_send(monkeypatch)

    seed_settings(store, pixel="", mode="manual")
    no_pixel = check_admin(
        client.post(
            "/api/admin/facebook/send",
            json={"booking_ids": [booking["id"]]},
            headers=auth_csrf_headers(admin_headers),
        ),
        200,
    )
    assert no_pixel.json()["results"] == [
        {"booking_id": booking["id"], "status": "skipped", "error": "no_pixel"}
    ]

    seed_settings(store, mode="manual")
    monkeypatch.delenv("META_CAPI_TOKEN", raising=False)
    no_token = check_admin(
        client.post(
            "/api/admin/facebook/send",
            json={"booking_ids": [booking["id"]]},
            headers=auth_csrf_headers(admin_headers),
        ),
        200,
    )
    assert no_token.json()["results"] == [
        {"booking_id": booking["id"], "status": "skipped", "error": "no_token"}
    ]
    assert sent == []


def test_facebook_manual_send_too_old_is_skipped_without_meta_call(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, mode="manual")
    old = booking_row(created_at=days_ago(8))
    assert index._fb_is_too_old(old["created_at"]) is True
    store["bookings"] = [old]
    use_store(monkeypatch, store)
    sent = install_send(monkeypatch)

    response = check_admin(
        client.post(
            "/api/admin/facebook/send",
            json={"booking_ids": [old["id"]]},
            headers=auth_csrf_headers(admin_headers),
        ),
        200,
    )
    assert response.json()["results"] == [
        {"booking_id": old["id"], "status": "skipped", "error": "too_old"}
    ]
    assert sent == []
    assert old["fb_status"] == "skipped"
    assert old["fb_last_error"] == "too_old"
    assert len(store["facebook_events"]) == 1
    assert store["facebook_events"][0]["status"] == "skipped"
    assert store["facebook_events"][0]["error"] == "too_old"


@pytest.mark.parametrize("ids", [[], "not-a-list", ["x"] * 101])
def test_facebook_manual_send_bad_list_is_400(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    ids: Any,
) -> None:
    seed_settings(store, mode="manual")
    use_store(monkeypatch, store)
    sent = install_send(monkeypatch)
    response = check_admin(
        client.post(
            "/api/admin/facebook/send",
            json={"booking_ids": ids},
            headers=auth_csrf_headers(admin_headers),
        ),
        400,
    )
    assert response.json()["fields"] == {"booking_ids": "invalid"}
    assert sent == []


def test_facebook_test_endpoint_success_and_failure(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, mode="manual", test_code="TEST-1234")
    use_store(monkeypatch, store)
    sent = install_send(monkeypatch)

    response = check_admin(
        client.post(
            "/api/admin/facebook/test", json={}, headers=auth_csrf_headers(admin_headers)
        ),
        200,
    )
    assert response.json() == {"ok": True, "events_received": 1, "fbtrace_id": "trace-1"}
    assert TOKEN not in response.text
    assert len(sent) == 1
    assert sent[0]["test_event_code"] == "TEST-1234"
    assert sent[0]["event"]["event_name"] == "Lead"
    uuid.UUID(sent[0]["event"]["event_id"])
    log = store["facebook_events"][0]
    assert log["source"] == "server"
    assert log["booking_id"] is None
    assert log["status"] == "sent"
    assert log["payload"]["user_data"]["em"] == sha("test@example.com")
    assert "test@example.com" not in json.dumps(log["payload"])

    install_send(monkeypatch, result=("failed", {}, "http_500: meta said no"))
    failed = check_admin(
        client.post(
            "/api/admin/facebook/test", json={}, headers=auth_csrf_headers(admin_headers)
        ),
        502,
    )
    assert failed.json()["ok"] is False
    assert TOKEN not in failed.text
    assert store["facebook_events"][1]["status"] == "failed"


def test_facebook_test_endpoint_requires_pixel_and_token(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, pixel="", mode="manual")
    use_store(monkeypatch, store)
    sent = install_send(monkeypatch)
    response = check_admin(
        client.post(
            "/api/admin/facebook/test", json={}, headers=auth_csrf_headers(admin_headers)
        ),
        503,
    )
    assert response.json() == {"ok": False, "error": "admin_not_configured"}
    assert sent == []


def test_facebook_delete_match_data(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    booking = booking_row()
    store["bookings"] = [booking]
    use_store(monkeypatch, store)

    missing = check_admin(
        client.delete(
            "/api/admin/facebook/booking/00000000-0000-4000-8000-000000000099/match-data",
            headers=auth_csrf_headers(admin_headers),
        ),
        404,
    )
    assert missing.json() == {"ok": False, "error": "not_found"}

    response = check_admin(
        client.delete(
            f"/api/admin/facebook/booking/{booking['id']}/match-data",
            headers=auth_csrf_headers(admin_headers),
        ),
        200,
    )
    assert response.json() == {"ok": True}
    assert booking["client_ip"] is None
    assert booking["client_user_agent"] is None
    assert booking["fbp"] is None
    assert booking["fbc"] is None
    assert booking["name"] == "Ana Maria Lopez"


def test_facebook_token_never_in_responses_or_logs(
    client: TestClient,
    admin_headers: dict[str, str],
    db_env: None,
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    seed_settings(store, mode="auto", test_code="TEST-1234")
    store["bookings"] = [booking_row()]
    use_store(monkeypatch, store)
    install_send(monkeypatch)

    texts: list[str] = []
    with caplog.at_level(logging.WARNING, logger="gulf_standard"):
        created = post_booking(client, booking_body(marketing_consent=True, fb_event_id=FB_EVENT_ID))
        texts.append(created.text)
        for url in (
            "/api/admin/facebook/overview",
            "/api/admin/facebook/settings",
            "/api/admin/facebook/checklist",
            "/api/admin/facebook/customers?page=1&perPage=20",
            "/api/admin/facebook/events?page=1&perPage=20",
        ):
            texts.append(client.get(url, headers=admin_headers).text)
        texts.append(
            client.post(
                "/api/admin/facebook/test", json={}, headers=auth_csrf_headers(admin_headers)
            ).text
        )
        texts.append(
            client.post(
                "/api/admin/facebook/send",
                json={"booking_ids": [store["bookings"][0]["id"]]},
                headers=auth_csrf_headers(admin_headers),
            ).text
        )
    for text in texts:
        assert TOKEN not in text
    assert TOKEN not in caplog.text


# ---------------------------------------------------------------------------
# Retention cron extension
# ---------------------------------------------------------------------------


def test_cron_clears_fb_match_data_and_deletes_old_fb_logs(
    client: TestClient,
    db_env: None,
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CRON_SECRET", "cron-secret-value")
    booking = booking_row(created_at=days_ago(200), fb_sent_at=days_ago(200))
    store["bookings"] = [booking]
    calls = use_store(monkeypatch, store)

    response = client.get(
        "/api/cron/analytics-purge",
        headers={"Authorization": "Bearer cron-secret-value"},
    )
    assert response.status_code == 204, response.text
    assert response.headers.get("cache-control") == "no-store"
    assert response.content == b""

    assert booking["client_ip"] is None
    assert booking["client_user_agent"] is None
    assert booking["fbp"] is None
    assert booking["fbc"] is None

    updates = calls_of(calls, "update", "bookings")
    assert len(updates) == 1
    assert "fb_sent_at.lt." in updates[0][2]["params"]["or"]
    assert "created_at.lt." in updates[0][2]["params"]["or"]
    assert updates[0][2]["row"] == {
        "client_ip": None,
        "client_user_agent": None,
        "fbp": None,
        "fbc": None,
    }
    fb_deletes = calls_of(calls, "delete", "facebook_events")
    assert len(fb_deletes) == 1
    assert fb_deletes[0][2]["ts"].startswith("lt.")
    assert len(calls_of(calls, "delete", "analytics_events")) == 1


# ---------------------------------------------------------------------------
# Public pixel config
# ---------------------------------------------------------------------------


def test_facebook_public_config_demo_returns_empty_pixel(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    monkeypatch.delenv("DEMO_MODE", raising=False)

    response = check_json(client.get("/api/facebook/config"), 200)
    assert response.json() == {"ok": True, "pixel_id": ""}
    assert TOKEN not in response.text


def test_facebook_public_config_returns_pixel_without_secrets(
    client: TestClient,
    db_env: None,
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, pixel=PIXEL, mode="auto", test_code="TEST-SECRET-CODE")
    use_store(monkeypatch, store)

    response = check_json(client.get("/api/facebook/config"), 200)
    assert response.json() == {"ok": True, "pixel_id": PIXEL}
    assert TOKEN not in response.text
    assert "TEST-SECRET-CODE" not in response.text
    assert "auto" not in response.json()


def test_facebook_public_config_db_error_fails_closed(
    client: TestClient,
    db_env: None,
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, pixel=PIXEL, mode="auto")
    use_store(monkeypatch, store)

    async def explode(db: Any) -> dict[str, str]:
        raise RuntimeError("settings down")

    monkeypatch.setattr(index, "_fb_fetch_settings", explode)
    response = check_json(client.get("/api/facebook/config"), 200)
    assert response.json() == {"ok": True, "pixel_id": ""}
    assert TOKEN not in response.text


# ---------------------------------------------------------------------------
# Manual send dry_run preview
# ---------------------------------------------------------------------------


def test_facebook_send_dry_run_previews_payload_without_sending(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, mode="manual")
    with_event_id = booking_row()
    generated = booking_row(
        id="00000000-0000-4000-8000-000000000002", fb_event_id=None, fb_status="not_sent"
    )
    store["bookings"] = [with_event_id, generated]
    use_store(monkeypatch, store)
    sent = install_send(monkeypatch)

    response = check_admin(
        client.post(
            "/api/admin/facebook/send",
            json={"booking_ids": [with_event_id["id"], generated["id"]], "dry_run": True},
            headers=auth_csrf_headers(admin_headers),
        ),
        200,
    )
    assert TOKEN not in response.text
    results = response.json()["results"]
    assert [item["status"] for item in results] == ["preview", "preview"]

    payload = results[0]["payload"]
    assert payload["event_name"] == "Lead"
    assert payload["event_id"] == FB_EVENT_ID
    assert payload["custom_data"] == {"content_name": "booking", "currency": "usd"}
    assert payload["user_data"]["em"] == sha("ana@example.com")
    assert payload["user_data"]["ph"] == sha("18135550147")
    assert payload["user_data"]["client_ip_address"] == FULL_IP
    assert payload["user_data"]["client_user_agent"] == UA
    assert payload["user_data"]["fbp"] == "fb.1.1700000000.123456789"
    serialized = json.dumps(payload)
    assert "Ana@Example.com" not in serialized
    assert "+1 (813) 555-0147" not in serialized
    assert TOKEN not in serialized

    # A booking without a stored event_id previews a generated one, unpersisted.
    preview_id = results[1]["payload"]["event_id"]
    uuid.UUID(preview_id)
    assert generated["fb_event_id"] is None

    # No side effects at all: no Meta call, no log row, no booking mutation.
    assert sent == []
    assert store["facebook_events"] == []
    assert with_event_id["fb_status"] == "not_sent"
    assert generated["fb_status"] == "not_sent"


def test_facebook_send_dry_run_guards_and_no_pixel_needed(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # No pixel configured and no token in env: previews still build payloads.
    seed_settings(store, pixel="", mode="manual")
    monkeypatch.delenv("META_CAPI_TOKEN", raising=False)
    no_consent = booking_row(
        id="00000000-0000-4000-8000-000000000001", marketing_consent=False
    )
    too_old = booking_row(
        id="00000000-0000-4000-8000-000000000002", created_at=days_ago(8)
    )
    already_sent = booking_row(
        id="00000000-0000-4000-8000-000000000003", fb_status="sent", fb_sent_at=days_ago(0)
    )
    store["bookings"] = [no_consent, too_old, already_sent]
    use_store(monkeypatch, store)
    sent = install_send(monkeypatch)
    missing_id = "00000000-0000-4000-8000-000000000099"

    response = check_admin(
        client.post(
            "/api/admin/facebook/send",
            json={
                "booking_ids": [no_consent["id"], too_old["id"], missing_id, already_sent["id"]],
                "dry_run": True,
            },
            headers=auth_csrf_headers(admin_headers),
        ),
        200,
    )
    assert response.json()["results"] == [
        {"booking_id": no_consent["id"], "status": "skipped", "error": "no_consent"},
        {"booking_id": too_old["id"], "status": "skipped", "error": "too_old"},
        {"booking_id": missing_id, "status": "not_found", "error": "not_found"},
        {
            "booking_id": already_sent["id"],
            "status": "preview",
            "payload": response.json()["results"][3]["payload"],
        },
    ]
    assert response.json()["results"][3]["payload"]["event_name"] == "Lead"
    assert response.json()["results"][3]["payload"]["event_id"] == FB_EVENT_ID
    assert response.json()["results"][3]["payload"]["user_data"]["em"] == sha("ana@example.com")
    assert sent == []
    assert store["facebook_events"] == []
    # Unlike a real too-old attempt, a dry run leaves the booking untouched.
    assert too_old["fb_status"] == "not_sent"
    assert too_old["fb_last_error"] is None


def test_facebook_send_dry_run_still_requires_auth_and_csrf(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, mode="manual")
    booking = booking_row()
    store["bookings"] = [booking]
    use_store(monkeypatch, store)
    sent = install_send(monkeypatch)
    body = {"booking_ids": [booking["id"]], "dry_run": True}

    unauthenticated = check_admin(
        client.post("/api/admin/facebook/send", json=body, headers=csrf_headers()), 401
    )
    assert unauthenticated.json() == {"ok": False, "error": "unauthorized"}

    no_csrf = check_admin(
        client.post("/api/admin/facebook/send", json=body, headers=admin_headers), 403
    )
    assert no_csrf.json() == {"ok": False, "error": "forbidden"}
    assert sent == []
    assert store["facebook_events"] == []


# ---------------------------------------------------------------------------
# Booking-event note sanitizer (system-generated notes are never stored)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "note,expected",
    [
        ("Moved to confirmed", None),
        ("moved to confirmed", None),
        ("Moved to   completed", None),
        ("Confirmed by call", None),
        ("CONFIRMED BY CALL", None),
        ("Request received", None),
        ("Called the customer back", "Called the customer back"),
    ],
)
def test_booking_event_system_notes_are_dropped_on_insert(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    note: str,
    expected: Any,
) -> None:
    booking = booking_row(fb_status="not_sent")
    store["bookings"] = [booking]
    calls = use_store(monkeypatch, store)

    response = check_admin(
        client.patch(
            f"/api/admin/bookings/{booking['id']}",
            json={"status": "confirmed", "customerNote": note, "customerVisible": True},
            headers=auth_csrf_headers(admin_headers),
        ),
        200,
    )
    assert response.json()["booking"]["status"] == "confirmed"
    event_inserts = calls_of(calls, "insert", "booking_events")
    assert len(event_inserts) == 1
    assert event_inserts[0][2]["note"] == expected


def test_booking_initial_event_note_is_not_stored(
    client: TestClient,
    db_env: None,
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, mode="off")
    calls = use_store(monkeypatch, store)

    response = check_json(post_booking(client, booking_body(marketing_consent=False)), 200)
    assert response.json()["ok"] is True
    event_inserts = calls_of(calls, "insert", "booking_events")
    assert len(event_inserts) == 1
    assert event_inserts[0][2]["note"] is None
