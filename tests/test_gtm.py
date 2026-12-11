"""GTM/GA4 tests (api/index.py): public config, admin settings, forwarding.

Offline only: Supabase is a small stateful fake (pattern from
test_facebook.py) and the GA4 endpoint is a fake httpx client. No real
Google or Supabase calls are made.
"""

from __future__ import annotations

import copy
import json
import logging
import urllib.parse
import uuid
from datetime import datetime, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient

import index

SECRET = "gtm-secret-XYZ-987"
CONTAINER = "GTM-ABC123"
MEASUREMENT = "G-ABC12345"
VISITOR_ID = "11111111-1111-4111-8111-111111111111"
SESSION_ID = "22222222-2222-4222-8222-222222222222"
FULL_IP = "203.0.113.42"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0"
ADMIN_ROW = {
    "id": "admin-1",
    "email": "owner@example.com",
    "password_hash": "unused",
    "token_version": 0,
    "must_change_password": False,
}


def make_store() -> dict[str, Any]:
    return {"settings": [], "admins": [dict(ADMIN_ROW)], "analytics_rows": []}


def seed_settings(
    store: dict[str, Any],
    *,
    container: str = CONTAINER,
    server_url: str = "",
    measurement: str = MEASUREMENT,
    server_forward: str = "true",
) -> None:
    store["settings"] = [
        {"key": "gtm_container_id", "value": container, "updated_at": "2026-12-01T00:00:00Z"},
        {"key": "gtm_server_url", "value": server_url, "updated_at": "2026-12-01T00:00:00Z"},
        {"key": "gtm_measurement_id", "value": measurement, "updated_at": "2026-12-01T00:00:00Z"},
        {"key": "gtm_server_forward", "value": server_forward, "updated_at": "2026-12-01T00:00:00Z"},
    ]


def make_fake_db(store: dict[str, Any]):
    calls: list[tuple[str, str, Any]] = []

    def select(table: str, params: Any) -> list[dict[str, Any]]:
        params = params or {}
        if table == "admins":
            return copy.deepcopy(store["admins"])
        if table == "settings":
            rows = copy.deepcopy(store["settings"])
            key = params.get("key", "") if isinstance(params.get("key", ""), str) else ""
            if key.startswith("in.("):
                wanted = key[4:-1].split(",")
                return [row for row in rows if row.get("key") in wanted]
            if key.startswith("eq."):
                return [row for row in rows if row.get("key") == key[3:]][:1]
            return rows
        return []

    def insert(table: str, row: dict[str, Any]) -> list[dict[str, Any]]:
        if table == "analytics_events":
            store["analytics_rows"].append(copy.deepcopy(row))
        if table == "settings":
            existing = [r for r in store["settings"] if r.get("key") == row.get("key")]
            if existing:
                existing[0].update(copy.deepcopy(row))
            else:
                store["settings"].append(copy.deepcopy(row))
        return [copy.deepcopy(row)]

    def update(table: str, payload: dict[str, Any]) -> None:
        params = payload.get("params") or {}
        changes = payload.get("row") or {}
        if table == "settings":
            wanted = str(params.get("key", "")).removeprefix("eq.")
            for row in store["settings"]:
                if row.get("key") == wanted:
                    row.update(copy.deepcopy(changes))
        return None

    async def dispatch(method: str, table: str, payload: Any) -> Any:
        calls.append((method, table, payload))
        handler = {
            "select": select,
            "insert": insert,
            "update": update,
            "delete": lambda t, p: None,
        }[method]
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


@pytest.fixture()
def db_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")
    monkeypatch.setenv("JWT_SECRET", "test-jwt-secret-for-gtm")
    monkeypatch.setenv("GTM_API_SECRET", SECRET)
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.delenv("SITE_ORIGIN", raising=False)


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


def check_no_content(response: Any) -> Any:
    assert response.status_code == 204, response.text
    assert response.headers.get("cache-control") == "no-store"
    assert response.content == b""
    return response


def install_fake_httpx(monkeypatch: pytest.MonkeyPatch, outcome: Any = 200):
    captured: dict[str, Any] = {"calls": [], "timeout": None}

    class FakeResponse:
        def __init__(self, status_code: int) -> None:
            self.status_code = status_code

        def json(self) -> Any:
            return {}

    class FakeClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            captured["timeout"] = kwargs.get("timeout")

        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *args: Any) -> bool:
            return False

        async def post(self, url: str, json: Any = None) -> Any:
            captured["calls"].append({"url": url, "json": copy.deepcopy(json)})
            if isinstance(outcome, Exception):
                raise outcome
            return FakeResponse(int(outcome))

    monkeypatch.setattr(index.httpx, "AsyncClient", FakeClient)
    return captured


