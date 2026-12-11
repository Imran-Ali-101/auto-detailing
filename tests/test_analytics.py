"""Analytics stage 1 tests (api/index.py): collection, privacy, retention.

Offline only, following the pattern in test_api.py/test_admin.py: the
Supabase client is replaced with a small async-context-manager fake and the
in-memory analytics rate limiter is cleared around every test.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, Callable

import pytest
from fastapi.testclient import TestClient

import index

VISITOR_ID = "11111111-1111-4111-8111-111111111111"
SESSION_ID = "22222222-2222-4222-8222-222222222222"
FULL_IP = "203.0.113.42"
TEST_SALT = "test-analytics-salt"

DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
IPHONE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 "
    "Mobile/15E148 Safari/604.1"
)
IPAD_UA = (
    "Mozilla/5.0 (iPad; CPU OS 17_4 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1"
)


# ---------------------------------------------------------------------------
# Helpers (same fake-Db pattern as test_api.py)
# ---------------------------------------------------------------------------


@pytest.fixture()
def client() -> TestClient:
    return TestClient(index.app)


@pytest.fixture(autouse=True)
def clear_analytics_rate_limit():
    index._reset_analytics_rate_limit()
    yield
    index._reset_analytics_rate_limit()


@pytest.fixture()
def db_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")
    monkeypatch.setenv("ANALYTICS_SALT", TEST_SALT)
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.delenv("SITE_ORIGIN", raising=False)
    monkeypatch.delenv("CRON_SECRET", raising=False)


@pytest.fixture()
def demo_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    monkeypatch.delenv("DEMO_MODE", raising=False)


def make_fake_db(
    *,
    select: Callable[[str, Any], Any] | None = None,
    insert: Callable[[str, Any], Any] | None = None,
    update: Callable[[str, Any], Any] | None = None,
    delete: Callable[[str, Any], Any] | None = None,
    rpc: Callable[[str, Any], Any] | None = None,
) -> tuple[type, list[tuple[str, str, Any]]]:
    calls: list[tuple[str, str, Any]] = []
    handlers: dict[str, Callable[[str, Any], Any] | None] = {
        "select": select,
        "insert": insert,
        "update": update,
        "delete": delete,
        "rpc": rpc,
    }

    async def dispatch(method: str, table: str, payload: Any) -> Any:
        calls.append((method, table, payload))
        handler = handlers[method]
        if handler is None:
            return [] if method in ("select", "insert") else None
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

        async def rpc(self, name: str, params: dict | None = None) -> Any:
            return await dispatch("rpc", name, params)

    return FakeSupabase, calls


def calls_of(calls: list[tuple[str, str, Any]], method: str, table: str | None = None) -> list:
    return [c for c in calls if c[0] == method and (table is None or c[1] == table)]


def check_json(response: Any, status: int) -> Any:
    assert response.status_code == status, response.text
    assert response.headers.get("cache-control") == "no-store"
    return response


def check_no_content(response: Any) -> Any:
    assert response.status_code == 204, response.text
    assert response.headers.get("cache-control") == "no-store"
    assert response.content == b""
    return response


def analytics_headers(**overrides: Any) -> dict[str, str]:
    headers: dict[str, str] = {
        "Origin": "http://testserver",
        "Content-Type": "application/json",
        "User-Agent": DESKTOP_UA,
        "X-Forwarded-For": FULL_IP,
    }
    headers.update(overrides)
    return headers


def analytics_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "event": "pageview",
        "visitor_id": VISITOR_ID,
        "session_id": SESSION_ID,
        "path": "/",
        "lang": "en",
        "referrer": "",
        "consent": "granted",
    }
    body.update(overrides)
    return body


def post_analytics(client: TestClient, body: dict[str, Any], headers: dict[str, str] | None = None) -> Any:
    return client.post("/api/t", json=body, headers=headers or analytics_headers())


def booking_body(**overrides: Any) -> dict[str, Any]:
    day = index.shop_today()
    for _ in range(14):
        if day.isoweekday() % 7 in index.OPEN_WEEKDAYS:
            break
        day += timedelta(days=1)
    body: dict[str, Any] = {
        "name": "Ana Maria Lopez",
        "phone": "+1 (813) 555-0199",
        "email": "ana@example.com",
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


# ---------------------------------------------------------------------------
# Admin analytics helpers (stage 2)
# ---------------------------------------------------------------------------

ADMIN_ROW: dict[str, Any] = {
    "id": "admin-1",
    "email": "owner@example.com",
    "password_hash": "unused-in-these-tests",
    "token_version": 0,
    "must_change_password": False,
}

FIXED_NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)


@pytest.fixture()
def admin_env(db_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "test-jwt-secret-for-admin-analytics")


@pytest.fixture()
def admin_headers(admin_env: None) -> dict[str, str]:
    token = index._issue_admin_token({"id": "admin-1", "token_version": 0})
    assert token
    return {"Cookie": f"{index.ADMIN_COOKIE}={token}"}


def make_admin_fake(
    rpc: Callable[[str, Any], Any] | None = None,
) -> tuple[type, list[tuple[str, str, Any]]]:
    """Fake DB where the admins lookup succeeds and rpc is scripted per test."""

    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "admins":
            return [dict(ADMIN_ROW)]
        return []

    return make_fake_db(select=select, rpc=rpc)


def check_admin(response: Any, status: int) -> Any:
    """Admin analytics responses are no-store + noindex + DENY framed."""
    check_json(response, status)
    assert response.headers.get("x-robots-tag") == "noindex"
    assert response.headers.get("x-frame-options") == "DENY"
    return response


def fix_today_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin 'today' (UTC) so rolling-range params are deterministic."""
    monkeypatch.setattr(index, "_now_utc", lambda: FIXED_NOW)


def assert_no_secrets(response: Any) -> None:
    text = response.text
    for needle in ("ip_hash", "ua_hash", "secret-hash-value", FULL_IP):
        assert needle not in text, needle


def admin_get(client: TestClient, url: str, headers: dict[str, str]) -> Any:
    return client.get(url, headers=headers)


# ---------------------------------------------------------------------------
# Privacy helpers: masking, salt, client IP, UA parsing, geo
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("203.0.113.42", "203.0.113.0"),
        ("192.168.1.255", "192.168.1.0"),
        ("10.0.0.1", "10.0.0.0"),
        ("2001:db8:85a3:8d3:1319:8a2e:370:7348", "2001:db8:85a3::"),
        ("2001:0db8:0000:0000:0000:ff00:0042:8329", "2001:db8::"),
        ("::1", "::"),
        ("not-an-ip", ""),
        ("", ""),
        ("unknown", ""),
    ],
)
def test_mask_ip_ipv4_ipv6_and_invalid(raw: str, expected: str) -> None:
    assert index._mask_ip(raw) == expected


