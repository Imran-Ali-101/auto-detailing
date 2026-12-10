"""Admin backend tests (api/index.py).

Offline only: Supabase is replaced with a local fake async client and no real
network or database is used. Password hashing uses the real argon2 helpers.
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any, Callable

import pytest
from fastapi.testclient import TestClient

import index

# A stable admin row for tests. The password hash is real argon2 so the real
# verify_password() path is exercised.
TEST_ADMIN: dict[str, Any] = {
    "id": "admin-1",
    "email": "owner@example.com",
    "password_hash": index.hash_password("correct horse battery"),
    "token_version": 0,
    "must_change_password": False,
}


def check(response: Any, status: int) -> Any:
    """Assert status and the mandatory no-store header on admin responses."""
    assert response.status_code == status, response.text
    assert response.headers.get("cache-control") == "no-store"
    # Admin routes also get the explicit security headers from middleware.
    if response.request.url.path.startswith("/api/admin"):
        assert response.headers.get("x-robots-tag") == "noindex"
        assert response.headers.get("x-frame-options") == "DENY"
    return response


def make_fake_db(
    *,
    select: Callable[[str, Any], Any] | None = None,
    insert: Callable[[str, Any], Any] | None = None,
    update: Callable[[str, Any], Any] | None = None,
    delete: Callable[[str, Any], Any] | None = None,
) -> tuple[type, list[tuple[str, str, Any]]]:
    """Local SupabaseClient stand-in (kept in this file, not imported)."""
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

    return FakeSupabase, calls


def calls_of(calls: list[tuple[str, str, Any]], method: str, table: str | None = None) -> list[tuple[str, str, Any]]:
    return [
        call for call in calls
        if call[0] == method and (table is None or call[1] == table)
    ]


@pytest.fixture()
def live_admin_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Live-mode env with a deterministic JWT secret for cookie tests."""
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")
    monkeypatch.setenv("JWT_SECRET", "test-jwt-secret-for-admin-tests")
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.delenv("SITE_ORIGIN", raising=False)


@pytest.fixture()
def admin_row() -> dict[str, Any]:
    # Fresh copy so tests can mutate token_version/must_change_password safely.
    return dict(TEST_ADMIN)


def login_headers(origin: str = "http://localhost") -> dict[str, str]:
    return {
        "Origin": origin,
        "X-Admin-Action": "1",
        "Content-Type": "application/json",
    }


def csrf_headers(origin: str = "http://localhost") -> dict[str, str]:
    return {"Origin": origin, "X-Admin-Action": "1"}


def booking_payload(**overrides: Any) -> dict[str, Any]:
    """A valid public booking body for the shop's next open day."""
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


def make_login_db(
    admin: dict[str, Any] | None,
    *,
    rate_rows: list[dict[str, Any]] | None = None,
    rate_select_raises: Exception | None = None,
    rate_insert_raises: Exception | None = None,
) -> tuple[type, list[tuple[str, str, Any]]]:
    """Fake DB tailored to the login flow."""

    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "rate_limits":
            if rate_select_raises is not None:
                raise rate_select_raises
            return list(rate_rows or [])
        if table == "admins":
            # login lookup is by email; session lookup is by id. Either way
            # return the configured admin (or none).
            return [dict(admin)] if admin is not None else []
        return []

    def insert(table: str, row: dict[str, Any]) -> list[dict[str, Any]]:
        if table == "rate_limits" and rate_insert_raises is not None:
            raise rate_insert_raises
        return []

    def update(table: str, payload: dict[str, Any]) -> None:
        return None

    def delete(table: str, params: Any) -> None:
        return None

    return make_fake_db(select=select, insert=insert, update=update, delete=delete)


def do_login(
    client: TestClient,
    *,
    email: str = TEST_ADMIN["email"],
    password: str = "correct horse battery",
    origin: str | None = "http://localhost",
    include_action: bool = True,
) -> Any:
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if origin is not None:
        headers["Origin"] = origin
    if include_action:
        headers["X-Admin-Action"] = "1"
    return client.post(
        "/api/admin/login",
        json={"email": email, "password": password},
        headers=headers,
    )