def analytics_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "event": "pageview",
        "visitor_id": VISITOR_ID,
        "session_id": SESSION_ID,
        "path": "/pricing",
        "lang": "en",
        "referrer": "https://www.google.com/search?q=ceramic",
        "consent": "granted",
    }
    body.update(overrides)
    return body


def post_beacon(client: TestClient, body: dict[str, Any]) -> Any:
    return client.post(
        "/api/t",
        json=body,
        headers={
            "Origin": "http://testserver",
            "User-Agent": UA,
            "X-Forwarded-For": FULL_IP,
        },
    )


# ---------------------------------------------------------------------------
# Public config
# ---------------------------------------------------------------------------


def test_gtm_public_config_demo_returns_empty(
    client: TestClient, db_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    monkeypatch.delenv("DEMO_MODE", raising=False)

    response = check_json(client.get("/api/gtm/config"), 200)
    assert response.json() == {"ok": True, "container_id": ""}
    assert SECRET not in response.text


def test_gtm_public_config_returns_id_and_nothing_else(
    client: TestClient,
    db_env: None,
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(
        store,
        container=CONTAINER,
        server_url="https://gtm-server.example.com",
        measurement="G-ZZZ9999",
    )
    use_store(monkeypatch, store)

    response = check_json(client.get("/api/gtm/config"), 200)
    assert response.json() == {"ok": True, "container_id": CONTAINER}
    assert SECRET not in response.text
    assert "G-ZZZ9999" not in response.text
    assert "gtm-server.example.com" not in response.text


def test_gtm_public_config_db_error_fails_closed(
    client: TestClient,
    db_env: None,
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store)
    use_store(monkeypatch, store)

    async def explode(db: Any) -> dict[str, str]:
        raise RuntimeError("settings down")

    monkeypatch.setattr(index, "_gtm_fetch_settings", explode)
    response = check_json(client.get("/api/gtm/config"), 200)
    assert response.json() == {"ok": True, "container_id": ""}
    assert SECRET not in response.text


# ---------------------------------------------------------------------------
# Admin settings
# ---------------------------------------------------------------------------


def test_gtm_settings_get_requires_auth(
    client: TestClient, db_env: None, store: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_settings(store)
    calls = use_store(monkeypatch, store)

    response = check_admin(client.get("/api/admin/gtm/settings"), 401)
    assert response.json() == {"ok": False, "error": "unauthorized"}
    assert calls == []


def test_gtm_settings_put_without_origin_is_403(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store)
    before = copy.deepcopy(store["settings"])
    use_store(monkeypatch, store)

    response = check_admin(
        client.put(
            "/api/admin/gtm/settings",
            json={"container_id": "GTM-NEW1234", "server_url": "", "measurement_id": MEASUREMENT},
            headers=admin_headers,
        ),
        403,
    )
    assert response.json() == {"ok": False, "error": "forbidden"}
    assert store["settings"] == before


def test_gtm_settings_put_happy_path_upserts_and_trims_server_url(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, container="GTM-OLD1234", measurement="G-OLD12345")
    use_store(monkeypatch, store)

    response = check_admin(
        client.put(
            "/api/admin/gtm/settings",
            json={
                "container_id": "GTM-NEW1234",
                "server_url": "https://gtm.example.com///",
                "measurement_id": "G-NEW12345",
                "server_forward": True,
            },
            headers=auth_csrf_headers(admin_headers),
        ),
        200,
    )
    assert SECRET not in response.text
    assert response.json() == {
        "ok": True,
        "container_id": "GTM-NEW1234",
        "server_url": "https://gtm.example.com",
        "measurement_id": "G-NEW12345",
        "server_forward": True,
        "api_secret_set": True,
    }
    stored = {row["key"]: row["value"] for row in store["settings"]}
    assert stored == {
        "gtm_container_id": "GTM-NEW1234",
        "gtm_server_url": "https://gtm.example.com",
        "gtm_measurement_id": "G-NEW12345",
        "gtm_server_forward": "true",
    }

    # Insert path on an empty table, then GET reflects it.
    store["settings"] = []
    put = check_admin(
        client.put(
            "/api/admin/gtm/settings",
            json={
                "container_id": CONTAINER,
                "server_url": "",
                "measurement_id": MEASUREMENT,
                "server_forward": False,
            },
            headers=auth_csrf_headers(admin_headers),
        ),
        200,
    )
    assert put.json()["container_id"] == CONTAINER
    assert {row["key"] for row in store["settings"]} == {
        "gtm_container_id",
        "gtm_server_url",
        "gtm_measurement_id",
        "gtm_server_forward",
    }
    got = check_admin(client.get("/api/admin/gtm/settings", headers=admin_headers), 200)
    assert got.json()["measurement_id"] == MEASUREMENT
    assert got.json()["server_forward"] is False
    assert got.json()["api_secret_set"] is True
    assert SECRET not in got.text


@pytest.mark.parametrize(
    "field,value",
    [
        ("container_id", "gtm-ABC123"),
        ("container_id", "GTM-AB"),
        ("container_id", "GTM-ABC-123"),
        ("measurement_id", "G-AB1"),
        ("measurement_id", "X-ABC12345"),
        ("server_url", "http://gtm.example.com"),
        ("server_url", "https://gtm .example.com"),
        ("server_url", "https://" + "a" * 281),
        ("server_forward", "yes"),
        ("server_forward", 1),
    ],
)
def test_gtm_settings_put_invalid_values_are_400(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    field: str,
    value: str,
) -> None:
    seed_settings(store)
    before = copy.deepcopy(store["settings"])
    use_store(monkeypatch, store)
    payload = {"container_id": CONTAINER, "server_url": "", "measurement_id": MEASUREMENT}
    payload[field] = value

    response = check_admin(
        client.put(
            "/api/admin/gtm/settings",
            json=payload,
            headers=auth_csrf_headers(admin_headers),
        ),
        400,
    )
    assert response.json()["error"] == "validation"
    assert response.json()["fields"][field] == "invalid"
    assert store["settings"] == before


# ---------------------------------------------------------------------------
# GA4 payload builder
# ---------------------------------------------------------------------------


def test_gtm_ga4_payload_mapping_params_and_extra_flattening(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SITE_ORIGIN", raising=False)
    extra: dict[str, Any] = {"long": "x" * 150, "count": 3, "flag": True, "nested": {"a": 1}}
    for i in range(12):
        extra[f"k{i}"] = f"v{i}"
    row = {
        "event": "pageview",
        "visitor_id": "",
        "session_id": "sess-1",
        "ts": "2026-12-01T12:00:00Z",
        "path": "/pricing",
        "referrer_host": "google.com",
        "lang": "es",
        "country": "us",
        "region": "FL",
        "city": "Tampa",
        "device": "mobile",
        "os": "iOS",
        "browser": "Mobile Safari",
        "browser_version": "17.4",
        "utm_source": "news",
        "utm_medium": "",
        "utm_campaign": None,
        "extra": extra,
    }
    payload = index._gtm_ga4_payload(row)
    assert payload["client_id"] == "anon-sess-1"
    event = payload["events"][0]
    assert event["name"] == "page_view"
    params = event["params"]
    assert params["session_id"] == "sess-1"
    assert params["page_location"] == "/pricing"
    assert params["page_referrer"] == "google.com"
    assert params["language"] == "es"
    assert params["engagement_time_msec"] == 1
    assert params["source"] == "news"
    assert "medium" not in params
    assert "campaign" not in params
    assert params["long"] == "x" * 100
    assert params["count"] == 3
    assert params["flag"] is True
    assert "nested" not in params
    # At most 10 scalar extras: long/count/flag + k0..k6, and no more.
    assert "k0" in params and "k6" in params
    assert "k7" not in params and "k11" not in params

    assert payload["user_location"] == {
        "country_id": "US",
        "region_id": "US-FL",
        "city": "Tampa",
    }
    assert payload["device"] == {
        "category": "mobile",
        "language": "es",
        "operating_system": "iOS",
        "browser": "Mobile Safari",
        "browser_version": "17.4",
    }
    assert payload["timestamp_micros"] == int(
        datetime(2026, 12, 1, 12, tzinfo=timezone.utc).timestamp() * 1_000_000
    )
    assert "ip_override" not in payload
    assert "user_agent" not in json.dumps(payload)


@pytest.mark.parametrize(
    "country,region,expected",
    [
        ("us", "FL", {"country_id": "US", "region_id": "US-FL"}),
        ("USA", "Florida", {"country_id": "US"}),
        ("us", "", {"country_id": "US"}),
        ("", "FL", {}),
    ],
)
def test_gtm_ga4_payload_region_rules(country: str, region: str, expected: dict[str, str]) -> None:
    payload = index._gtm_ga4_payload(
        {"event": "pageview", "path": "/", "country": country, "region": region}
    )
    if expected:
        assert payload["user_location"] == expected
    else:
        assert "user_location" not in payload


def test_gtm_ga4_payload_page_location_uses_site_origin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SITE_ORIGIN", "https://shop.example.com/")
    payload = index._gtm_ga4_payload(
        {"event": "click_call", "visitor_id": VISITOR_ID, "session_id": SESSION_ID, "path": "/x"}
    )
    assert payload["events"][0]["name"] == "click_call"
    assert payload["events"][0]["params"]["page_location"] == "https://shop.example.com/x"
    assert payload["client_id"] == VISITOR_ID


# ---------------------------------------------------------------------------
# Forwarding through POST /api/t
# ---------------------------------------------------------------------------


def test_gtm_forward_direct_ga4_after_beacon_stores_event(
    client: TestClient,
    db_env: None,
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, server_url="", measurement=MEASUREMENT)
    use_store(monkeypatch, store)
    captured = install_fake_httpx(monkeypatch, outcome=200)

    response = check_no_content(
        post_beacon(
            client,
            analytics_body(
                referrer="https://www.google.com/search?utm_source=news&utm_medium=email&utm_campaign=spring",
                extra={"vehicle": "suv", "count": 3, "flag": True},
            ),
        )
    )
    assert SECRET not in response.text
    assert len(store["analytics_rows"]) == 1

    assert captured["timeout"] == 1.5
    assert len(captured["calls"]) == 1
    call = captured["calls"][0]
    assert call["url"] == (
        "https://www.google-analytics.com/mp/collect?"
        f"measurement_id={MEASUREMENT}&api_secret={SECRET}"
    )
    payload = call["json"]
    assert payload["client_id"] == VISITOR_ID
    event = payload["events"][0]
    assert event["name"] == "page_view"
    params = event["params"]
    assert params["session_id"] == SESSION_ID
    assert params["page_location"] == "/pricing"
    assert params["page_referrer"] == "www.google.com"
    assert params["language"] == "en"
    assert params["engagement_time_msec"] == 1
    assert params["source"] == "news"
    assert params["medium"] == "email"
    assert params["campaign"] == "spring"
    assert params["vehicle"] == "suv"
    assert params["count"] == 3
    assert params["flag"] is True
    assert payload["device"]["category"] == "desktop"
    assert payload["device"]["language"] == "en"
    assert payload["device"]["operating_system"] == "Windows"
    assert payload["device"]["browser"] == "Chrome"
    assert payload["device"]["browser_version"].startswith("124")
    assert isinstance(payload["timestamp_micros"], int) and payload["timestamp_micros"] > 0
    assert "ip_override" not in payload
    serialized = json.dumps(payload)
    assert FULL_IP not in serialized
    assert UA not in serialized
    assert SECRET not in serialized


def test_gtm_forward_uses_server_container_url(
    client: TestClient,
    db_env: None,
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, server_url="https://gtm-server.example.com/", measurement=MEASUREMENT)
    use_store(monkeypatch, store)
    captured = install_fake_httpx(monkeypatch, outcome=200)

    check_no_content(post_beacon(client, analytics_body()))
    assert len(captured["calls"]) == 1
    url = captured["calls"][0]["url"]
    parsed = urllib.parse.urlparse(url)
    assert url.startswith("https://gtm-server.example.com/g/collect?")
    assert parsed.path == "/g/collect"
    query = urllib.parse.parse_qs(parsed.query)
    assert query["measurement_id"] == [MEASUREMENT]
    assert query["api_secret"] == [SECRET]


def test_gtm_forward_exception_still_returns_204_and_never_logs_secret(
    client: TestClient,
    db_env: None,
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    seed_settings(store, measurement=MEASUREMENT)
    use_store(monkeypatch, store)
    captured = install_fake_httpx(monkeypatch, outcome=RuntimeError(f"boom {SECRET}"))

    with caplog.at_level(logging.WARNING, logger="gulf_standard"):
        response = check_no_content(post_beacon(client, analytics_body()))
    assert SECRET not in response.text
    assert SECRET not in caplog.text
    assert len(captured["calls"]) == 1
    assert len(store["analytics_rows"]) == 1


def test_gtm_no_forward_without_measurement_or_secret(
    client: TestClient,
    db_env: None,
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, measurement="")
    use_store(monkeypatch, store)
    captured = install_fake_httpx(monkeypatch, outcome=200)

    check_no_content(post_beacon(client, analytics_body()))
    assert captured["calls"] == []

    seed_settings(store, measurement=MEASUREMENT)
    monkeypatch.delenv("GTM_API_SECRET", raising=False)
    check_no_content(post_beacon(client, analytics_body()))
    assert captured["calls"] == []
    assert len(store["analytics_rows"]) == 2


def test_gtm_no_forward_when_server_forward_off_or_unset(
    client: TestClient,
    db_env: None,
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, measurement=MEASUREMENT, server_forward="false")
    use_store(monkeypatch, store)
    captured = install_fake_httpx(monkeypatch, outcome=200)

    check_no_content(post_beacon(client, analytics_body()))
    assert captured["calls"] == []
    assert len(store["analytics_rows"]) == 1

    # Absent key means off too (default), not just an explicit false.
    store["settings"] = [
        row for row in store["settings"] if row["key"] != "gtm_server_forward"
    ]
    check_no_content(post_beacon(client, analytics_body()))
    assert captured["calls"] == []
    assert len(store["analytics_rows"]) == 2


def test_gtm_no_forward_when_consent_not_granted_or_demo(
    client: TestClient,
    db_env: None,
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, measurement=MEASUREMENT)
    use_store(monkeypatch, store)
    captured = install_fake_httpx(monkeypatch, outcome=200)

    check_no_content(post_beacon(client, analytics_body(consent="denied")))
    assert captured["calls"] == []
    assert store["analytics_rows"] == []

    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    monkeypatch.delenv("DEMO_MODE", raising=False)
    check_no_content(post_beacon(client, analytics_body()))
    assert captured["calls"] == []
    assert store["analytics_rows"] == []


# ---------------------------------------------------------------------------
# Admin test send
# ---------------------------------------------------------------------------


def test_gtm_admin_test_send_server_transport(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, server_url="https://gtm-server.example.com", measurement=MEASUREMENT)
    calls = use_store(monkeypatch, store)
    captured = install_fake_httpx(monkeypatch, outcome=200)

    response = check_admin(
        client.post(
            "/api/admin/gtm/test", json={}, headers=auth_csrf_headers(admin_headers)
        ),
        200,
    )
    assert SECRET not in response.text
    assert response.json() == {"ok": True, "transport": "server", "status": 200}
    assert len(captured["calls"]) == 1
    assert captured["calls"][0]["url"].startswith("https://gtm-server.example.com/g/collect?")
    payload = captured["calls"][0]["json"]
    assert payload["events"][0]["name"] == "test_event"
    uuid.UUID(payload["client_id"])  # generated client_id parses as a UUID
    assert payload["events"][0]["params"]["page_location"] == "http://testserver/"
    # The test send writes no analytics (or any) rows.
    assert calls_of(calls, "insert") == []
    assert store["analytics_rows"] == []


def test_gtm_admin_test_send_direct_transport_and_failure(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, server_url="", measurement=MEASUREMENT)
    use_store(monkeypatch, store)
    captured = install_fake_httpx(monkeypatch, outcome=200)

    ok = check_admin(
        client.post(
            "/api/admin/gtm/test", json={}, headers=auth_csrf_headers(admin_headers)
        ),
        200,
    )
    assert ok.json() == {"ok": True, "transport": "direct", "status": 200}
    assert captured["calls"][0]["url"].startswith(
        "https://www.google-analytics.com/mp/collect?"
    )

    install_fake_httpx(monkeypatch, outcome=500)
    failed = check_admin(
        client.post(
            "/api/admin/gtm/test", json={}, headers=auth_csrf_headers(admin_headers)
        ),
        502,
    )
    assert failed.json() == {"ok": False, "error": "forward_failed"}
    assert SECRET not in failed.text


def test_gtm_admin_test_send_requires_config_and_auth(
    client: TestClient,
    admin_headers: dict[str, str],
    store: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_settings(store, measurement=MEASUREMENT)
    use_store(monkeypatch, store)
    captured = install_fake_httpx(monkeypatch, outcome=200)

    monkeypatch.delenv("GTM_API_SECRET", raising=False)
    response = check_admin(
        client.post(
            "/api/admin/gtm/test", json={}, headers=auth_csrf_headers(admin_headers)
        ),
        502,
    )
    assert response.json() == {"ok": False, "error": "not_configured"}
    assert captured["calls"] == []

    monkeypatch.setenv("GTM_API_SECRET", SECRET)
    unauthenticated = check_admin(
        client.post("/api/admin/gtm/test", json={}, headers=csrf_headers()), 401
    )
    assert unauthenticated.json() == {"ok": False, "error": "unauthorized"}
    assert captured["calls"] == []