def test_client_ip_precedence_xff_then_real_ip_then_peer() -> None:
    peer = SimpleNamespace(host="198.51.100.9")
    xff = SimpleNamespace(
        headers={"x-forwarded-for": "203.0.113.42, 70.41.3.18", "x-real-ip": "198.51.100.1"},
        client=peer,
    )
    assert index._analytics_client_ip(xff) == "203.0.113.42"  # type: ignore[arg-type]

    real = SimpleNamespace(headers={"x-forwarded-for": "", "x-real-ip": "198.51.100.1"}, client=peer)
    assert index._analytics_client_ip(real) == "198.51.100.1"  # type: ignore[arg-type]

    direct = SimpleNamespace(headers={}, client=peer)
    assert index._analytics_client_ip(direct) == "198.51.100.9"  # type: ignore[arg-type]

    none = SimpleNamespace(headers={}, client=None)
    assert index._analytics_client_ip(none) == ""  # type: ignore[arg-type]


def test_daily_salt_changes_across_days_and_is_deterministic(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANALYTICS_SALT", TEST_SALT)
    day_one = date(2026, 1, 1)
    day_two = day_one + timedelta(days=1)

    salt_one = index._analytics_daily_salt(day_one)
    salt_two = index._analytics_daily_salt(day_two)
    assert salt_one == index._analytics_daily_salt(day_one)
    assert salt_one != salt_two

    # Derived yesterday == passing yesterday explicitly.
    assert index._analytics_hash(FULL_IP, day_one) != index._analytics_hash(FULL_IP, day_two)
    expected = hashlib.sha256(f"{salt_one}:{FULL_IP}".encode("utf-8")).hexdigest()
    assert index._analytics_hash(FULL_IP, day_one) == expected
    assert index._analytics_hash("", day_one) == ""
    for output in (salt_one, salt_two, expected):
        assert TEST_SALT not in output
        assert FULL_IP not in output


def test_analytics_hashes_are_empty_without_salt(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANALYTICS_SALT", raising=False)

    # No exception, and no hash is ever derived from an empty secret.
    assert index._analytics_daily_salt() == ""
    assert index._analytics_daily_salt(date(2026, 1, 1)) == ""
    assert index._analytics_hash(FULL_IP) == ""
    assert index._analytics_hash(DESKTOP_UA, date(2026, 1, 1)) == ""

    fake, calls = make_fake_db(insert=lambda t, r: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)
    check_no_content(post_analytics(client, analytics_body()))
    row = calls_of(calls, "insert", "analytics_events")[0][2]
    assert row["ip_hash"] is None
    assert row["ua_hash"] is None
    assert row["ip_masked"] == "203.0.113.0"


def test_parse_user_agent_desktop_mobile_tablet() -> None:
    desktop = index._parse_user_agent(DESKTOP_UA)
    assert desktop["browser"] == "Chrome"
    assert desktop["browser_version"].startswith("124")
    assert desktop["os"] == "Windows"
    assert desktop["device"] == "desktop"

    mobile = index._parse_user_agent(IPHONE_UA)
    assert mobile["device"] == "mobile"
    assert mobile["os"] == "iOS"

    tablet = index._parse_user_agent(IPAD_UA)
    assert tablet["device"] == "tablet"

    assert index._parse_user_agent("") == {
        "browser": None,
        "browser_version": None,
        "os": None,
        "device": "other",
    }


def test_geo_missing_and_invalid_headers() -> None:
    empty = index._analytics_geo(SimpleNamespace(headers={}))  # type: ignore[arg-type]
    assert empty == {
        "country": None,
        "region": None,
        "city": None,
        "lat": None,
        "lng": None,
        "tz": None,
    }

    req = SimpleNamespace(
        headers={
            "x-vercel-ip-country": "US",
            "x-vercel-ip-city": "New%20York",
            "x-vercel-ip-latitude": "999",
            "x-vercel-ip-longitude": "not-a-number",
            "x-vercel-ip-timezone": "America/New_York",
        }
    )
    geo = index._analytics_geo(req)  # type: ignore[arg-type]
    assert geo["country"] == "US"
    assert geo["city"] == "New York"
    assert geo["lat"] is None
    assert geo["lng"] is None
    assert geo["tz"] == "America/New_York"


def test_is_bot_ua_tokens() -> None:
    assert index._is_bot_ua("Mozilla/5.0 (compatible; Googlebot/2.1)")
    assert index._is_bot_ua("curl/8.5.0")
    assert index._is_bot_ua("python-requests/2.32.3")
    assert index._is_bot_ua("WhatsApp/2.24")
    assert not index._is_bot_ua(DESKTOP_UA)
    assert not index._is_bot_ua("")


def test_in_memory_rate_limit_window() -> None:
    assert index.ANALYTICS_RATE_LIMIT_PER_MINUTE == 120
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for _ in range(120):
        assert index._analytics_rate_limit_allowed(FULL_IP, now=now) is True
    assert index._analytics_rate_limit_allowed(FULL_IP, now=now) is False
    assert index._analytics_rate_limit_allowed("198.51.100.9", now=now) is True
    assert index._analytics_rate_limit_allowed(FULL_IP, now=now + timedelta(seconds=61)) is True


def test_consent_granted_values() -> None:
    assert index._analytics_consent_granted(True) is True
    assert index._analytics_consent_granted("granted") is True
    assert index._analytics_consent_granted(" Granted ") is True
    assert index._analytics_consent_granted(None) is False
    assert index._analytics_consent_granted(False) is False
    assert index._analytics_consent_granted("denied") is False
    assert index._analytics_consent_granted("") is False


# ---------------------------------------------------------------------------
# POST /api/t drops
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("consent", [None, False, "denied", ""])
def test_consent_not_granted_drops(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch, consent: Any
) -> None:
    fake, calls = make_fake_db(insert=lambda t, r: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)
    check_no_content(post_analytics(client, analytics_body(consent=consent)))
    assert calls_of(calls, "insert", "analytics_events") == []


def test_consent_missing_drops(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, calls = make_fake_db(insert=lambda t, r: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)
    body = analytics_body()
    del body["consent"]
    check_no_content(post_analytics(client, body))
    assert calls_of(calls, "insert", "analytics_events") == []


@pytest.mark.parametrize(
    "ua",
    [
        "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
        "curl/8.5.0",
        "python-requests/2.32.3",
        "Mozilla/5.0 (compatible; bingbot/2.0)",
    ],
)
def test_bot_ua_drops(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch, ua: str
) -> None:
    fake, calls = make_fake_db(insert=lambda t, r: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)
    check_no_content(post_analytics(client, analytics_body(), analytics_headers(**{"User-Agent": ua})))
    assert calls_of(calls, "insert", "analytics_events") == []


@pytest.mark.parametrize(
    "header",
    [
        {"Sec-Purpose": "prefetch"},
        {"Purpose": "prefetch"},
        {"X-Moz": "prefetch"},
    ],
)
def test_prefetch_drops(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch, header: dict[str, str]
) -> None:
    fake, calls = make_fake_db(insert=lambda t, r: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)
    check_no_content(post_analytics(client, analytics_body(), analytics_headers(**header)))
    assert calls_of(calls, "insert", "analytics_events") == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"event": "bogus_event"},
        {"event": ""},
        {"path": "no-leading-slash"},
        {"path": "/" + "x" * 300},  # 301 chars
        {"visitor_id": "not-a-uuid"},
        {"visitor_id": 12345},
        {"session_id": "not-a-uuid"},
        {"session_id": None},
        {"referrer": "https://example.com/" + "x" * 300},
        {"utm": {"utm_source": "x" * 201}},
        {"extra": {"blob": "x" * 2000}},
        {"extra": "not-an-object"},
    ],
)
def test_invalid_event_path_uuid_and_text_drop(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch, overrides: dict[str, Any]
) -> None:
    fake, calls = make_fake_db(insert=lambda t, r: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)
    check_no_content(post_analytics(client, analytics_body(**overrides)))
    assert calls_of(calls, "insert", "analytics_events") == []