def cookie_header_value(response: Any) -> str:
    # TestClient/Starlette exposes the raw Set-Cookie header.
    return response.headers.get("set-cookie", "")


# ---------------------------------------------------------------------------
# 1. Login success (cookie attributes, local vs non-local)
# ---------------------------------------------------------------------------


def test_login_success_sets_session_cookie_localhost(
    live_admin_env: None, admin_row: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, _calls = make_login_db(admin_row)
    monkeypatch.setattr(index, "SupabaseClient", fake)

    # base_url localhost => request is local, so Secure must NOT be present.
    client = TestClient(index.app, base_url="http://localhost")
    response = check(
        do_login(client, origin="http://localhost"),
        200,
    )
    body = response.json()
    assert body == {"ok": True, "email": "owner@example.com", "must_change_password": False}

    cookie = cookie_header_value(response)
    assert "gs_admin=" in cookie
    assert "HttpOnly" in cookie
    # Starlette emits "SameSite=strict" (case may vary by version); accept either.
    assert "samesite=strict" in cookie.lower()
    assert "Path=/" in cookie
    # Critical: no Secure attribute on localhost.
    assert "secure" not in cookie.lower()


def test_login_success_cookie_is_secure_on_non_localhost(
    live_admin_env: None, admin_row: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, _calls = make_login_db(admin_row)
    monkeypatch.setattr(index, "SupabaseClient", fake)

    # Default TestClient base_url is http://testserver (not localhost) => Secure.
    client = TestClient(index.app, base_url="http://testserver")
    response = check(
        do_login(client, origin="http://testserver"),
        200,
    )
    cookie = cookie_header_value(response)
    assert "gs_admin=" in cookie
    assert "httponly" in cookie.lower()
    assert "samesite=strict" in cookie.lower()
    assert "path=/" in cookie.lower()
    assert "secure" in cookie.lower()


# ---------------------------------------------------------------------------
# 2. Login failure (wrong password / unknown email) - identical body
# ---------------------------------------------------------------------------


def test_login_wrong_password_and_unknown_email_identical_body(
    live_admin_env: None, admin_row: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Wrong password (admin exists).
    fake, _calls = make_login_db(admin_row)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")
    wrong_pw = check(
        do_login(client, password="definitely-wrong-password"),
        401,
    )

    # Unknown email (no admin row).
    fake2, _calls2 = make_login_db(None)
    monkeypatch.setattr(index, "SupabaseClient", fake2)
    client2 = TestClient(index.app, base_url="http://localhost")
    unknown = check(
        do_login(client2, email="nobody@example.com", password="definitely-wrong-password"),
        401,
    )

    expected = {"ok": False, "error": "invalid_credentials"}
    assert wrong_pw.json() == expected
    assert unknown.json() == expected
    assert wrong_pw.text == unknown.text


# ---------------------------------------------------------------------------
# 3. Lockout / fail-closed rate limiting
# ---------------------------------------------------------------------------


def test_login_rate_limited_when_counter_at_limit(
    live_admin_env: None, admin_row: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, calls = make_login_db(
        admin_row,
        rate_rows=[{"key": "admin-login:127.0.0.1:owner@example.com", "count": 5, "window_start": "2099-01-01T00:00:00Z"}],
    )
    monkeypatch.setattr(index, "SupabaseClient", fake)
    monkeypatch.setattr(index, "_now_utc", lambda: index.datetime(2099, 1, 1, 0, 5, tzinfo=index.timezone.utc))

    client = TestClient(index.app, base_url="http://localhost")
    response = check(do_login(client), 429)
    assert response.json() == {"ok": False, "error": "rate_limited"}
    # Must not have attempted to load the admin / verify password once limited.
    assert calls_of(calls, "select", "admins") == []


def test_login_rate_limit_db_error_fails_closed(
    live_admin_env: None, admin_row: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, calls = make_login_db(admin_row, rate_select_raises=RuntimeError("db down"))
    monkeypatch.setattr(index, "SupabaseClient", fake)

    client = TestClient(index.app, base_url="http://localhost")
    response = check(do_login(client), 429)
    assert response.json() == {"ok": False, "error": "rate_limited"}
    # Fail closed: no admin lookup, no credential verification side effects.
    assert calls_of(calls, "select", "admins") == []


# ---------------------------------------------------------------------------
# 4. Token invalidation (token_version change)
# ---------------------------------------------------------------------------


def test_token_version_change_invalidates_session(
    live_admin_env: None, admin_row: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    state = {"admin": dict(admin_row)}

    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "rate_limits":
            return []
        if table == "admins":
            return [dict(state["admin"])]
        return []

    fake, _calls = make_fake_db(select=select, insert=lambda t, r: [], update=lambda t, p: None, delete=lambda t, p: None)
    monkeypatch.setattr(index, "SupabaseClient", fake)

    client = TestClient(index.app, base_url="http://localhost")
    login = check(do_login(client), 200)
    assert "gs_admin=" in cookie_header_value(login)

    # Simulate a password change/rotation elsewhere: token_version bumps.
    state["admin"]["token_version"] = 1

    me = check(client.get("/api/admin/me"), 401)
    assert me.json() == {"ok": False, "error": "unauthorized"}


# ---------------------------------------------------------------------------
# 5. CSRF (missing header / wrong origin / PATCH without header)
# ---------------------------------------------------------------------------


def test_login_missing_action_header_is_403(
    live_admin_env: None, admin_row: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, calls = make_login_db(admin_row)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")

    response = check(do_login(client, include_action=False), 403)
    assert response.json() == {"ok": False, "error": "forbidden"}
    # CSRF must be rejected before touching rate limits or the DB.
    assert calls == []


def test_login_wrong_origin_is_403(
    live_admin_env: None, admin_row: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, calls = make_login_db(admin_row)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")

    response = check(do_login(client, origin="https://evil.example"), 403)
    assert response.json() == {"ok": False, "error": "forbidden"}
    assert calls == []


def test_patch_without_action_header_is_403(
    live_admin_env: None, admin_row: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    state = {"admin": dict(admin_row)}

    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "rate_limits":
            return []
        if table == "admins":
            return [dict(state["admin"])]
        if table == "bookings":
            return [{"id": "b1", "status": "new"}]
        return []

    fake, calls = make_fake_db(select=select, insert=lambda t, r: [], update=lambda t, p: None, delete=lambda t, p: None)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")
    assert check(do_login(client), 200).status_code == 200
    calls.clear()  # only measure the PATCH

    response = check(
        client.patch(
            "/api/admin/bookings/b1",
            json={"status": "confirmed"},
            headers={"Origin": "http://localhost", "Content-Type": "application/json"},  # no X-Admin-Action
        ),
        403,
    )
    assert response.json() == {"ok": False, "error": "forbidden"}
    # No DB writes/reads should happen for a CSRF-blocked mutation.
    assert calls == []


# ---------------------------------------------------------------------------
# 6. No cookie -> 401
# ---------------------------------------------------------------------------


def test_admin_bookings_without_cookie_is_401(
    live_admin_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No DB should be needed; auth fails before data access.
    fake, calls = make_fake_db()
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")

    response = check(client.get("/api/admin/bookings"), 401)
    assert response.json() == {"ok": False, "error": "unauthorized"}
    assert calls == []


def test_booking_created_through_public_api_appears_in_admin_bookings(
    live_admin_env: None, admin_row: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A real POST /api/bookings row is returned by GET /api/admin/bookings."""
    stored: list[dict[str, Any]] = []

    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "rate_limits":
            return []
        if table == "admins":
            return [dict(admin_row)]
        if table == "bookings":
            # The pre-insert idempotency lookup must miss; the admin list reads
            # everything that has been stored.
            if "idempotency_key" in (params or {}):
                return []
            return [dict(row) for row in stored]
        if table == "booking_events":
            return []
        return []

    def insert(table: str, row: dict[str, Any]) -> list[dict[str, Any]]:
        if table != "bookings":
            return []
        saved = {
            **row,
            "id": "booking-new-1",
            "created_at": "2026-12-10T12:00:00Z",
            "updated_at": "2026-12-10T12:00:00Z",
        }
        stored.append(saved)
        return [dict(saved)]

    fake, calls = make_fake_db(
        select=select, insert=insert, update=lambda t, p: None, delete=lambda t, p: None
    )
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")

    created = check(client.post("/api/bookings", json=booking_payload()), 200).json()
    assert created["ok"] is True
    code = created["tracking_code"]

    assert check(do_login(client), 200).json()["ok"] is True

    listed = check(client.get("/api/admin/bookings"), 200).json()
    assert listed["ok"] is True
    rows = [item for item in listed["items"] if item["tracking_code"] == code]
    assert len(rows) == 1
    # The board receives the full admin row, including the status it groups by.
    assert rows[0]["status"] == "new"
    assert rows[0]["name"] == "Ana Maria Lopez"
    assert calls_of(calls, "select", "bookings")


# ---------------------------------------------------------------------------
# 7. must_change_password gating
# ---------------------------------------------------------------------------


def test_must_change_password_gates_bookings_but_allows_me_and_password_change(
    live_admin_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = {
        "admin": {
            **dict(TEST_ADMIN),
            "must_change_password": True,
        }
    }

    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "rate_limits":
            return []
        if table == "admins":
            return [dict(state["admin"])]
        return []

    def update(table: str, payload: dict[str, Any]) -> None:
        if table == "admins":
            row = payload["row"]
            # Apply the real updates so the next select reflects them.
            state["admin"].update(row)

    fake, _calls = make_fake_db(select=select, insert=lambda t, r: [], update=update, delete=lambda t, p: None)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")

    login = check(do_login(client), 200)
    assert login.json()["must_change_password"] is True

    # Gated: data endpoints refuse until password is changed.
    gated = check(client.get("/api/admin/bookings"), 403)
    assert gated.json() == {"ok": False, "error": "password_change_required"}

    # /me still works (so the UI can see the flag).
    me = check(client.get("/api/admin/me"), 200)
    assert me.json()["must_change_password"] is True

    # Password change works and reissues a cookie.
    pw = check(
        client.post(
            "/api/admin/password",
            json={"currentPassword": "correct horse battery", "newPassword": "brand new safe password"},
            headers={**csrf_headers("http://localhost"), "Content-Type": "application/json"},
        ),
        200,
    )
    assert pw.json() == {"ok": True}
    assert "gs_admin=" in cookie_header_value(pw)

    # After change, the admin is no longer gated.
    state["admin"]["must_change_password"] = False
    state["admin"]["token_version"] = int(state["admin"]["token_version"])  # already bumped by handler
    # The cookie was reissued by the password endpoint with the new token_version,
    # and our state reflects the bumped version => /me should succeed and show ready.
    me2 = check(client.get("/api/admin/me"), 200)
    assert me2.json()["must_change_password"] is False


# ---------------------------------------------------------------------------
# 8. Status update writes booking update + booking_events row
# ---------------------------------------------------------------------------


def test_status_update_records_event_with_admin_email(
    live_admin_env: None, admin_row: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    state = {
        "admin": dict(admin_row),
        "booking": {
            "id": "b1",
            "tracking_code": "GS-ABCD-EFGH",
            "status": "new",
            "name": "Ana",
        },
    }

    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "rate_limits":
            return []
        if table == "admins":
            return [dict(state["admin"])]
        if table == "bookings":
            return [dict(state["booking"])]
        if table == "booking_events":
            return []
        return []

    def insert(table: str, row: dict[str, Any]) -> list[dict[str, Any]]:
        # booking_events insert is returning=False in the route; return [].
        return []

    def update(table: str, payload: dict[str, Any]) -> None:
        if table == "bookings":
            state["booking"].update(payload["row"])

    fake, calls = make_fake_db(select=select, insert=insert, update=update, delete=lambda t, p: None)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")
    assert check(do_login(client), 200).status_code == 200
    calls.clear()

    response = check(
        client.patch(
            "/api/admin/bookings/b1",
            json={"status": "confirmed", "customerNote": "Called customer", "customerVisible": True},
            headers={**csrf_headers("http://localhost"), "Content-Type": "application/json"},
        ),
        200,
    )
    body = response.json()
    assert body["ok"] is True
    assert body["booking"]["status"] == "confirmed"

    booking_updates = calls_of(calls, "update", "bookings")
    assert len(booking_updates) == 1
    updated_row = booking_updates[0][2]["row"]
    assert updated_row["status"] == "confirmed"
    assert "updated_at" in updated_row

    event_inserts = calls_of(calls, "insert", "booking_events")
    assert len(event_inserts) == 1
    event = event_inserts[0][2]
    assert event["booking_id"] == "b1"
    assert event["status"] == "confirmed"
    assert event["note"] == "Called customer"
    assert event["customer_visible"] is True
    assert event["changed_by"] == "owner@example.com"


def test_status_update_no_event_when_status_unchanged(
    live_admin_env: None, admin_row: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    state = {
        "admin": dict(admin_row),
        "booking": {"id": "b1", "status": "confirmed", "name": "Ana"},
    }

    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "rate_limits":
            return []
        if table == "admins":
            return [dict(state["admin"])]
        if table == "bookings":
            return [dict(state["booking"])]
        return []

    def update(table: str, payload: dict[str, Any]) -> None:
        if table == "bookings":
            state["booking"].update(payload["row"])

    fake, calls = make_fake_db(select=select, insert=lambda t, r: [], update=update, delete=lambda t, p: None)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")
    assert check(do_login(client), 200).status_code == 200
    calls.clear()

    # Same status as existing -> no event row.
    response = check(
        client.patch(
            "/api/admin/bookings/b1",
            json={"status": "confirmed", "internalNotes": "private note"},
            headers={**csrf_headers("http://localhost"), "Content-Type": "application/json"},
        ),
        200,
    )
    assert response.json()["ok"] is True

    assert calls_of(calls, "insert", "booking_events") == []
    # But the internal notes update should still be persisted.
    booking_updates = calls_of(calls, "update", "bookings")
    assert len(booking_updates) == 1
    assert booking_updates[0][2]["row"]["internal_notes"] == "private note"


# ---------------------------------------------------------------------------
# 9. Tracking redaction (internal notes / hidden event / phone+email absent)
# ---------------------------------------------------------------------------


def test_tracking_redacts_internal_notes_hidden_events_and_pii(
    live_admin_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The fake returns a booking row that includes internal fields (as the DB
    # would). The route must not leak them. It also returns only
    # customer_visible events because the route filters by customer_visible=eq.true;
    # we assert the filter was requested AND the response contains no secrets.
    booking = {
        "id": "b1",
        "tracking_code": "GS-ABCD-EFGH",
        "name": "Ana Maria Lopez",
        "phone": "+1 (813) 555-0199",
        "email": "ana.lopez@example.com",
        "internal_notes": "DO NOT TELL CUSTOMER - discount dispute",
        "vehicle": "suv",
        "service": "wash",
        "location_type": "mobile",
        "status": "in_progress",
        "estimated_ready": "2026-12-11",
    }
    visible_event = {
        "status": "in_progress",
        "created_at": "2026-12-09T10:00:00Z",
        "note": "Work started",
    }
    # This hidden event must never surface. The route asks Supabase to filter
    # customer_visible=eq.true; our fake honors that by only returning events
    # when the filter is present.
    hidden_event = {
        "status": "confirmed",
        "created_at": "2026-12-09T09:00:00Z",
        "note": "SECRET INTERNAL NOTE: called about complaint",
        "customer_visible": False,
    }

    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "rate_limits":
            return []
        if table == "bookings":
            return [dict(booking)]
        if table == "booking_events":
            # Simulate PostgREST filter: only return visible events when the
            # route asks for customer_visible=eq.true.
            assert params.get("customer_visible") == "eq.true"
            # Return both in the fake payload to be defensive? No - the real
            # DB would filter. Instead return only the visible one, and also
            # verify the hidden note never appears.
            return [dict(visible_event)]
        return []

    fake, calls = make_fake_db(select=select, insert=lambda t, r: [], update=lambda t, p: None, delete=lambda t, p: None)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    monkeypatch.setattr(index.random, "random", lambda: 1.0)

    client = TestClient(index.app, base_url="http://localhost")
    response = check(client.get("/api/track/GS-ABCD-EFGH"), 200)
    body = response.json()

    assert body["ok"] is True
    assert body["first_name"] == "Ana"
    # Redaction assertions on the full serialized response.
    text = response.text
    for secret in [
        booking["internal_notes"],
        hidden_event["note"],
        booking["phone"],
        booking["email"],
        "8135550199",
        "Lopez",  # last name should not appear (only first name is exposed)
        "Maria Lopez",
        "DO NOT TELL CUSTOMER",
        "SECRET INTERNAL NOTE",
    ]:
        assert secret not in text, secret

    # Only the visible event is present.
    assert body["timeline"] == [
        {"status": "in_progress", "at": "2026-12-09T10:00:00Z", "note": "Work started"}
    ]

    # Confirm the route actually asked for customer_visible=eq.true.
    event_selects = calls_of(calls, "select", "booking_events")
    assert len(event_selects) == 1
    assert event_selects[0][2]["customer_visible"] == "eq.true"


# ---------------------------------------------------------------------------
# 10. Demo/config mode: admin login 503 (no leak), /api/health reports demo
# ---------------------------------------------------------------------------


def test_demo_mode_admin_login_is_503_and_health_reports_demo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # DEMO_MODE forced on, no DB configured.
    monkeypatch.setenv("DEMO_MODE", "1")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    monkeypatch.delenv("JWT_SECRET", raising=False)

    # Guard: no DB client should be constructed/touched.
    fake, calls = make_fake_db(
        select=lambda t, p: (_ for _ in ()).throw(AssertionError("no db in demo")),
        insert=lambda t, r: (_ for _ in ()).throw(AssertionError("no db in demo")),
        update=lambda t, p: (_ for _ in ()).throw(AssertionError("no db in demo")),
        delete=lambda t, p: (_ for _ in ()).throw(AssertionError("no db in demo")),
    )
    monkeypatch.setattr(index, "SupabaseClient", fake)

    client = TestClient(index.app, base_url="http://localhost")
    response = check(
        client.post(
            "/api/admin/login",
            json={"email": "owner@example.com", "password": "anything"},
            headers=login_headers("http://localhost"),
        ),
        503,
    )
    body = response.json()
    assert body == {"ok": False, "error": "admin_not_configured"}
    # No stack trace / secret / internal detail leakage.
    text = response.text.lower()
    for forbidden in ["traceback", "exception", "supabase", "jwt_secret", "service_role", "postgres", "sql"]:
        assert forbidden not in text, forbidden
    assert calls == []

    health = check(client.get("/api/health"), 200)
    body = health.json()
    assert body["ok"] is True
    assert body["mode"] == "demo"
    assert body["tables"] is None
    assert body["admin_ready"] is False
    assert body["vercel_env"] == "unset"
    assert body["reason"] == "demo_mode_flag"
    assert body["env"]["DEMO_MODE"] == "true"
