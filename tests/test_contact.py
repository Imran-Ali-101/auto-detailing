"""Contact form backend tests (api/index.py + supabase/schema.sql).

Offline only: Supabase is replaced with a local fake async client and no real
network or database is used. Password hashing uses the real argon2 helpers.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

import pytest
from fastapi.testclient import TestClient

import index

MESSAGE_ID = "11111111-1111-4111-8111-111111111111"
UNKNOWN_ID = "22222222-2222-4222-8222-222222222222"

TEST_ADMIN: dict[str, Any] = {
    "id": "admin-1",
    "email": "owner@example.com",
    "password_hash": index.hash_password("correct horse battery"),
    "token_version": 0,
    "must_change_password": False,
}


def check(response: Any, status: int) -> Any:
    """Assert status and the mandatory no-store header on every response."""
    assert response.status_code == status, response.text
    assert response.headers.get("cache-control") == "no-store"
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


def calls_of(
    calls: list[tuple[str, str, Any]], method: str, table: str | None = None
) -> list[tuple[str, str, Any]]:
    return [
        call for call in calls
        if call[0] == method and (table is None or call[1] == table)
    ]


@pytest.fixture()
def live_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Live-mode env with a deterministic JWT secret for admin cookie tests."""
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")
    monkeypatch.setenv("JWT_SECRET", "test-jwt-secret-for-contact-tests")
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.delenv("SITE_ORIGIN", raising=False)


def login_headers(origin: str = "http://localhost") -> dict[str, str]:
    return {
        "Origin": origin,
        "X-Admin-Action": "1",
        "Content-Type": "application/json",
    }


def csrf_headers(origin: str = "http://localhost") -> dict[str, str]:
    return {"Origin": origin, "X-Admin-Action": "1"}


def do_login(client: TestClient) -> Any:
    return client.post(
        "/api/admin/login",
        json={"email": TEST_ADMIN["email"], "password": "correct horse battery"},
        headers=login_headers(),
    )


def contact_payload(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": "Ana Maria Lopez",
        "message": "Do you offer interior detailing on weekends?",
        "lang": "en",
    }
    body.update(overrides)
    return body


def recent_window_start() -> str:
    return index._iso_timestamp(datetime.now(timezone.utc))


# ---------------------------------------------------------------------------
# 1. Public POST /api/contact — request parsing
# ---------------------------------------------------------------------------