@pytest.mark.parametrize("path", ["/admin", "/admin/bookings", "/admin/"])
def test_admin_path_drops(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    fake, calls = make_fake_db(insert=lambda t, r: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)
    check_no_content(post_analytics(client, analytics_body(path=path)))
    assert calls_of(calls, "insert", "analytics_events") == []


def test_origin_rejection_is_403(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, calls = make_fake_db(insert=lambda t, r: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)

    evil = check_json(
        post_analytics(client, analytics_body(), analytics_headers(Origin="https://evil.example")),
        403,
    )
    assert evil.json() == {"ok": False, "error": "forbidden"}

    missing = check_json(
        client.post(
            "/api/t",
            json=analytics_body(),
            headers={"Content-Type": "application/json", "User-Agent": DESKTOP_UA},
        ),
        403,
    )
    assert missing.json() == {"ok": False, "error": "forbidden"}
    assert calls_of(calls, "insert", "analytics_events") == []


def test_configured_site_origin_is_allowed(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SITE_ORIGIN", "https://shop.example.com")
    fake, calls = make_fake_db(insert=lambda t, r: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)
    check_no_content(
        post_analytics(client, analytics_body(), analytics_headers(Origin="https://shop.example.com"))
    )
    assert len(calls_of(calls, "insert", "analytics_events")) == 1


def test_admin_cookie_drops(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("JWT_SECRET", "test-jwt-secret-for-analytics")
    token = index._issue_admin_token({"id": "admin-1", "token_version": 0})
    assert token
    fake, calls = make_fake_db(insert=lambda t, r: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)

    headers = analytics_headers(**{"Cookie": f"{index.ADMIN_COOKIE}={token}"})
    check_no_content(post_analytics(client, analytics_body(), headers))
    assert calls_of(calls, "insert", "analytics_events") == []

    # A bogus cookie is not a valid session, so the event is accepted.
    bogus = analytics_headers(**{"Cookie": f"{index.ADMIN_COOKIE}=not-a-token"})
    check_no_content(post_analytics(client, analytics_body(), bogus))
    assert len(calls_of(calls, "insert", "analytics_events")) == 1


def test_non_json_content_type_is_415(client: TestClient) -> None:
    response = check_json(
        client.post(
            "/api/t",
            content=b"{}",
            headers={
                "Origin": "http://testserver",
                "Content-Type": "text/plain; charset=utf-8",
                "User-Agent": DESKTOP_UA,
            },
        ),
        415,
    )
    assert response.json() == {"ok": False, "error": "content_type"}


def test_oversize_body_is_413(client: TestClient) -> None:
    response = check_json(
        client.post(
            "/api/t",
            content=b"x" * (index.MAX_BODY_BYTES + 1),
            headers=analytics_headers(),
        ),
        413,
    )
    assert response.json() == {"ok": False, "error": "too_large"}


def test_rate_limit_is_429(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, calls = make_fake_db(insert=lambda t, r: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)
    for _ in range(index.ANALYTICS_RATE_LIMIT_PER_MINUTE):
        assert index._analytics_rate_limit_allowed(FULL_IP) is True

    response = check_json(post_analytics(client, analytics_body()), 429)
    assert response.json() == {"ok": False, "error": "rate_limited"}
    assert calls_of(calls, "insert", "analytics_events") == []


# ---------------------------------------------------------------------------
# POST /api/t acceptance
# ---------------------------------------------------------------------------


def test_successful_insert_is_enriched_and_hides_full_ip_and_ua(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, calls = make_fake_db(insert=lambda t, r: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)

    headers = analytics_headers(
        **{
            "X-Forwarded-For": f"{FULL_IP}, 70.41.3.18",
            "x-vercel-ip-country": "US",
            "x-vercel-ip-country-region": "FL",
            "x-vercel-ip-city": "St.%20Petersburg",
            "x-vercel-ip-latitude": "27.994",
            "x-vercel-ip-longitude": "-82.444",
            "x-vercel-ip-timezone": "America/New_York",
        }
    )
    body = analytics_body(
        referrer="https://www.google.com/search?q=detailing&utm_source=news&utm_medium=email&utm_campaign=spring",
    )
    check_no_content(post_analytics(client, body, headers))

    inserts = calls_of(calls, "insert", "analytics_events")
    assert len(inserts) == 1
    row = inserts[0][2]

    assert row["event"] == "pageview"
    assert row["path"] == "/"
    assert row["visitor_id"] == VISITOR_ID
    assert row["session_id"] == SESSION_ID
    assert row["consent"] == "granted"
    assert row["extra"] == {}
    assert index._parse_timestamp(row["ts"]) is not None

    assert row["country"] == "US"
    assert row["region"] == "FL"
    assert row["city"] == "St. Petersburg"
    assert row["lat"] == 27.99
    assert row["lng"] == -82.44
    assert row["tz"] == "America/New_York"

    assert row["browser"] == "Chrome"
    assert row["browser_version"].startswith("124")
    assert row["os"] == "Windows"
    assert row["device"] == "desktop"
    assert row["lang"] == "en"

    assert row["referrer_host"] == "www.google.com"
    assert row["utm_source"] == "news"
    assert row["utm_medium"] == "email"
    assert row["utm_campaign"] == "spring"

    assert row["ip_masked"] == "203.0.113.0"
    assert row["ip_hash"] == index._analytics_hash(FULL_IP)
    assert row["ua_hash"] == index._analytics_hash(DESKTOP_UA)

    serialized = json.dumps(row)
    assert FULL_IP not in serialized
    assert "Mozilla/5.0" not in serialized
    assert TEST_SALT not in serialized


def test_successful_insert_body_utm_wins_over_referrer_query(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, calls = make_fake_db(insert=lambda t, r: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)
    body = analytics_body(
        referrer="https://example.com/?utm_source=from-referrer",
        utm={"source": "from-body", "medium": "social", "campaign": "fall"},
    )
    check_no_content(post_analytics(client, body))
    row = calls_of(calls, "insert", "analytics_events")[0][2]
    assert row["utm_source"] == "from-body"
    assert row["utm_medium"] == "social"
    assert row["utm_campaign"] == "fall"


@pytest.mark.parametrize(
    "extra",
    [
        {"vehicle": "rocketship"},
        {"service": "rocketwash"},
        {"vehicle": 123},
        {"vehicle": "suv", "service": "nope"},
    ],
)
def test_quote_result_invalid_vehicle_or_service_drops(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch, extra: dict[str, Any]
) -> None:
    fake, calls = make_fake_db(insert=lambda t, r: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)
    body = analytics_body(event="quote_result", extra=extra)
    check_no_content(post_analytics(client, body))
    assert calls_of(calls, "insert", "analytics_events") == []


def test_quote_result_valid_vehicle_and_service_insert(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, calls = make_fake_db(insert=lambda t, r: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)
    # VEHICLES/SERVICES come from site_data.json (suv/wash are always present).
    body = analytics_body(event="quote_result", extra={"vehicle": "suv", "service": "wash"})
    check_no_content(post_analytics(client, body))
    inserts = calls_of(calls, "insert", "analytics_events")
    assert len(inserts) == 1
    assert inserts[0][2]["extra"] == {"vehicle": "suv", "service": "wash"}


def test_demo_mode_accepts_and_drops_without_db(
    client: TestClient, demo_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("demo analytics must not touch the database")

    fake, calls = make_fake_db(select=explode, insert=explode, update=explode, delete=explode)
    monkeypatch.setattr(index, "SupabaseClient", fake)

    check_no_content(post_analytics(client, analytics_body()))
    check_no_content(
        post_analytics(client, analytics_body(), analytics_headers(**{"User-Agent": "Googlebot/2.1"}))
    )
    assert calls == []


# ---------------------------------------------------------------------------
# Retention cron
# ---------------------------------------------------------------------------


def test_cron_unset_secret_is_503_and_wrong_token_is_403(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, calls = make_fake_db(delete=lambda t, p: None)
    monkeypatch.setattr(index, "SupabaseClient", fake)

    monkeypatch.delenv("CRON_SECRET", raising=False)
    unset = check_json(client.get("/api/cron/analytics-purge"), 503)
    assert unset.json() == {"ok": False, "error": "cron_not_configured"}

    monkeypatch.setenv("CRON_SECRET", "cron-secret-value")
    missing = check_json(client.get("/api/cron/analytics-purge"), 403)
    assert missing.json() == {"ok": False, "error": "forbidden"}
    wrong = check_json(
        client.get("/api/cron/analytics-purge", headers={"Authorization": "Bearer wrong"}),
        403,
    )
    assert wrong.json() == {"ok": False, "error": "forbidden"}
    assert calls_of(calls, "delete") == []


def test_cron_deletes_events_older_than_retention(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert index.ANALYTICS_RETENTION_DAYS == 190
    monkeypatch.setenv("CRON_SECRET", "cron-secret-value")
    fake, calls = make_fake_db(delete=lambda t, p: None)
    monkeypatch.setattr(index, "SupabaseClient", fake)

    before = datetime.now(timezone.utc)
    check_no_content(
        client.get(
            "/api/cron/analytics-purge",
            headers={"Authorization": "Bearer cron-secret-value"},
        )
    )
    after = datetime.now(timezone.utc)

    deletes = calls_of(calls, "delete", "analytics_events")
    assert len(deletes) == 1
    params = deletes[0][2]
    assert set(params) == {"ts"}
    assert params["ts"].startswith("lt.")
    cutoff = index._parse_timestamp(params["ts"][3:])
    assert cutoff is not None
    assert before - timedelta(days=190, seconds=5) <= cutoff <= after - timedelta(days=190) + timedelta(seconds=5)


def test_cron_demo_mode_is_204_without_db(
    client: TestClient, demo_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CRON_SECRET", "cron-secret-value")

    def explode(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("demo cron must not touch the database")

    fake, calls = make_fake_db(select=explode, insert=explode, update=explode, delete=explode)
    monkeypatch.setattr(index, "SupabaseClient", fake)

    check_no_content(
        client.get(
            "/api/cron/analytics-purge",
            headers={"Authorization": "Bearer cron-secret-value"},
        )
    )
    assert calls == []


# ---------------------------------------------------------------------------
# Bookings visitor_id
# ---------------------------------------------------------------------------


def test_booking_visitor_id_is_stored(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved: dict[str, Any] = {}

    def insert(table: str, row: dict) -> list[dict]:
        if table == "bookings":
            saved.update(row)
            return [{"id": "b1", "tracking_code": row["tracking_code"]}]
        return []

    fake, _calls = make_fake_db(select=lambda t, p: [], insert=insert)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    monkeypatch.setattr(index.random, "random", lambda: 1.0)

    response = check_json(client.post("/api/bookings", json=booking_body(visitor_id=VISITOR_ID)), 200)
    assert response.json()["ok"] is True
    assert saved["visitor_id"] == VISITOR_ID


def test_booking_without_visitor_id_stores_none(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved: dict[str, Any] = {}

    def insert(table: str, row: dict) -> list[dict]:
        if table == "bookings":
            saved.update(row)
            return [{"id": "b1", "tracking_code": row["tracking_code"]}]
        return []

    fake, _calls = make_fake_db(select=lambda t, p: [], insert=insert)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    monkeypatch.setattr(index.random, "random", lambda: 1.0)

    response = check_json(client.post("/api/bookings", json=booking_body()), 200)
    assert response.json()["ok"] is True
    assert saved["visitor_id"] is None


@pytest.mark.parametrize("bad", ["not-a-uuid", 12345, "11111111-1111-4111-8111"])
def test_booking_invalid_visitor_id_is_400(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch, bad: Any
) -> None:
    fake, calls = make_fake_db(select=lambda t, p: [], insert=lambda t, r: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)

    response = check_json(client.post("/api/bookings", json=booking_body(visitor_id=bad)), 400)
    body = response.json()
    assert body["error"] == "validation"
    assert body["fields"] == {"visitor_id": "invalid"}
    assert calls_of(calls, "insert", "bookings") == []


# ---------------------------------------------------------------------------
# Admin analytics endpoints (stage 2)
# ---------------------------------------------------------------------------

ADMIN_ANALYTICS_URLS = [
    "/api/admin/analytics/summary?range=7d",
    "/api/admin/analytics/timeseries?range=7d",
    "/api/admin/analytics/geo?range=7d",
    "/api/admin/analytics/sources?range=7d",
    "/api/admin/analytics/pages?range=7d",
    "/api/admin/analytics/devices?range=7d",
    "/api/admin/analytics/funnel?range=7d",
    "/api/admin/analytics/heatmap?range=7d",
    "/api/admin/analytics/visitors?range=7d&page=1&perPage=20",
    f"/api/admin/analytics/visitors/{VISITOR_ID}?range=7d",
]


@pytest.mark.parametrize("url", ADMIN_ANALYTICS_URLS)
def test_admin_analytics_without_cookie_is_401(
    client: TestClient, admin_env: None, monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    fake, calls = make_admin_fake(rpc=lambda name, params: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)

    response = check_admin(client.get(url), 401)
    assert response.json() == {"ok": False, "error": "unauthorized"}
    assert calls == []


def test_admin_analytics_bad_range_is_400(
    client: TestClient,
    admin_env: None,
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake, calls = make_admin_fake(rpc=lambda name, params: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)
    fix_today_utc(monkeypatch)

    response = check_admin(admin_get(client, "/api/admin/analytics/summary?range=bogus", admin_headers), 400)
    assert response.json() == {"ok": False, "error": "validation", "fields": {"range": "invalid"}}
    assert calls_of(calls, "rpc") == []


@pytest.mark.parametrize(
    "query,expected_fields",
    [
        ("", {"start": "required", "end": "required"}),
        ("&start=2026-12-01", {"end": "required"}),
        ("&end=2026-12-01", {"start": "required"}),
        ("&start=2026-13-01&end=2026-12-01", {"start": "invalid"}),
        ("&start=not-a-date&end=2026-12-01", {"start": "invalid"}),
        ("&start=2026-12-01&end=not-a-date", {"end": "invalid"}),
        ("&start=2026-12-10&end=2026-12-01", {"end": "before_start"}),
        ("&start=2026-12-01&end=2026-12-12", {"end": "future"}),
        ("&start=2026-05-24&end=2026-12-11", {"end": "too_long"}),
    ],
)
def test_admin_analytics_bad_custom_range_is_400(
    client: TestClient,
    admin_env: None,
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    query: str,
    expected_fields: dict[str, str],
) -> None:
    fake, calls = make_admin_fake(rpc=lambda name, params: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)
    fix_today_utc(monkeypatch)

    url = f"/api/admin/analytics/summary?range=custom{query}"
    response = check_admin(admin_get(client, url, admin_headers), 400)
    assert response.json() == {"ok": False, "error": "validation", "fields": expected_fields}
    assert calls_of(calls, "rpc") == []


@pytest.mark.parametrize(
    "query,field",
    [
        ("page=0", "page"),
        ("page=abc", "page"),
        ("page=-1", "page"),
        ("perPage=0", "perPage"),
        ("perPage=101", "perPage"),
        ("perPage=xyz", "perPage"),
    ],
)
def test_admin_analytics_bad_pagination_is_400(
    client: TestClient,
    admin_env: None,
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    query: str,
    field: str,
) -> None:
    fake, calls = make_admin_fake(rpc=lambda name, params: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)

    url = f"/api/admin/analytics/visitors?range=7d&{query}"
    response = check_admin(admin_get(client, url, admin_headers), 400)
    body = response.json()
    assert body["error"] == "validation"
    assert body["fields"][field] == "invalid"
    assert calls_of(calls, "rpc") == []


def test_admin_analytics_bad_visitor_uuid_is_400(
    client: TestClient,
    admin_env: None,
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake, calls = make_admin_fake(rpc=lambda name, params: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)

    response = check_admin(
        admin_get(client, "/api/admin/analytics/visitors/not-a-uuid?range=7d", admin_headers),
        400,
    )
    assert response.json() == {
        "ok": False,
        "error": "validation",
        "fields": {"visitor_id": "invalid"},
    }
    assert calls_of(calls, "rpc") == []


def test_admin_analytics_summary_happy_path_and_custom_range(
    client: TestClient,
    admin_env: None,
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        {
            "visits": 10,
            "visitors": 4,
            "sessions": 5,
            "bookings": 1,
            "previous_visits": 5,
            "previous_visitors": 2,
            "previous_sessions": 3,
            "previous_bookings": 0,
            "ip_hash": "secret-hash-value",
            "ua_hash": "secret-hash-value",
        }
    ]
    fake, calls = make_admin_fake(rpc=lambda name, params: rows)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    fix_today_utc(monkeypatch)

    response = check_admin(
        admin_get(client, "/api/admin/analytics/summary?range=7d", admin_headers), 200
    )
    assert_no_secrets(response)
    assert response.json() == {
        "ok": True,
        "range": "7d",
        "start": "2026-12-05",
        "end": "2026-12-11",
        "totals": {"visits": 10, "visitors": 4, "sessions": 5, "bookings": 1, "conversion": 0.25},
        "previous": {"visits": 5, "visitors": 2, "sessions": 3, "bookings": 0, "conversion": 0.0},
        "change": {
            "visits": 1.0,
            "visitors": 1.0,
            "sessions": 0.666667,
            "bookings": 0.0,
            "conversion": 0.0,
        },
    }
    rpc_calls = calls_of(calls, "rpc", "analytics_summary_range")
    assert len(rpc_calls) == 1
    assert rpc_calls[0][2] == {"p_start": "2026-12-05", "p_end": "2026-12-11", "p_tz": index._shop_timezone_name()}

    custom = check_admin(
        admin_get(
            client,
            "/api/admin/analytics/summary?range=custom&start=2026-12-01&end=2026-12-07",
            admin_headers,
        ),
        200,
    )
    assert custom.json()["range"] == "custom"
    assert custom.json()["start"] == "2026-12-01"
    assert custom.json()["end"] == "2026-12-07"
    rpc_calls = calls_of(calls, "rpc", "analytics_summary_range")
    assert rpc_calls[1][2] == {"p_start": "2026-12-01", "p_end": "2026-12-07", "p_tz": index._shop_timezone_name()}


def test_admin_analytics_default_range_is_30d_utc(
    client: TestClient,
    admin_env: None,
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake, calls = make_admin_fake(rpc=lambda name, params: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)
    fix_today_utc(monkeypatch)

    response = check_admin(admin_get(client, "/api/admin/analytics/timeseries", admin_headers), 200)
    items = response.json()["items"]
    assert len(items) == 30
    assert items[0]["day"] == "2026-11-12"
    assert items[-1]["day"] == "2026-12-11"
    rpc_calls = calls_of(calls, "rpc", "analytics_timeseries_range")
    assert rpc_calls[0][2] == {"p_start": "2026-11-12", "p_end": "2026-12-11", "p_tz": index._shop_timezone_name()}


def test_admin_analytics_timeseries_happy_path_fills_zero_days(
    client: TestClient,
    admin_env: None,
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        {"day": "2026-12-05", "visits": "3", "uniques": 2, "ip_hash": "secret-hash-value"},
        {"day": "2026-12-07", "visits": 1, "uniques": 1},
    ]
    fake, calls = make_admin_fake(rpc=lambda name, params: rows)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    fix_today_utc(monkeypatch)

    response = check_admin(
        admin_get(client, "/api/admin/analytics/timeseries?range=7d", admin_headers), 200
    )
    assert_no_secrets(response)
    assert response.json() == {
        "ok": True,
        "items": [
            {"day": "2026-12-05", "visits": 3, "uniques": 2},
            {"day": "2026-12-06", "visits": 0, "uniques": 0},
            {"day": "2026-12-07", "visits": 1, "uniques": 1},
            {"day": "2026-12-08", "visits": 0, "uniques": 0},
            {"day": "2026-12-09", "visits": 0, "uniques": 0},
            {"day": "2026-12-10", "visits": 0, "uniques": 0},
            {"day": "2026-12-11", "visits": 0, "uniques": 0},
        ],
    }
    rpc_calls = calls_of(calls, "rpc", "analytics_timeseries_range")
    assert rpc_calls[0][2] == {"p_start": "2026-12-05", "p_end": "2026-12-11", "p_tz": index._shop_timezone_name()}


def test_admin_analytics_geo_happy_path(
    client: TestClient,
    admin_env: None,
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        {
            "country": "US",
            "region": "FL",
            "city": "Tampa",
            "lat": "27.99",
            "lng": -82.44,
            "visits": "12",
            "uniques": 7,
            "ip_hash": "secret-hash-value",
            "ua_hash": "secret-hash-value",
            "ip": FULL_IP,
        }
    ]
    fake, calls = make_admin_fake(rpc=lambda name, params: rows)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    fix_today_utc(monkeypatch)

    response = check_admin(admin_get(client, "/api/admin/analytics/geo?range=7d", admin_headers), 200)
    assert_no_secrets(response)
    assert response.json() == {
        "ok": True,
        "items": [
            {
                "country": "US",
                "region": "FL",
                "city": "Tampa",
                "lat": 27.99,
                "lng": -82.44,
                "visits": 12,
                "uniques": 7,
            }
        ],
    }
    rpc_calls = calls_of(calls, "rpc", "analytics_geo_range")
    assert rpc_calls[0][2] == {"p_start": "2026-12-05", "p_end": "2026-12-11", "p_tz": index._shop_timezone_name(), "p_limit": 100}


def test_admin_analytics_sources_happy_path(
    client: TestClient,
    admin_env: None,
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        {"source": "news", "medium": "email", "campaign": "spring", "visits": 9, "uniques": 6},
        {"utm_source": "google", "utm_medium": "cpc", "utm_campaign": None, "visits": 4, "uniques": 3},
    ]
    fake, calls = make_admin_fake(rpc=lambda name, params: rows)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    fix_today_utc(monkeypatch)

    response = check_admin(
        admin_get(client, "/api/admin/analytics/sources?range=7d", admin_headers), 200
    )
    assert response.json() == {
        "ok": True,
        "items": [
            {"source": "news", "medium": "email", "campaign": "spring", "visits": 9, "uniques": 6},
            {"source": "google", "medium": "cpc", "campaign": None, "visits": 4, "uniques": 3},
        ],
    }
    rpc_calls = calls_of(calls, "rpc", "analytics_sources_range")
    assert rpc_calls[0][2] == {"p_start": "2026-12-05", "p_end": "2026-12-11", "p_tz": index._shop_timezone_name(), "p_limit": 100}


def test_admin_analytics_pages_happy_path(
    client: TestClient,
    admin_env: None,
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        {"path": "/", "visits": 20, "uniques": 11, "ip_hash": "secret-hash-value"},
        {"path": "/booking.html", "visits": "6", "uniques": 5},
    ]
    fake, calls = make_admin_fake(rpc=lambda name, params: rows)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    fix_today_utc(monkeypatch)

    response = check_admin(admin_get(client, "/api/admin/analytics/pages?range=7d", admin_headers), 200)
    assert_no_secrets(response)
    assert response.json() == {
        "ok": True,
        "items": [
            {"path": "/", "visits": 20, "uniques": 11},
            {"path": "/booking.html", "visits": 6, "uniques": 5},
        ],
    }
    rpc_calls = calls_of(calls, "rpc", "analytics_pages_range")
    assert rpc_calls[0][2] == {"p_start": "2026-12-05", "p_end": "2026-12-11", "p_tz": index._shop_timezone_name(), "p_limit": 100}


def test_admin_analytics_devices_happy_path(
    client: TestClient,
    admin_env: None,
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        {
            "browser": "Chrome",
            "os": "Windows",
            "device": "desktop",
            "visits": 15,
            "uniques": 9,
            "ua_hash": "secret-hash-value",
        }
    ]
    fake, calls = make_admin_fake(rpc=lambda name, params: rows)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    fix_today_utc(monkeypatch)

    response = check_admin(
        admin_get(client, "/api/admin/analytics/devices?range=7d", admin_headers), 200
    )
    assert_no_secrets(response)
    assert response.json() == {
        "ok": True,
        "items": [
            {"browser": "Chrome", "os": "Windows", "device": "desktop", "visits": 15, "uniques": 9}
        ],
    }
    rpc_calls = calls_of(calls, "rpc", "analytics_devices_range")
    assert rpc_calls[0][2] == {"p_start": "2026-12-05", "p_end": "2026-12-11", "p_tz": index._shop_timezone_name(), "p_limit": 100}


def test_admin_analytics_funnel_happy_path(
    client: TestClient,
    admin_env: None,
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        {"id": "visit", "step_count": 10},
        {"id": "quote_started", "count": 4},
        {"id": "quote_result", "count": 2},
        {"id": "booking_opened", "count": 3},
        {"id": "booking_submitted", "count": 1},
        {"id": "confirmed", "count": 1},
        {"id": "completed", "count": 0},
        {"id": "bogus_step", "count": 99},
    ]
    fake, calls = make_admin_fake(rpc=lambda name, params: rows)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    fix_today_utc(monkeypatch)

    response = check_admin(
        admin_get(client, "/api/admin/analytics/funnel?range=7d", admin_headers), 200
    )
    body = response.json()
    assert body["ok"] is True
    assert body["steps"] == [
        {"id": "visit", "count": 10},
        {"id": "quote_started", "count": 4},
        {"id": "quote_result", "count": 2},
        {"id": "booking_opened", "count": 3},
        {"id": "booking_submitted", "count": 1},
        {"id": "confirmed", "count": 1},
        {"id": "completed", "count": 0},
    ]
    assert [(d["from"], d["to"]) for d in body["dropoff"]] == [
        ("visit", "quote_started"),
        ("quote_started", "quote_result"),
        ("quote_result", "booking_opened"),
        ("booking_opened", "booking_submitted"),
        ("booking_submitted", "confirmed"),
        ("confirmed", "completed"),
    ]
    assert [d["rate"] for d in body["dropoff"]] == pytest.approx(
        [0.6, 0.5, 0.0, 0.666667, 0.0, 1.0]
    )
    rpc_calls = calls_of(calls, "rpc", "analytics_funnel_range")
    assert rpc_calls[0][2] == {"p_start": "2026-12-05", "p_end": "2026-12-11", "p_tz": index._shop_timezone_name()}


def test_admin_analytics_heatmap_happy_path(
    client: TestClient,
    admin_env: None,
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [{"dow": 1, "hour": 9, "visits": "5", "ip_hash": "secret-hash-value"}]
    fake, calls = make_admin_fake(rpc=lambda name, params: rows)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    fix_today_utc(monkeypatch)

    response = check_admin(
        admin_get(client, "/api/admin/analytics/heatmap?range=7d", admin_headers), 200
    )
    assert_no_secrets(response)
    items = response.json()["items"]
    assert len(items) == 168
    assert items[0] == {"dow": 0, "hour": 0, "visits": 0}
    assert items[1 * 24 + 9] == {"dow": 1, "hour": 9, "visits": 5}
    assert items[-1] == {"dow": 6, "hour": 23, "visits": 0}
    rpc_calls = calls_of(calls, "rpc", "analytics_heatmap_range")
    assert rpc_calls[0][2] == {"p_start": "2026-12-05", "p_end": "2026-12-11", "p_tz": index._shop_timezone_name()}


def _visitor_row(number: int, **overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "visitor_id": f"00000000-0000-4000-8000-{number:012d}",
        "ip_masked": "203.0.113.0",
        "country": "US",
        "region": "FL",
        "city": "Tampa",
        "first_seen": "2026-12-05T10:00:00Z",
        "last_seen": "2026-12-11T10:00:00Z",
        "pages_viewed": "3",
        "source": "news",
        "device": "desktop",
        "booked": False,
        "ip_hash": "secret-hash-value",
        "ua_hash": "secret-hash-value",
        "ip": FULL_IP,
    }
    row.update(overrides)
    return row


def test_admin_analytics_visitors_happy_path_paginates(
    client: TestClient,
    admin_env: None,
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        _visitor_row(1, booked="true"),
        _visitor_row(2),
        _visitor_row(3, source=None, device=None, pages_viewed=1),
    ]

    def rpc(name: str, params: Any) -> list[dict[str, Any]]:
        return rows if params.get("p_offset") == 0 else rows[2:]

    fake, calls = make_admin_fake(rpc=rpc)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    fix_today_utc(monkeypatch)

    first = check_admin(
        admin_get(client, "/api/admin/analytics/visitors?range=7d&page=1&perPage=2", admin_headers),
        200,
    )
    assert_no_secrets(first)
    body = first.json()
    assert body["page"] == 1 and body["perPage"] == 2 and body["hasMore"] is True
    assert body["items"] == [
        {
            "visitor_id": "00000000-0000-4000-8000-000000000001",
            "ip_masked": "203.0.113.0",
            "country": "US",
            "region": "FL",
            "city": "Tampa",
            "first_seen": "2026-12-05T10:00:00Z",
            "last_seen": "2026-12-11T10:00:00Z",
            "pages_viewed": 3,
            "source": "news",
            "device": "desktop",
            "booked": True,
        },
        {
            "visitor_id": "00000000-0000-4000-8000-000000000002",
            "ip_masked": "203.0.113.0",
            "country": "US",
            "region": "FL",
            "city": "Tampa",
            "first_seen": "2026-12-05T10:00:00Z",
            "last_seen": "2026-12-11T10:00:00Z",
            "pages_viewed": 3,
            "source": "news",
            "device": "desktop",
            "booked": False,
        },
    ]
    rpc_calls = calls_of(calls, "rpc", "analytics_visitors_range")
    assert rpc_calls[0][2] == {
        "p_start": "2026-12-05",
        "p_end": "2026-12-11",
        "p_tz": index._shop_timezone_name(),
        "p_limit": 3,
        "p_offset": 0,
    }

    second = check_admin(
        admin_get(client, "/api/admin/analytics/visitors?range=7d&page=2&perPage=2", admin_headers),
        200,
    )
    second_body = second.json()
    assert second_body["page"] == 2 and second_body["hasMore"] is False
    assert len(second_body["items"]) == 1
    assert second_body["items"][0]["source"] == "direct"
    assert second_body["items"][0]["device"] == "other"
    rpc_calls = calls_of(calls, "rpc", "analytics_visitors_range")
    assert rpc_calls[1][2]["p_limit"] == 3
    assert rpc_calls[1][2]["p_offset"] == 2


def test_admin_analytics_visitor_detail_happy_path(
    client: TestClient,
    admin_env: None,
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    visitor = _visitor_row(1, visitor_id=VISITOR_ID, booked=True)
    events = [
        {
            "ts": "2026-12-10T09:00:00Z",
            "event": "pageview",
            "path": "/",
            "browser": "Chrome",
            "os": "Windows",
            "device": "desktop",
            "country": "US",
            "region": "FL",
            "city": "Tampa",
            "ip_masked": "203.0.113.0",
            "extra": {},
            "ip_hash": "secret-hash-value",
            "ua_hash": "secret-hash-value",
            "ip": FULL_IP,
        },
        {
            "ts": "2026-12-10T09:05:00Z",
            "event": "quote_result",
            "path": "/booking.html",
            "browser": "Chrome",
            "os": "Windows",
            "device": "desktop",
            "country": "US",
            "region": "FL",
            "city": "Tampa",
            "ip_masked": "203.0.113.0",
            "extra": {"vehicle": "suv", "service": "wash"},
            "lat": 27.99,
            "lng": -82.44,
        },
    ]

    def rpc(name: str, params: Any) -> list[dict[str, Any]]:
        return {"analytics_visitor_range": [visitor], "analytics_visitor_events_range": events}.get(
            name, []
        )

    fake, calls = make_admin_fake(rpc=rpc)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    fix_today_utc(monkeypatch)

    response = check_admin(
        admin_get(client, f"/api/admin/analytics/visitors/{VISITOR_ID}?range=7d", admin_headers),
        200,
    )
    assert_no_secrets(response)
    body = response.json()
    assert body["ok"] is True
    assert body["visitor"] == {
        "visitor_id": VISITOR_ID,
        "ip_masked": "203.0.113.0",
        "country": "US",
        "region": "FL",
        "city": "Tampa",
        "first_seen": "2026-12-05T10:00:00Z",
        "last_seen": "2026-12-11T10:00:00Z",
        "pages_viewed": 3,
        "source": "news",
        "device": "desktop",
        "booked": True,
    }
    assert body["events"] == [
        {
            "ts": "2026-12-10T09:00:00Z",
            "event": "pageview",
            "path": "/",
            "browser": "Chrome",
            "os": "Windows",
            "device": "desktop",
            "country": "US",
            "region": "FL",
            "city": "Tampa",
            "ip_masked": "203.0.113.0",
            "extra": {},
        },
        {
            "ts": "2026-12-10T09:05:00Z",
            "event": "quote_result",
            "path": "/booking.html",
            "browser": "Chrome",
            "os": "Windows",
            "device": "desktop",
            "country": "US",
            "region": "FL",
            "city": "Tampa",
            "ip_masked": "203.0.113.0",
            "extra": {"vehicle": "suv", "service": "wash"},
        },
    ]

    visitor_calls = calls_of(calls, "rpc", "analytics_visitor_range")
    assert visitor_calls[0][2] == {
        "p_visitor_id": VISITOR_ID,
        "p_start": "2026-12-05",
        "p_end": "2026-12-11",
        "p_tz": index._shop_timezone_name(),
    }
    event_calls = calls_of(calls, "rpc", "analytics_visitor_events_range")
    assert event_calls[0][2] == {
        "p_visitor_id": VISITOR_ID,
        "p_start": "2026-12-05",
        "p_end": "2026-12-11",
        "p_tz": index._shop_timezone_name(),
        "p_limit": 500,
    }


def test_admin_analytics_visitor_detail_not_found(
    client: TestClient,
    admin_env: None,
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake, calls = make_admin_fake(rpc=lambda name, params: [])
    monkeypatch.setattr(index, "SupabaseClient", fake)

    response = check_admin(
        admin_get(client, f"/api/admin/analytics/visitors/{VISITOR_ID}?range=7d", admin_headers),
        404,
    )
    assert response.json() == {"ok": False, "error": "not_found"}
    assert calls_of(calls, "rpc", "analytics_visitor_events_range") == []


# ---------------------------------------------------------------------------
# Shop timezone: resolver, local day bounds, DST
# ---------------------------------------------------------------------------


def _utc(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def test_shop_timezone_invalid_falls_back_without_raising(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(index, "_SITE_DATA", {"shop": {"timezone": "Not/AZone"}})
    monkeypatch.setattr(index, "_SHOP_TZ_WARNING_EMITTED", False)

    with caplog.at_level(logging.WARNING, logger="gulf_standard"):
        assert index._shop_timezone_name() == "America/New_York"
        assert index._shop_timezone().key == "America/New_York"
        # A second resolution does not warn again.
        assert index._shop_timezone_name() == "America/New_York"

    assert caplog.text.count("invalid shop timezone") == 1
    assert "Not/AZone" not in caplog.text


def test_shop_timezone_reads_configured_zone_and_shop_today_follows_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(index, "_now_utc", lambda: _utc(2026, 3, 9, 4, 30))

    monkeypatch.setattr(index, "_SITE_DATA", {"shop": {"timezone": "America/Chicago"}})
    assert index._shop_timezone_name() == "America/Chicago"
    assert index._shop_timezone().key == "America/Chicago"
    # 04:30Z is still 23:30 on Mar 8 in Chicago (CDT)...
    assert index.shop_today() == date(2026, 3, 8)

    monkeypatch.setattr(index, "_SITE_DATA", {"shop": {"timezone": "America/New_York"}})
    # ...but already 00:30 on Mar 9 in New York (EDT).
    assert index.shop_today() == date(2026, 3, 9)


def test_shop_day_bounds_midnight_new_york(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(index, "_SITE_DATA", {"shop": {"timezone": "America/New_York"}})
    tz = index._shop_timezone()

    start, end = index._shop_day_bounds_utc(date(2026, 3, 8))
    assert start == _utc(2026, 3, 8, 5)  # midnight EST
    assert end == _utc(2026, 3, 9, 4)  # midnight EDT

    # 23:30 on Mar 8 in New York still belongs to Mar 8; 00:30 Mar 9 is Mar 9.
    assert _utc(2026, 3, 9, 3, 30).astimezone(tz).date() == date(2026, 3, 8)
    assert _utc(2026, 3, 9, 4, 30).astimezone(tz).date() == date(2026, 3, 9)


def test_shop_day_bounds_dst_spring_forward_is_23_hours(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(index, "_SITE_DATA", {"shop": {"timezone": "America/New_York"}})
    tz = index._shop_timezone()

    start, end = index._shop_day_bounds_utc(date(2026, 3, 8))
    assert end - start == timedelta(hours=23)

    before = _utc(2026, 3, 8, 6, 59).astimezone(tz)  # 01:59 EST
    after = _utc(2026, 3, 8, 7, 0).astimezone(tz)  # 03:00 EDT (2am skipped)
    assert before.date() == date(2026, 3, 8) and before.hour == 1
    assert after.date() == date(2026, 3, 8) and after.hour == 3


def test_shop_day_bounds_dst_fall_back_is_25_hours(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(index, "_SITE_DATA", {"shop": {"timezone": "America/New_York"}})
    tz = index._shop_timezone()

    start, end = index._shop_day_bounds_utc(date(2026, 11, 1))
    assert start == _utc(2026, 11, 1, 4)  # midnight EDT
    assert end == _utc(2026, 11, 2, 5)  # midnight EST
    assert end - start == timedelta(hours=25)

    # 23:30 on Nov 1 EST (the repeated day) still buckets to Nov 1.
    assert _utc(2026, 11, 2, 4, 30).astimezone(tz).date() == date(2026, 11, 1)


def test_analytics_custom_range_dst_day_passes_shop_tz_to_sql(
    client: TestClient,
    admin_env: None,
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(index, "_SITE_DATA", {"shop": {"timezone": "America/New_York"}})
    rows = [
        {
            "visits": 3,
            "visitors": 2,
            "sessions": 2,
            "bookings": 0,
            "previous_visits": 1,
            "previous_visitors": 1,
            "previous_sessions": 1,
            "previous_bookings": 0,
        }
    ]
    fake, calls = make_admin_fake(rpc=lambda name, params: rows)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    fix_today_utc(monkeypatch)

    response = check_admin(
        admin_get(
            client,
            "/api/admin/analytics/summary?range=custom&start=2026-03-08&end=2026-03-08",
            admin_headers,
        ),
        200,
    )
    body = response.json()
    # Response echoes the requested local calendar dates unchanged...
    assert body["start"] == "2026-03-08"
    assert body["end"] == "2026-03-08"
    # ...while the SQL receives the shop timezone for its UTC bounds.
    rpc_calls = calls_of(calls, "rpc", "analytics_summary_range")
    assert rpc_calls[0][2] == {
        "p_start": "2026-03-08",
        "p_end": "2026-03-08",
        "p_tz": "America/New_York",
    }