def test_contact_wrong_content_type_is_415(
    live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, calls = make_fake_db()
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")

    response = check(
        client.post(
            "/api/contact",
            content=b"{}",
            headers={"Content-Type": "text/plain; charset=utf-8"},
        ),
        415,
    )
    assert response.json() == {"ok": False, "error": "content_type"}
    assert calls == []


def test_contact_invalid_json_is_400(
    live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, calls = make_fake_db()
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")

    response = check(
        client.post(
            "/api/contact",
            content=b'{"name": "Ana" ',
            headers={"Content-Type": "application/json"},
        ),
        400,
    )
    assert response.json() == {
        "ok": False,
        "error": "validation",
        "fields": {"body": "invalid"},
    }
    assert calls == []


def test_contact_honeypot_returns_ok_and_writes_nothing(
    live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, calls = make_fake_db()
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")

    response = check(
        client.post("/api/contact", json=contact_payload(website="http://spam.example")),
        200,
    )
    assert response.json() == {"ok": True}
    assert calls == []


def test_contact_name_required_and_message_too_short(
    live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, calls = make_fake_db()
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")

    missing_name = check(
        client.post("/api/contact", json=contact_payload(name="   ")), 400
    )
    assert missing_name.json()["fields"] == {"name": "required"}

    short_message = check(
        client.post("/api/contact", json=contact_payload(message="hi")), 400
    )
    assert short_message.json()["fields"] == {"message": "too_short"}

    assert calls == []


# ---------------------------------------------------------------------------
# 2. Public POST /api/contact — live and demo modes
# ---------------------------------------------------------------------------


def test_contact_valid_live_inserts_row(
    live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored: list[dict[str, Any]] = []

    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "rate_limits":
            return []
        return []

    def insert(table: str, row: dict[str, Any]) -> list[dict[str, Any]]:
        if table != "contact_messages":
            return []
        saved = {**row, "id": MESSAGE_ID, "status": "new"}
        stored.append(saved)
        return [dict(saved)]

    fake, calls = make_fake_db(select=select, insert=insert)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    monkeypatch.setattr(index.random, "random", lambda: 1.0)
    client = TestClient(index.app, base_url="http://localhost")

    response = check(client.post("/api/contact", json=contact_payload()), 200)
    assert response.json() == {"ok": True}
    assert len(stored) == 1
    assert stored[0]["name"] == "Ana Maria Lopez"
    assert stored[0]["message"] == "Do you offer interior detailing on weekends?"
    assert stored[0]["lang"] == "en"
    # Privacy: only name/message/lang plus the optional customer-provided
    # WhatsApp number is written.
    assert set(stored[0]) == {"name", "message", "lang", "whatsapp", "id", "status"}
    assert stored[0]["whatsapp"] is None
    assert calls_of(calls, "insert", "contact_messages")


def test_contact_demo_mode_returns_demo_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    monkeypatch.delenv("DEMO_MODE", raising=False)

    fake, calls = make_fake_db()
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")

    response = check(client.post("/api/contact", json=contact_payload()), 200)
    assert response.json() == {"ok": True, "demo": True}
    assert calls == []


def test_contact_rate_limited_returns_429(
    live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "rate_limits":
            return [
                {
                    "key": "contact:testclient",
                    "count": index.CONTACT_RATE_LIMIT,
                    "window_start": recent_window_start(),
                }
            ]
        return []

    fake, calls = make_fake_db(select=select)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    monkeypatch.setattr(index.random, "random", lambda: 1.0)
    client = TestClient(index.app, base_url="http://localhost")

    response = check(client.post("/api/contact", json=contact_payload()), 429)
    assert response.json() == {"ok": False, "error": "rate_limited"}
    assert calls_of(calls, "insert", "contact_messages") == []


# ---------------------------------------------------------------------------
# 2b. Public POST /api/contact — optional WhatsApp number
# ---------------------------------------------------------------------------


def capture_contact_insert(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[list[dict[str, Any]], list[tuple[str, str, Any]]]:
    """Wire a fake DB that records the contact_messages insert row."""
    stored: list[dict[str, Any]] = []

    def select(table: str, params: Any) -> list[dict[str, Any]]:
        return []

    def insert(table: str, row: dict[str, Any]) -> list[dict[str, Any]]:
        if table != "contact_messages":
            return []
        saved = {**row, "id": MESSAGE_ID, "status": "new"}
        stored.append(saved)
        return [dict(saved)]

    fake, calls = make_fake_db(select=select, insert=insert)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    monkeypatch.setattr(index.random, "random", lambda: 1.0)
    return stored, calls


def test_contact_whatsapp_stored_as_digits(
    live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored, _calls = capture_contact_insert(monkeypatch)
    client = TestClient(index.app, base_url="http://localhost")

    response = check(
        client.post("/api/contact", json=contact_payload(whatsapp="+1 (813) 555-0123")),
        200,
    )
    assert response.json() == {"ok": True}
    assert len(stored) == 1
    assert stored[0]["whatsapp"] == "18135550123"


def test_contact_whatsapp_accepts_spaces_and_dashes(
    live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored, _calls = capture_contact_insert(monkeypatch)
    client = TestClient(index.app, base_url="http://localhost")

    check(client.post("/api/contact", json=contact_payload(whatsapp="813-555 0123")), 200)
    assert stored[0]["whatsapp"] == "8135550123"


@pytest.mark.parametrize(
    "value",
    ["12345", "1" * 16, "+1 813 ABC 0123"],
    ids=["too_short", "too_long", "letters"],
)
def test_contact_whatsapp_invalid_is_400(
    value: str, live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored, calls = capture_contact_insert(monkeypatch)
    client = TestClient(index.app, base_url="http://localhost")

    response = check(
        client.post("/api/contact", json=contact_payload(whatsapp=value)), 400
    )
    assert response.json() == {
        "ok": False,
        "error": "validation",
        "fields": {"whatsapp": "invalid"},
    }
    assert stored == []
    assert calls_of(calls, "insert", "contact_messages") == []


def test_contact_whatsapp_absent_stores_none(
    live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored, _calls = capture_contact_insert(monkeypatch)
    client = TestClient(index.app, base_url="http://localhost")

    check(client.post("/api/contact", json=contact_payload()), 200)
    assert stored[0]["whatsapp"] is None


@pytest.mark.parametrize("value", ["", "   ", 12345, None], ids=["empty", "blank", "number", "null"])
def test_contact_whatsapp_blank_is_none_and_ok(
    value: Any, live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored, _calls = capture_contact_insert(monkeypatch)
    client = TestClient(index.app, base_url="http://localhost")

    check(client.post("/api/contact", json=contact_payload(whatsapp=value)), 200)
    assert stored[0]["whatsapp"] is None


# ---------------------------------------------------------------------------
# 3. Admin inbox — auth, filters, list shape
# ---------------------------------------------------------------------------


def test_admin_messages_requires_auth(
    live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, calls = make_fake_db()
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")

    response = check(client.get("/api/admin/messages"), 401)
    assert response.json() == {"ok": False, "error": "unauthorized"}
    assert calls == []


def test_admin_messages_invalid_status_is_400(
    live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "admins":
            return [dict(TEST_ADMIN)]
        return []

    fake, _calls = make_fake_db(select=select)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")
    assert check(do_login(client), 200).json()["ok"] is True

    response = check(client.get("/api/admin/messages?status=bogus"), 400)
    assert response.json() == {
        "ok": False,
        "error": "validation",
        "fields": {"status": "invalid"},
    }


def test_admin_messages_list_returns_items_and_has_more(
    live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = [
        {"id": MESSAGE_ID, "name": "Ana", "message": "Message one here", "status": "new"},
        {"id": UNKNOWN_ID, "name": "Luis", "message": "Message two here", "status": "read"},
        {"id": "33333333-3333-4333-8333-333333333333", "name": "Eva", "message": "Message three", "status": "archived"},
    ]

    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "admins":
            return [dict(TEST_ADMIN)]
        if table == "contact_messages":
            # The API asks for perPage + 1 to detect a next page.
            assert params["limit"] == "3"
            assert params["order"] == "created_at.desc"
            return [dict(row) for row in rows]
        return []

    fake, calls = make_fake_db(select=select)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")
    assert check(do_login(client), 200).json()["ok"] is True
    calls.clear()

    response = check(client.get("/api/admin/messages?perPage=2"), 200)
    body = response.json()
    assert body["ok"] is True
    assert body["page"] == 1
    assert body["perPage"] == 2
    assert body["hasMore"] is True
    assert len(body["items"]) == 2
    assert body["items"][0]["name"] == "Ana"
    assert len(calls_of(calls, "select", "contact_messages")) == 1


def test_admin_message_detail_unknown_id_is_404(
    live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "admins":
            return [dict(TEST_ADMIN)]
        return []

    fake, _calls = make_fake_db(select=select)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")
    assert check(do_login(client), 200).json()["ok"] is True

    response = check(client.get(f"/api/admin/messages/{UNKNOWN_ID}"), 404)
    assert response.json() == {"ok": False, "error": "not_found"}


# ---------------------------------------------------------------------------
# 4. Admin PATCH — CSRF, validation, 404, success
# ---------------------------------------------------------------------------


def test_admin_message_patch_without_csrf_is_403(
    live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "admins":
            return [dict(TEST_ADMIN)]
        return []

    fake, calls = make_fake_db(select=select)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")
    assert check(do_login(client), 200).json()["ok"] is True
    calls.clear()

    response = check(
        client.patch(
            f"/api/admin/messages/{MESSAGE_ID}",
            json={"status": "read"},
            headers={"Origin": "http://localhost", "Content-Type": "application/json"},
        ),
        403,
    )
    assert response.json() == {"ok": False, "error": "forbidden"}
    assert calls == []


def test_admin_message_patch_invalid_status_is_400(
    live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "admins":
            return [dict(TEST_ADMIN)]
        return []

    fake, _calls = make_fake_db(select=select)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")
    assert check(do_login(client), 200).json()["ok"] is True

    response = check(
        client.patch(
            f"/api/admin/messages/{MESSAGE_ID}",
            json={"status": "deleted"},
            headers=csrf_headers(),
        ),
        400,
    )
    assert response.json() == {
        "ok": False,
        "error": "validation",
        "fields": {"status": "invalid"},
    }


def test_admin_message_patch_unknown_id_is_404(
    live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "admins":
            return [dict(TEST_ADMIN)]
        return []

    fake, _calls = make_fake_db(select=select)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")
    assert check(do_login(client), 200).json()["ok"] is True

    response = check(
        client.patch(
            f"/api/admin/messages/{UNKNOWN_ID}",
            json={"status": "read"},
            headers=csrf_headers(),
        ),
        404,
    )
    assert response.json() == {"ok": False, "error": "not_found"}


def test_admin_message_patch_updates_and_returns_row(
    live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = {
        "row": {
            "id": MESSAGE_ID,
            "created_at": "2026-12-10T12:00:00Z",
            "updated_at": None,
            "name": "Ana Maria Lopez",
            "message": "Do you offer interior detailing on weekends?",
            "lang": "en",
            "status": "new",
        }
    }

    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "admins":
            return [dict(TEST_ADMIN)]
        if table == "contact_messages":
            return [dict(state["row"])]
        return []

    def update(table: str, payload: dict[str, Any]) -> None:
        if table == "contact_messages":
            assert payload["params"] == {"id": f"eq.{MESSAGE_ID}"}
            state["row"].update(payload["row"])

    fake, calls = make_fake_db(select=select, update=update)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")
    assert check(do_login(client), 200).json()["ok"] is True
    calls.clear()

    response = check(
        client.patch(
            f"/api/admin/messages/{MESSAGE_ID}",
            json={"status": "archived"},
            headers={**csrf_headers(), "Content-Type": "application/json"},
        ),
        200,
    )
    body = response.json()
    assert body["ok"] is True
    assert body["message"]["id"] == MESSAGE_ID
    assert body["message"]["status"] == "archived"
    assert body["message"]["updated_at"] is not None
    assert state["row"]["status"] == "archived"
    assert calls_of(calls, "update", "contact_messages")


def test_admin_message_detail_returns_row(
    live_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = {
        "id": MESSAGE_ID,
        "name": "Ana",
        "message": "A long enough message",
        "lang": "en",
        "status": "new",
    }

    def select(table: str, params: Any) -> list[dict[str, Any]]:
        if table == "admins":
            return [dict(TEST_ADMIN)]
        if table == "contact_messages":
            return [dict(row)]
        return []

    fake, _calls = make_fake_db(select=select)
    monkeypatch.setattr(index, "SupabaseClient", fake)
    client = TestClient(index.app, base_url="http://localhost")
    assert check(do_login(client), 200).json()["ok"] is True

    response = check(client.get(f"/api/admin/messages/{MESSAGE_ID}"), 200)
    assert response.json() == {"ok": True, "message": row}
