"""Gulf Standard API — FastAPI app served by Vercel as a single function.

Routes (the function sees the full request path):

    POST /api/bookings      create a booking request, return a tracking code
    GET  /api/track/{code}  public status for one booking, never personal data
    GET  /api/config        demo flag and sample tracking codes
    GET  /api/health        demo/live mode and a boolean per database table

Environment (read on every request, never cached at import time):

    SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY   enable saving; both required
    DEMO_MODE                                 1/true/yes/on forces demo mode
    SITE_ORIGIN                               enables CORS for the static site

Missing Supabase settings put the API in demo mode, where nothing is written
and the seeded sample orders are returned instead. Public docs and the OpenAPI
schema are disabled so the function only answers the three routes above.
"""

from __future__ import annotations

import json
import logging
import os
import random
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("gulf_standard")

# ---------------------------------------------------------------------------
# Site data
# ---------------------------------------------------------------------------

# Used when site_data.json is missing so the API still validates and boots.
_DEFAULT_SITE_DATA: dict[str, Any] = {
    "trackingPrefix": "GS",
    "vehicles": ["sedan", "suv", "truck"],
    "services": ["wash", "polish", "ceramic", "interior"],
    "packages": ["essential", "signature", "ultimate"],
    "timeWindows": ["morning", "midday", "afternoon"],
    "locationTypes": ["mobile", "studio"],
    "openWeekdays": [1, 2, 3, 4, 5, 6],
    "closedWeekdays": [0],
}


def _load_site_data() -> dict[str, Any]:
    """Read api/site_data.json once at import, falling back to defaults.

    The build step owns this file; the API only needs the id lists and the
    tracking prefix, so a missing or broken file should not take the site down.
    """
    path = Path(__file__).with_name("site_data.json")
    data: dict[str, Any] = {}
    try:
        with path.open("r", encoding="utf-8") as handle:
            loaded = json.load(handle)
        if isinstance(loaded, dict):
            data = loaded
    except (OSError, ValueError):
        logger.warning("site_data.json unavailable, using built-in defaults")

    merged = dict(_DEFAULT_SITE_DATA)
    for key, value in data.items():
        if value is not None:
            merged[key] = value
    return merged


_SITE_DATA = _load_site_data()


def _string_list(key: str) -> tuple[str, ...]:
    """Coerce a site-data array into a tuple of lower-case ids."""
    raw = _SITE_DATA.get(key)
    if not isinstance(raw, list):
        return ()
    return tuple(str(item).strip().lower() for item in raw if str(item).strip())


TRACKING_PREFIX = str(_SITE_DATA.get("trackingPrefix") or "GS").strip().upper() or "GS"
VEHICLES = _string_list("vehicles")
SERVICES = _string_list("services")
PACKAGES = _string_list("packages")
TIME_WINDOWS = _string_list("timeWindows")
LOCATION_TYPES = _string_list("locationTypes")
OPEN_WEEKDAYS = frozenset(
    int(day)
    for day in (_SITE_DATA.get("openWeekdays") or [])
    if isinstance(day, int) and 0 <= day <= 6
)
CLOSED_WEEKDAYS = frozenset(
    int(day)
    for day in (_SITE_DATA.get("closedWeekdays") or [])
    if isinstance(day, int) and 0 <= day <= 6
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MAX_BODY_BYTES = 10 * 1024
BOOKING_DAYS_AHEAD = 13
BOOK_RATE_LIMIT = 5
TRACK_RATE_LIMIT = 20
RATE_LIMIT_WINDOW_SECONDS = 600
CODE_ATTEMPTS = 5
IDEMPOTENCY_KEY_MAX = 80
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O/1/I/L: readable on paper
LANGS = ("en", "es")

# Tables /api/health probes; order is stable so the payload is easy to read.
HEALTH_TABLES = ("bookings", "booking_events", "admins", "rate_limits")

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
PHONE_RE = re.compile(r"^[0-9+\-(). ]+$")
ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
CODE_RE = re.compile(r"^" + re.escape(TRACKING_PREFIX) + r"([A-Z0-9]{8})$")
IDEMPOTENCY_KEY_RE = re.compile(r"^[A-Za-z0-9._:-]{1," + str(IDEMPOTENCY_KEY_MAX) + r"}$")

# Demo codes follow the site's tracking prefix so a rebranded shop keeps working
# sample chips: they must normalise through the same prefix-aware CODE_RE.
DEMO_CODES = tuple(f"{TRACKING_PREFIX}-DEMO-000{i}" for i in range(1, 5))

STATUS_NOTES = {
    "new": "Request received",
    "confirmed": "Confirmed by call",
    "checked_in": "Car arrived",
    "in_progress": "Work started",
    "quality_check": "Final check",
    "ready": "Ready for pickup",
    "completed": "Picked up",
}

# code, name, vehicle, service, location_type, statuses, hours ago, ready in days
_DemoRow = tuple[str, str, str, str, str, tuple[str, ...], tuple[int, ...], int]
_DEMO_BLUEPRINT: tuple[_DemoRow, ...] = (
    (
        DEMO_CODES[0],
        "Demo Customer",
        "suv",
        "wash",
        "mobile",
        ("new",),
        (2,),
        1,
    ),
    (
        DEMO_CODES[1],
        "Ana Sample",
        "sedan",
        "polish",
        "studio",
        ("new", "confirmed", "checked_in", "in_progress"),
        (28, 26, 5, 2),
        1,
    ),
    (
        DEMO_CODES[2],
        "Marco Sample",
        "suv",
        "ceramic",
        "mobile",
        ("new", "confirmed", "checked_in", "in_progress", "quality_check", "ready"),
        (52, 50, 27, 24, 6, 3),
        1,
    ),
    (
        DEMO_CODES[3],
        "Priya Sample",
        "truck",
        "interior",
        "studio",
        ("new", "confirmed", "checked_in", "in_progress", "quality_check", "ready", "completed"),
        (96, 94, 72, 50, 30, 27, 24),
        0,
    ),
)

# Shop timezone: Tampa. The fallback is a fixed UTC-5 offset, which is wrong for
# daylight saving but keeps date logic sane if the tz database is unavailable.
try:
    SHOP_TZ: Any = ZoneInfo("America/New_York")
except Exception:  # pragma: no cover - only hit on a broken tz database
    SHOP_TZ = timezone(timedelta(hours=-5))

# ---------------------------------------------------------------------------
# App and CORS
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Gulf Standard API",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

# CORS is only needed when the static site and the API are on different hosts.
# The value is read once because middleware is wired at import; endpoints read
# their own environment on every request.
_SITE_ORIGIN = os.environ.get("SITE_ORIGIN", "").strip()
if _SITE_ORIGIN:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[_SITE_ORIGIN],
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["content-type", "x-admin-action"],
        allow_credentials=True,
    )


@app.middleware("http")
async def admin_security_headers(request: Request, call_next: Any) -> JSONResponse:
    """Apply no-store/noindex/deny framing to all admin API responses."""
    response = await call_next(request)
    if request.url.path.startswith("/api/admin"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Robots-Tag"] = "noindex"
        response.headers["X-Frame-Options"] = "DENY"
    return response

# ---------------------------------------------------------------------------
# Admin config / security
# ---------------------------------------------------------------------------

ADMIN_COOKIE = "gs_admin"
ADMIN_JWT_TTL_SECONDS = 12 * 60 * 60
ADMIN_LOGIN_RATE_LIMIT = 5
ADMIN_LOGIN_WINDOW_SECONDS = 15 * 60
ADMIN_PASSWORD_MIN = 10
ADMIN_NOTES_MAX = 2000
ADMIN_CUSTOMER_NOTE_MAX = 500
ADMIN_STATUSES = (
    "new",
    "confirmed",
    "checked_in",
    "in_progress",
    "quality_check",
    "ready",
    "completed",
    "cancelled",
)

_JWT_SECRET: str | None = None
_PASSWORD_HASHER = PasswordHasher()
_DUMMY_PASSWORD_HASH: str | None = None


def _jwt_secret() -> str | None:
    """Return the JWT signing secret.

    Live mode requires JWT_SECRET so tokens are verifiable across instances.
    Demo mode falls back to a per-process random key: admin sessions are
    ephemeral and demo-only (the secret is never logged or exposed).
    """
    global _JWT_SECRET
    configured = _clean_env(os.environ.get("JWT_SECRET", ""))
    if configured:
        return configured
    if is_demo():
        if _JWT_SECRET is None:
            _JWT_SECRET = secrets.token_hex(32)
        return _JWT_SECRET
    return None


def _admin_not_configured() -> JSONResponse:
    """Live-mode answer when admin backend is not configured."""
    return json_response({"ok": False, "error": "admin_not_configured"}, 503)


def _admin_db_configured() -> bool:
    """True when Supabase settings exist for admin DB operations."""
    url, key = _supabase_config()
    return bool(url and key)


def _admin_config_error() -> JSONResponse | None:
    """Return a 503 response when admin auth cannot operate safely."""
    if _jwt_secret() is None:
        return _admin_not_configured()
    if not _admin_db_configured():
        # Admin accounts live in the database; without it there is no safe login.
        return _admin_not_configured()
    return None


def hash_password(password: str) -> str:
    """Hash a password with argon2id defaults."""
    return _PASSWORD_HASHER.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Verify a password hash; any verification failure returns False."""
    try:
        return _PASSWORD_HASHER.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False
    except Exception:
        # Defensive: malformed hashes must not leak internals or crash the route.
        return False


def _dummy_password_hash() -> str:
    """A lazily-built hash used to equalize timing for unknown emails."""
    global _DUMMY_PASSWORD_HASH
    if _DUMMY_PASSWORD_HASH is None:
        _DUMMY_PASSWORD_HASH = hash_password("gulf-standard-dummy-password")
    return _DUMMY_PASSWORD_HASH


def _now_utc() -> datetime:
    """Current UTC time as a timezone-aware datetime."""
    return datetime.now(timezone.utc)


def _request_is_local(request: Request) -> bool:
    """True for localhost requests, where Secure cookies would be dropped."""
    host = (request.url.hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1")


def _admin_cookie_secure(request: Request) -> bool:
    """Secure cookies everywhere except local development hosts."""
    return not _request_is_local(request)


def _issue_admin_token(admin: dict[str, Any]) -> str | None:
    """Create a signed HS256 admin token, or None when not configured."""
    secret = _jwt_secret()
    if not secret:
        return None
    now = _now_utc()
    payload = {
        "sub": str(admin.get("id") or ""),
        "tv": int(admin.get("token_version") or 0),
        "role": "admin",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ADMIN_JWT_TTL_SECONDS)).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def _decode_admin_token(token: str) -> dict[str, Any] | None:
    """Decode an admin token; return None on any JWT error."""
    secret = _jwt_secret()
    if not secret or not token:
        return None
    try:
        claims = jwt.decode(token, secret, algorithms=["HS256"])
    except Exception:
        # Any decode/expiry/signature error means "not authenticated".
        return None
    if not isinstance(claims, dict):
        return None
    if claims.get("role") != "admin":
        return None
    sub = claims.get("sub")
    tv = claims.get("tv")
    if not isinstance(sub, str) or not sub:
        return None
    if not isinstance(tv, int):
        return None
    return claims


def _set_admin_cookie(response: JSONResponse, token: str, request: Request) -> None:
    """Attach the admin session cookie."""
    response.set_cookie(
        key=ADMIN_COOKIE,
        value=token,
        max_age=ADMIN_JWT_TTL_SECONDS,
        httponly=True,
        samesite="strict",
        secure=_admin_cookie_secure(request),
        path="/",
    )


def _clear_admin_cookie(response: JSONResponse, request: Request) -> None:
    """Expire the admin session cookie."""
    response.delete_cookie(
        key=ADMIN_COOKIE,
        httponly=True,
        samesite="strict",
        secure=_admin_cookie_secure(request),
        path="/",
    )


def _admin_unauthorized() -> JSONResponse:
    return json_response({"ok": False, "error": "unauthorized"}, 401)


def _admin_forbidden() -> JSONResponse:
    return json_response({"ok": False, "error": "forbidden"}, 403)


def _admin_password_change_required() -> JSONResponse:
    return json_response({"ok": False, "error": "password_change_required"}, 403)


def _admin_origin(request: Request) -> str:
    """Expected Origin for CSRF checks (configured origin or request origin)."""
    configured = os.environ.get("SITE_ORIGIN", "").strip()
    if configured:
        return configured.rstrip("/")
    return f"{request.url.scheme}://{request.url.netloc}".rstrip("/")


# ---------------------------------------------------------------------------
# Health diagnostics (safe, non-secret)
# ---------------------------------------------------------------------------


def _vercel_env() -> str:
    """Return the cleaned Vercel environment as a fixed word."""
    raw = _clean_env(os.environ.get("VERCEL_ENV", "")).lower()
    if raw in ("production", "preview", "development"):
        return raw
    return "unset"


def _vercel_commit() -> str:
    """First 7 characters of the deployed commit SHA, or 'unset'.

    The SHA is public metadata, but it is still stripped to letters and digits
    before shortening so a malformed env value cannot echo anything else.
    """
    raw = _clean_env(os.environ.get("VERCEL_GIT_COMMIT_SHA", ""))
    cleaned = re.sub(r"[^0-9A-Za-z]", "", raw)
    return cleaned[:7] or "unset"


def _health_diagnostics() -> dict[str, Any]:
    """Build a non-secret diagnostics block explaining demo/live selection.

    Contains booleans and fixed words only. NEVER includes values, lengths,
    prefixes or any part of a secret.
    """
    url, key = _supabase_config()
    demo_flag = _demo_mode_flag()
    demo_raw = _clean_env(os.environ.get("DEMO_MODE", ""))

    if not demo_raw:
        demo_mode_state = "unset"
    elif demo_flag:
        demo_mode_state = "true"
    else:
        demo_mode_state = "false"

    if demo_flag:
        reason = "demo_mode_flag"
    elif not url:
        reason = "missing_supabase_url"
    elif not key:
        reason = "missing_supabase_key"
    elif not url.startswith("https://"):
        reason = "bad_url"
    else:
        reason = "live"

    return {
        "env": {
            "SUPABASE_URL": bool(url),
            "SUPABASE_SERVICE_ROLE_KEY": bool(key),
            "JWT_SECRET": bool(_clean_env(os.environ.get("JWT_SECRET", ""))),
            "DEMO_MODE": demo_mode_state,
        },
        "vercel_env": _vercel_env(),
        "commit": _vercel_commit(),
        "reason": reason,
    }


def _admin_csrf_ok(request: Request) -> bool:
    """Strict Origin + custom header check for admin mutations."""
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    action = (request.headers.get("x-admin-action") or "").strip()
    if action != "1":
        return False
    if not origin:
        return False
    return origin == _admin_origin(request)


async def _read_json_body(request: Request) -> tuple[dict[str, Any] | None, JSONResponse | None]:
    """Parse a JSON object body with the same size/shape guards as bookings."""
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type != "application/json" and not media_type.endswith("+json"):
        return None, json_response({"ok": False, "error": "content_type"}, 415)
    declared = _content_length(request)
    if declared is not None and declared > MAX_BODY_BYTES:
        return None, json_response({"ok": False, "error": "too_large"}, 413)
    try:
        raw = await request.body()
    except Exception:
        return None, json_response({"ok": False, "error": "validation", "fields": {"body": "invalid"}}, 400)
    if len(raw) > MAX_BODY_BYTES:
        return None, json_response({"ok": False, "error": "too_large"}, 413)
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None, json_response({"ok": False, "error": "validation", "fields": {"body": "invalid"}}, 400)
    if not isinstance(body, dict):
        return None, json_response({"ok": False, "error": "validation", "fields": {"body": "invalid"}}, 400)
    return body, None


def _clean_email(raw: Any) -> str:
    """Normalize an email for lookup without logging it."""
    return _text(raw).lower()


async def _load_admin_by_id(admin_id: str) -> dict[str, Any] | None:
    """Load the minimal admin row needed for session validation."""
    async with SupabaseClient.from_env() as db:
        rows = await db.select(
            "admins",
            {
                "select": "id,email,token_version,must_change_password",
                "id": f"eq.{admin_id}",
                "limit": "1",
            },
        )
    return rows[0] if rows else None


async def get_admin(request: Request) -> dict[str, Any] | JSONResponse:
    """Resolve the current admin from the session cookie.

    Returns the admin row dict on success, or a JSON error response.
    """
    config_error = _admin_config_error()
    if config_error is not None:
        return config_error
    token = request.cookies.get(ADMIN_COOKIE, "")
    claims = _decode_admin_token(token)
    if not claims:
        return _admin_unauthorized()
    try:
        admin = await _load_admin_by_id(str(claims["sub"]))
    except Exception as exc:
        logger.warning("admin session lookup failed (%s)", type(exc).__name__)
        return _server_error()
    if not admin:
        return _admin_unauthorized()
    # token_version mismatch invalidates existing sessions after password change.
    if int(admin.get("token_version") or 0) != int(claims["tv"]):
        return _admin_unauthorized()
    return admin


async def require_ready(request: Request) -> dict[str, Any] | JSONResponse:
    """Require an authenticated admin who has completed password setup."""
    admin = await get_admin(request)
    if isinstance(admin, JSONResponse):
        return admin
    if bool(admin.get("must_change_password")):
        return _admin_password_change_required()
    return admin


async def _admin_login_rate_limit(key: str) -> bool | None:
    """Fail-closed login counter.

    Returns True when allowed, False when rate-limited, None on counter error.
    """
    now = _now_utc()
    window_start = _iso_timestamp(now)
    stale_before = _iso_timestamp(now - timedelta(days=1))
    try:
        async with SupabaseClient.from_env() as db:
            rows = await db.select(
                "rate_limits",
                {"select": "key,count,window_start", "key": f"eq.{key}", "limit": "1"},
            )
            if not rows:
                try:
                    await db.insert(
                        "rate_limits",
                        {"key": key, "count": 1, "window_start": window_start},
                        returning=False,
                    )
                    allowed: bool | None = True
                except SupabaseError:
                    # Race on first insert: re-read and apply normal logic.
                    rows = await db.select(
                        "rate_limits",
                        {"select": "key,count,window_start", "key": f"eq.{key}", "limit": "1"},
                    )
                    if not rows:
                        return None
                    row = rows[0]
                    count = _int_or_zero(row.get("count"))
                    started = _parse_timestamp(row.get("window_start"))
                    if started is None or now - started >= timedelta(seconds=ADMIN_LOGIN_WINDOW_SECONDS):
                        await db.update("rate_limits", {"key": f"eq.{key}"}, {"count": 1, "window_start": window_start})
                        allowed = True
                    elif count >= ADMIN_LOGIN_RATE_LIMIT:
                        allowed = False
                    else:
                        await db.update("rate_limits", {"key": f"eq.{key}"}, {"count": count + 1})
                        allowed = True
            else:
                row = rows[0]
                count = _int_or_zero(row.get("count"))
                started = _parse_timestamp(row.get("window_start"))
                if started is None or now - started >= timedelta(seconds=ADMIN_LOGIN_WINDOW_SECONDS):
                    await db.update("rate_limits", {"key": f"eq.{key}"}, {"count": 1, "window_start": window_start})
                    allowed = True
                elif count >= ADMIN_LOGIN_RATE_LIMIT:
                    allowed = False
                else:
                    await db.update("rate_limits", {"key": f"eq.{key}"}, {"count": count + 1})
                    allowed = True

            if random.random() < 0.05:
                try:
                    await db.delete("rate_limits", {"window_start": f"lt.{stale_before}"})
                except SupabaseError:
                    pass
            return allowed
    except Exception as exc:
        logger.warning("admin login rate limit unavailable (%s)", type(exc).__name__)
        return None


async def _admin_login_rate_limit_clear(key: str) -> None:
    """Clear a login counter after a successful authentication."""
    try:
        async with SupabaseClient.from_env() as db:
            await db.delete("rate_limits", {"key": f"eq.{key}"})
    except Exception as exc:
        # A stale counter is inconvenient but safe; never fail a good login.
        logger.warning("admin login rate limit clear failed (%s)", type(exc).__name__)


async def _admin_load_by_email(email: str) -> dict[str, Any] | None:
    """Load an admin row by email for login."""
    async with SupabaseClient.from_env() as db:
        rows = await db.select(
            "admins",
            {
                "select": "id,email,password_hash,token_version,must_change_password",
                "email": f"eq.{email}",
                "limit": "1",
            },
        )
    return rows[0] if rows else None


def _admin_login_payload(admin: dict[str, Any]) -> dict[str, Any]:
    """Public login/me payload (no secrets)."""
    return {
        "ok": True,
        "email": admin.get("email") or "",
        "must_change_password": bool(admin.get("must_change_password")),
    }


def _booking_status(value: Any) -> str | None:
    """Validate a booking status value."""
    status = _text(value).lower()
    if status not in ADMIN_STATUSES:
        return None
    return status


def _parse_admin_date(value: Any) -> str | None:
    """Validate an optional YYYY-MM-DD admin date filter/value."""
    raw = _text(value)
    if not raw:
        return None
    parsed = _parse_iso_date(raw)
    if parsed is None:
        return None
    return parsed.isoformat()


def _sanitize_customer_note(value: Any) -> tuple[str | None, bool]:
    """Return (note, valid) for optional customer note."""
    if value is None:
        return None, True
    if not isinstance(value, str):
        return None, False
    note = value.strip()
    if len(note) > ADMIN_CUSTOMER_NOTE_MAX:
        return None, False
    return (note or None), True


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


def _clean_env(raw: Any) -> str:
    """Normalize an environment value.

    Returns '' for non-strings. Strips whitespace (including newlines). If the
    result is at least 2 chars and starts and ends with the same quote character
    (' or "), strips that pair and strips again.
    """
    if not isinstance(raw, str):
        return ""
    value = raw.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        value = value[1:-1].strip()
    return value


def _supabase_config() -> tuple[str, str]:
    """Return the cleaned Supabase URL and service role key, or empty strings."""
    url = _clean_env(os.environ.get("SUPABASE_URL", ""))
    key = _clean_env(os.environ.get("SUPABASE_SERVICE_ROLE_KEY", ""))
    return url.rstrip("/"), key


def _demo_mode_flag() -> bool:
    """True when DEMO_MODE is explicitly set to a truthy token."""
    return _clean_env(os.environ.get("DEMO_MODE", "")).lower() in ("1", "true", "yes", "on")


def is_demo() -> bool:
    """True when the API must not touch a database.

    DEMO_MODE can force it for a demo deploy; missing Supabase settings put a
    fresh checkout in demo mode automatically so the form never breaks.
    """
    url, key = _supabase_config()
    return _demo_mode_flag() or not url or not key


# ---------------------------------------------------------------------------
# Time helpers
# ---------------------------------------------------------------------------


def shop_today() -> date:
    """Today as the customer in Tampa experiences it, not as UTC sees it."""
    return datetime.now(SHOP_TZ).date()


def _iso_timestamp(moment: datetime) -> str:
    """UTC ISO timestamp with a trailing Z, easy for the browser to parse."""
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse_timestamp(raw: Any) -> datetime | None:
    """Parse a PostgREST timestamp without raising on bad data."""
    if not isinstance(raw, str) or not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _parse_iso_date(raw: str) -> date | None:
    """Strict YYYY-MM-DD that must be a real calendar day."""
    match = ISO_DATE_RE.fullmatch(raw)
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Response and request helpers
# ---------------------------------------------------------------------------


def json_response(
    payload: dict[str, Any],
    status: int = 200,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Every response, including errors, goes through here.

    Cache-Control is always no-store: bookings and tracking data are personal
    and must not be cached by a proxy or the browser's back button.
    """
    merged = {"Cache-Control": "no-store"}
    if headers:
        merged.update(headers)
    return JSONResponse(content=payload, status_code=status, headers=merged)


_NOT_FOUND_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Page not found</title>
</head>
<body>
  <main>
    <h1>Page not found</h1>
    <p>The page you requested could not be found.</p>
    <p><a href="/">Go back home</a></p>
  </main>
</body>
</html>
"""


def _not_found() -> JSONResponse:
    """One generic body for invalid and unknown codes alike."""
    return json_response({"ok": False, "error": "not_found"}, 404)


def _page_not_found() -> HTMLResponse:
    """Friendly HTML 404 for non-API paths."""
    return HTMLResponse(
        content=_NOT_FOUND_PAGE,
        status_code=404,
        headers={"Cache-Control": "no-store"},
    )


def _rate_limited() -> JSONResponse:
    return json_response({"ok": False, "error": "rate_limited"}, 429)


def _server_error() -> JSONResponse:
    return json_response({"ok": False, "error": "server_error"}, 500)


def client_ip(request: Request) -> str:
    """First x-forwarded-for hop on Vercel, direct peer otherwise."""
    forwarded = request.headers.get("x-forwarded-for", "")
    first = forwarded.split(",")[0].strip()
    if first:
        return first
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _text(value: Any) -> str:
    """Trimmed string, or empty string for anything that is not text."""
    return value.strip() if isinstance(value, str) else ""


def _content_length(request: Request) -> int | None:
    raw = request.headers.get("content-length", "")
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _honeypot_filled(value: Any) -> bool:
    """A bot filled the hidden "website" field; real users never see it."""
    if value is None or value is False:
        return False
    return str(value).strip() != ""


def _idempotency_key(body: dict[str, Any]) -> str | None:
    """Optional client token that makes a retried save return the first code.

    Trimmed, capped at 80 characters and restricted to a URL-safe alphabet. An
    absent, non-string or malformed value is treated as "no key": the booking
    still saves normally, it just loses the double-submit protection.
    """
    raw = body.get("idempotencyKey")
    if not isinstance(raw, str):
        return None
    candidate = raw.strip()
    if not IDEMPOTENCY_KEY_RE.fullmatch(candidate):
        return None
    return candidate


# ---------------------------------------------------------------------------
# Tracking codes
# ---------------------------------------------------------------------------


def generate_code() -> str:
    """GS-XXXX-XXXX from an alphabet without look-alike characters."""
    def block() -> str:
        return "".join(secrets.choice(CODE_ALPHABET) for _ in range(4))

    return f"{TRACKING_PREFIX}-{block()}-{block()}"


def normalize_code(raw: Any) -> str | None:
    """Accept lowercase, spaces and missing dashes; return canonical form.

    Everything that is not a letter or digit is dropped, so "gs demo 0002",
    "gs-demo-0002" and "GSDEMO0002" all resolve to GS-DEMO-0002.
    """
    if not isinstance(raw, str):
        return None
    cleaned = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
    match = CODE_RE.fullmatch(cleaned)
    if not match:
        return None
    chars = match.group(1)
    return f"{TRACKING_PREFIX}-{chars[:4]}-{chars[4:]}"


# ---------------------------------------------------------------------------
# Supabase REST client
# ---------------------------------------------------------------------------


class SupabaseError(Exception):
    """A failed PostgREST call. Carries the status and error code only."""

    def __init__(self, status: int, code: str | None = None) -> None:
        super().__init__(f"supabase request failed with status {status}")
        self.status = status
        self.code = code


class SupabaseClient:
    """Small async wrapper over the PostgREST endpoints used by this API."""

    def __init__(self, url: str, key: str) -> None:
        self._client = httpx.AsyncClient(
            base_url=url.rstrip("/") + "/rest/v1/",
            timeout=8.0,
            headers={
                "apikey": key,
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )

    @classmethod
    def from_env(cls) -> "SupabaseClient":
        url, key = _supabase_config()
        if not url or not key:
            raise SupabaseError(503)
        return cls(url, key)

    async def __aenter__(self) -> "SupabaseClient":
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        await self._client.aclose()

    async def _request(
        self,
        method: str,
        table: str,
        *,
        params: dict[str, str] | None = None,
        body: Any = None,
        prefer: str | None = None,
    ) -> Any:
        headers = {}
        if prefer:
            headers["Prefer"] = prefer
        try:
            response = await self._client.request(
                method, table, params=params, json=body, headers=headers
            )
        except httpx.HTTPError as exc:
            # Never include the URL or headers in the log: they carry the key.
            logger.warning("supabase %s %s unreachable (%s)", method, table, type(exc).__name__)
            raise SupabaseError(503) from exc

        if response.status_code < 200 or response.status_code >= 300:
            # Read only the PostgREST error code, never the body: it can echo
            # the submitted row. The client sees a clean, generic error.
            code: str | None = None
            try:
                parsed = response.json()
                if isinstance(parsed, dict) and isinstance(parsed.get("code"), str):
                    code = parsed["code"]
            except ValueError:
                code = None
            logger.warning(
                "supabase %s %s failed with status %s", method, table, response.status_code
            )
            raise SupabaseError(response.status_code, code)

        if not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            return None

    async def select(
        self, table: str, params: dict[str, str] | None = None
    ) -> list[dict[str, Any]]:
        """GET a filtered set of rows."""
        result = await self._request("GET", table, params=params)
        return result if isinstance(result, list) else []

    async def insert(
        self,
        table: str,
        row: dict[str, Any],
        returning: bool = True,
    ) -> list[dict[str, Any]]:
        """POST one row; ask PostgREST for the stored representation."""
        prefer = "return=representation" if returning else "return=minimal"
        result = await self._request("POST", table, body=row, prefer=prefer)
        return result if isinstance(result, list) else []

    async def update(
        self,
        table: str,
        params: dict[str, str],
        row: dict[str, Any],
    ) -> None:
        """PATCH rows matching params."""
        await self._request("PATCH", table, params=params, body=row, prefer="return=minimal")

    async def delete(self, table: str, params: dict[str, str]) -> None:
        """DELETE rows matching params."""
        await self._request("DELETE", table, params=params, prefer="return=minimal")


# ---------------------------------------------------------------------------
# Rate limiting (database-backed because serverless memory is per instance)
# ---------------------------------------------------------------------------


def _int_or_zero(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


# Failure policy (deliberate, and different per endpoint class):
#
#   Public, anonymous endpoints (booking, tracking) FAIL OPEN. If the counter
#   table is unreachable we log one warning and serve the request anyway:
#   a customer's booking or a paying customer's tracking page must not vanish
#   because an abuse counter is down. Availability wins over an approximate
#   quota that only exists to slow bots down.
#
#   The admin login (Part 2) must FAIL CLOSED instead: if the limit cannot be
#   read there, refuse the attempt rather than allow unlimited password guesses.
#   Do not copy the fail-open handling below into the login route.


async def check_rate_limit(key: str, limit: int, window_seconds: int) -> bool:
    """Best-effort fixed-window counter kept in the rate_limits table.

    This is a read-modify-write across two requests, so two simultaneous calls
    can both read the same count and slip one extra request through. Treat it
    as an abuse speed bump, not a strict quota; real enforcement belongs at the
    edge. Demo mode writes nothing at all.
    """
    if is_demo():
        return True

    now = datetime.now(timezone.utc)
    window_start = _iso_timestamp(now)
    stale_before = _iso_timestamp(now - timedelta(days=1))

    async with SupabaseClient.from_env() as db:
        rows = await db.select(
            "rate_limits",
            {"select": "key,count,window_start", "key": f"eq.{key}", "limit": "1"},
        )

        if not rows:
            try:
                await db.insert(
                    "rate_limits",
                    {"key": key, "count": 1, "window_start": window_start},
                    returning=False,
                )
                allowed = True
            except SupabaseError:
                # Another instance inserted the same key between read and write.
                # Fail open: one uncounted request is cheaper than a broken form.
                allowed = True
        else:
            row = rows[0]
            count = _int_or_zero(row.get("count"))
            started = _parse_timestamp(row.get("window_start"))
            if started is None or now - started >= timedelta(seconds=window_seconds):
                await db.update(
                    "rate_limits",
                    {"key": f"eq.{key}"},
                    {"count": 1, "window_start": window_start},
                )
                allowed = True
            elif count >= limit:
                allowed = False
            else:
                # Leave window_start untouched so the window keeps its start.
                await db.update("rate_limits", {"key": f"eq.{key}"}, {"count": count + 1})
                allowed = True

        # Rare housekeeping so the table cannot grow forever. Cheap and safe to
        # skip, so a failure here must never fail the request.
        if random.random() < 0.05:
            try:
                await db.delete("rate_limits", {"window_start": f"lt.{stale_before}"})
            except SupabaseError:
                pass

        return allowed


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def validate_booking(body: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """Validate the whole body and collect every field error at once.

    Returns (cleaned values, {field: short_code}). Short codes are translated by
    the static form, so this never carries prose or personal data.
    """
    fields: dict[str, str] = {}
    today = shop_today()
    latest = today + timedelta(days=BOOKING_DAYS_AHEAD)

    name = _text(body.get("name"))
    if not name:
        fields["name"] = "required"
    elif len(name) > 80:
        fields["name"] = "too_long"

    phone = _text(body.get("phone"))
    digits = re.sub(r"[^0-9]", "", phone)
    if not phone:
        fields["phone"] = "required"
    elif len(phone) > 20:
        fields["phone"] = "too_long"
    elif len(phone) < 7 or not PHONE_RE.fullmatch(phone) or len(digits) < 10:
        fields["phone"] = "invalid"

    email = _text(body.get("email"))
    if email:
        if len(email) > 120:
            fields["email"] = "too_long"
        elif not EMAIL_RE.fullmatch(email):
            fields["email"] = "invalid"

    vehicle = _text(body.get("vehicle")).lower()
    if not vehicle:
        fields["vehicle"] = "required"
    elif vehicle not in VEHICLES:
        fields["vehicle"] = "invalid"

    service = _text(body.get("service")).lower()
    if not service:
        fields["service"] = "required"
    elif service not in SERVICES:
        fields["service"] = "invalid"

    package = _text(body.get("package")).lower()
    if package and package not in PACKAGES:
        fields["package"] = "invalid"

    coating_value = body.get("coating", False)
    if not isinstance(coating_value, bool):
        fields["coating"] = "invalid"
        coating = False
    else:
        coating = coating_value

    location_type = _text(body.get("locationType")).lower()
    if not location_type:
        fields["locationType"] = "required"
    elif location_type not in LOCATION_TYPES:
        fields["locationType"] = "invalid"

    preferred_raw = _text(body.get("preferredDate"))
    preferred = _parse_iso_date(preferred_raw) if preferred_raw else None
    if not preferred_raw:
        fields["preferredDate"] = "required"
    elif preferred is None:
        fields["preferredDate"] = "invalid"
    elif preferred < today or preferred > latest:
        fields["preferredDate"] = "out_of_range"
    elif preferred.isoweekday() % 7 not in OPEN_WEEKDAYS:
        # site_data.json uses the browser's getDay() numbering (Sunday = 0),
        # which is what js/main.js checks; isoweekday() is Monday = 1, so shift.
        fields["preferredDate"] = "closed"

    time_window = _text(body.get("timeWindow")).lower()
    if not time_window:
        fields["timeWindow"] = "required"
    elif time_window not in TIME_WINDOWS:
        fields["timeWindow"] = "invalid"

    notes = _text(body.get("notes"))
    if len(notes) > 600:
        fields["notes"] = "too_long"

    lang = _text(body.get("lang")).lower() or "en"
    if lang not in LANGS:
        fields["lang"] = "invalid"

    values = {
        "name": name,
        "phone": phone,
        "email": email or None,
        "vehicle": vehicle,
        "service": service,
        "package": package or None,
        "coating": coating,
        "locationType": location_type,
        "preferredDate": preferred_raw,
        "timeWindow": time_window,
        "notes": notes or None,
        "lang": lang,
    }
    return values, fields


# ---------------------------------------------------------------------------
# Demo data
# ---------------------------------------------------------------------------


def _demo_orders() -> dict[str, dict[str, Any]]:
    """Build the seeded demo orders relative to today.

    Rebuilt per request rather than frozen at import so a long-lived warm
    instance still shows current dates around midnight.
    """
    today = shop_today()
    now = datetime.now(timezone.utc)
    orders: dict[str, dict[str, Any]] = {}

    for code, name, vehicle, service, location_type, statuses, hours, ready_days in _DEMO_BLUEPRINT:
        timeline = [
            {
                "status": status,
                "at": _iso_timestamp(now - timedelta(hours=ago)),
                "note": STATUS_NOTES.get(status, ""),
            }
            for status, ago in zip(statuses, hours)
        ]
        orders[code] = {
            "tracking_code": code,
            "name": name,
            "vehicle": vehicle,
            "service": service,
            "location_type": location_type,
            "status": statuses[-1],
            "estimated_ready": (today + timedelta(days=ready_days)).isoformat(),
            "timeline": timeline,
        }
    return orders


# ---------------------------------------------------------------------------
# Booking persistence
# ---------------------------------------------------------------------------


class DuplicateBooking(Exception):
    """The idempotency key was already stored; carries that booking's code."""

    def __init__(self, tracking_code: str) -> None:
        super().__init__("booking already stored for this idempotency key")
        self.tracking_code = tracking_code


async def create_booking_with_code(
    row: dict[str, Any], idempotency_key: str | None = None
) -> dict[str, Any]:
    """Insert a booking with a fresh code, retrying on a code collision.

    A duplicate is reported by PostgREST as HTTP 409 (code 23505). It can come
    from either unique index, so when the row carried an idempotency key we
    look the key up first: a hit means a previous submit already won the race
    (raise DuplicateBooking so the route returns the original code), a miss
    means the generated tracking code collided and the loop simply retries.
    Other failures are re-raised at once: retrying a 500 or a timeout five
    times would blow the function's time budget and hide the real problem.
    """
    last_error: SupabaseError | None = None
    async with SupabaseClient.from_env() as db:
        for _ in range(CODE_ATTEMPTS):
            candidate = dict(row)
            candidate["tracking_code"] = generate_code()
            try:
                inserted = await db.insert("bookings", candidate)
            except SupabaseError as exc:
                if exc.status == 409 or exc.code == "23505":
                    last_error = exc
                    if idempotency_key:
                        existing = await db.select(
                            "bookings",
                            {
                                "select": "tracking_code",
                                "idempotency_key": f"eq.{idempotency_key}",
                                "limit": "1",
                            },
                        )
                        if existing:
                            raise DuplicateBooking(
                                existing[0].get("tracking_code") or ""
                            ) from exc
                    continue
                raise
            if inserted:
                return inserted[0]
            last_error = SupabaseError(502)
        raise last_error or SupabaseError(500)


# ---------------------------------------------------------------------------
# Public projections
# ---------------------------------------------------------------------------


def _first_name(name: Any) -> str:
    """First word of a name, never the rest of it."""
    parts = _text(name).split()
    return parts[0] if parts else ""


def _tracking_payload(order: dict[str, Any], *, demo: bool) -> dict[str, Any]:
    """The only fields a customer (or anyone with the code) may see."""
    payload: dict[str, Any] = {
        "ok": True,
        "tracking_code": order.get("tracking_code", ""),
        "first_name": _first_name(order.get("name")),
        "vehicle": order.get("vehicle", ""),
        "service": order.get("service", ""),
        "location_type": order.get("location_type", ""),
        "status": order.get("status", "new"),
        "estimated_ready": order.get("estimated_ready") or None,
        "timeline": order.get("timeline") or [],
    }
    if demo:
        payload["demo"] = True
    return payload


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@app.post("/api/bookings")
async def create_booking(request: Request) -> JSONResponse:
    """Validate and store one booking request, then return its tracking code."""
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type != "application/json" and not media_type.endswith("+json"):
        return json_response({"ok": False, "error": "content_type"}, 415)

    declared = _content_length(request)
    if declared is not None and declared > MAX_BODY_BYTES:
        return json_response({"ok": False, "error": "too_large"}, 413)

    try:
        raw = await request.body()
    except Exception:
        return json_response(
            {"ok": False, "error": "validation", "fields": {"body": "invalid"}}, 400
        )
    if len(raw) > MAX_BODY_BYTES:
        return json_response({"ok": False, "error": "too_large"}, 413)

    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return json_response(
            {"ok": False, "error": "validation", "fields": {"body": "invalid"}}, 400
        )
    if not isinstance(body, dict):
        return json_response(
            {"ok": False, "error": "validation", "fields": {"body": "invalid"}}, 400
        )

    # Honeypot: answer like a save, write nothing, reveal nothing.
    if _honeypot_filled(body.get("website")):
        return json_response({"ok": True, "tracking_code": generate_code()})

    values, errors = validate_booking(body)
    if errors:
        return json_response({"ok": False, "error": "validation", "fields": errors}, 400)

    key = _idempotency_key(body)

    try:
        allowed = await check_rate_limit(
            "book:" + client_ip(request), BOOK_RATE_LIMIT, RATE_LIMIT_WINDOW_SECONDS
        )
    except Exception:
        # Fail open: a broken counter must not lose a real booking. See the
        # policy note above check_rate_limit (login fails closed instead).
        logger.warning("rate limit check failed for booking; continuing")
        allowed = True
    if not allowed:
        return _rate_limited()

    if is_demo():
        # Nothing is written in demo mode; the code is a sample, and the client
        # shows its demo note so nobody believes a request was saved.
        return json_response({"ok": True, "tracking_code": DEMO_CODES[0], "demo": True})

    if key:
        # A retried submit looks up its key before doing any work; a hit means
        # the first attempt already saved the booking, so return its code.
        try:
            async with SupabaseClient.from_env() as db:
                existing = await db.select(
                    "bookings",
                    {
                        "select": "tracking_code",
                        "idempotency_key": f"eq.{key}",
                        "limit": "1",
                    },
                )
        except Exception as exc:
            logger.warning("idempotency lookup failed (%s)", type(exc).__name__)
            return _server_error()
        if existing:
            return json_response(
                {"ok": True, "tracking_code": existing[0].get("tracking_code") or ""}
            )

    row = {
        "tracking_code": None,  # replaced per attempt inside create_booking_with_code
        "idempotency_key": key,
        "name": values["name"],
        "phone": values["phone"],
        "email": values["email"],
        "vehicle": values["vehicle"],
        "service": values["service"],
        "package": values["package"],
        "coating": values["coating"],
        "location_type": values["locationType"],
        "preferred_date": values["preferredDate"],
        "time_window": values["timeWindow"],
        "notes": values["notes"],
        "status": "new",
        "estimated_ready": None,
        "lang": values["lang"],
    }

    try:
        booking = await create_booking_with_code(row, idempotency_key=key)
        booking_id = booking.get("id")
        if not booking_id:
            # The row was written but PostgREST did not echo its id. Without it
            # the event row cannot be linked, so surface a clean 500 instead of
            # writing an orphan event.
            raise SupabaseError(502)
        tracking_code = booking.get("tracking_code") or ""
        async with SupabaseClient.from_env() as db:
            await db.insert(
                "booking_events",
                {
                    "booking_id": booking_id,
                    "status": "new",
                    "note": "Request received",
                    "customer_visible": True,
                    "changed_by": "system",
                },
                returning=False,
            )
    except DuplicateBooking as dup:
        # Lost the race to an identical submit: return the code that won, and
        # do not write another event row.
        return json_response({"ok": True, "tracking_code": dup.tracking_code})
    except Exception as exc:
        # Generic on purpose: the client gets no Supabase or row details.
        logger.warning("booking save failed (%s)", type(exc).__name__)
        return _server_error()

    return json_response({"ok": True, "tracking_code": tracking_code})


@app.get("/api/track/{code}")
async def track_booking(code: str, request: Request) -> JSONResponse:
    """Public tracking view for one code, with no personal fields."""
    normalized = normalize_code(code)
    if normalized is None:
        # Same body as an unknown code: do not confirm which codes exist.
        return _not_found()

    try:
        allowed = await check_rate_limit(
            "track:" + client_ip(request), TRACK_RATE_LIMIT, RATE_LIMIT_WINDOW_SECONDS
        )
    except Exception:
        # Fail open: tracking an order should not fail because the counter is
        # down. See the policy note above check_rate_limit.
        logger.warning("rate limit check failed for tracking; continuing")
        allowed = True
    if not allowed:
        return _rate_limited()

    if is_demo():
        order = _demo_orders().get(normalized)
        if order is None:
            return _not_found()
        return json_response(_tracking_payload(order, demo=True))

    try:
        async with SupabaseClient.from_env() as db:
            rows = await db.select(
                "bookings",
                {
                    "select": (
                        "id,tracking_code,name,vehicle,service,"
                        "location_type,status,estimated_ready"
                    ),
                    "tracking_code": f"eq.{normalized}",
                    "limit": "1",
                },
            )
            if not rows:
                return _not_found()
            booking = rows[0]
            events = await db.select(
                "booking_events",
                {
                    "select": "status,created_at,note",
                    "booking_id": f"eq.{booking.get('id')}",
                    "customer_visible": "eq.true",
                    "order": "created_at.asc",
                },
            )
    except Exception as exc:
        logger.warning("tracking lookup failed (%s)", type(exc).__name__)
        return _server_error()

    timeline = [
        {
            "status": event.get("status", ""),
            "at": event.get("created_at"),
            "note": event.get("note"),
        }
        for event in events
    ]
    order = {
        "tracking_code": booking.get("tracking_code") or normalized,
        "name": booking.get("name", ""),
        "vehicle": booking.get("vehicle", ""),
        "service": booking.get("service", ""),
        "location_type": booking.get("location_type", ""),
        "status": booking.get("status") or (timeline[-1]["status"] if timeline else "new"),
        "estimated_ready": booking.get("estimated_ready"),
        "timeline": timeline,
    }
    return json_response(_tracking_payload(order, demo=False))


@app.get("/api/config")
async def site_config() -> JSONResponse:
    """Small bootstrap payload for the tracking page chips."""
    demo = is_demo()
    return json_response(
        {
            "demo": demo,
            "tracking_prefix": TRACKING_PREFIX,
            "sample_codes": list(DEMO_CODES) if demo else [],
        }
    )


@app.get("/api/health")
async def health() -> JSONResponse:
    """Always 200 and always no-store: mode, table booleans and safe diagnostics.

    Only booleans and fixed words leave the server. A probe failure (missing
    table, bad key, network) is reported as false and never as an error message,
    URL or stack trace, so the payload is safe to expose publicly.

    admin_ready is true only in live mode, with JWT_SECRET set and the admins
    table answering. The admin UI reads it to label the header LIVE or DEMO and
    to tell the login page plainly when admin is not configured.
    """
    demo = is_demo()
    diagnostics = _health_diagnostics()
    tables: dict[str, bool] | None = None

    if not demo:
        tables = {name: False for name in HEALTH_TABLES}
        try:
            async with SupabaseClient.from_env() as db:
                for name in HEALTH_TABLES:
                    try:
                        await db.select(name, {"select": "*", "limit": "1"})
                        tables[name] = True
                    except Exception:
                        # Catch per table: one broken table must not hide the rest.
                        tables[name] = False
        except Exception:
            # Client construction itself can fail; every probe stays false.
            pass

    admin_ready = bool(
        not demo
        and diagnostics["env"]["JWT_SECRET"]
        and tables
        and tables.get("admins")
    )

    payload: dict[str, Any] = {
        "ok": True,
        "mode": "demo" if demo else "live",
        "tables": tables,
        "admin_ready": admin_ready,
        **diagnostics,
    }
    return json_response(payload, headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------------------
# Admin routes
# ---------------------------------------------------------------------------


def _require_admin_csrf(request: Request) -> JSONResponse | None:
    """Return 403 when an admin mutation lacks CSRF proof."""
    if not _admin_csrf_ok(request):
        return _admin_forbidden()
    return None


@app.post("/api/admin/login")
async def admin_login(request: Request) -> JSONResponse:
    """Authenticate an admin and set the session cookie."""
    csrf_error = _require_admin_csrf(request)
    if csrf_error is not None:
        return csrf_error
    config_error = _admin_config_error()
    if config_error is not None:
        return config_error

    body, body_error = await _read_json_body(request)
    if body_error is not None:
        return body_error
    assert body is not None

    email = _clean_email(body.get("email"))
    password = body.get("password") if isinstance(body.get("password"), str) else ""
    if not email or not password:
        # Generic invalid-credentials shape is not required here, but keep it simple.
        return json_response({"ok": False, "error": "invalid_credentials"}, 401)

    # Rate limit per IP+email. FAIL CLOSED on counter errors.
    limit_key = f"admin-login:{client_ip(request)}:{email}"
    allowed = await _admin_login_rate_limit(limit_key)
    if allowed is None:
        logger.warning("admin login denied because rate limit state is unavailable")
        return _rate_limited()
    if not allowed:
        return _rate_limited()

    try:
        admin = await _admin_load_by_email(email)
    except Exception as exc:
        logger.warning("admin login lookup failed (%s)", type(exc).__name__)
        return _server_error()

    # Always verify a hash to avoid timing differences between unknown/known emails.
    password_hash = str((admin or {}).get("password_hash") or _dummy_password_hash())
    valid = bool(admin) and verify_password(password_hash, password)
    if not valid:
        return json_response({"ok": False, "error": "invalid_credentials"}, 401)

    assert admin is not None
    try:
        async with SupabaseClient.from_env() as db:
            await db.update("admins", {"id": f"eq.{admin['id']}"}, {"last_login_at": _iso_timestamp(_now_utc())})
    except Exception as exc:
        # Login succeeded; do not block it on a non-critical timestamp write.
        logger.warning("admin last_login_at update failed (%s)", type(exc).__name__)

    await _admin_login_rate_limit_clear(limit_key)

    token = _issue_admin_token(admin)
    if not token:
        return _admin_not_configured()
    response = json_response(_admin_login_payload(admin))
    _set_admin_cookie(response, token, request)
    return response


@app.post("/api/admin/logout")
async def admin_logout(request: Request) -> JSONResponse:
    """Clear the admin session cookie."""
    csrf_error = _require_admin_csrf(request)
    if csrf_error is not None:
        return csrf_error
    response = json_response({"ok": True})
    _clear_admin_cookie(response, request)
    return response


@app.get("/api/admin/me")
async def admin_me(request: Request) -> JSONResponse:
    """Return the current admin session state."""
    admin = await get_admin(request)
    if isinstance(admin, JSONResponse):
        return admin
    return json_response(_admin_login_payload(admin))


@app.post("/api/admin/password")
async def admin_password(request: Request) -> JSONResponse:
    """Change the current admin password and rotate the session."""
    csrf_error = _require_admin_csrf(request)
    if csrf_error is not None:
        return csrf_error
    admin = await get_admin(request)
    if isinstance(admin, JSONResponse):
        return admin

    body, body_error = await _read_json_body(request)
    if body_error is not None:
        return body_error
    assert body is not None

    current_password = body.get("currentPassword") if isinstance(body.get("currentPassword"), str) else ""
    new_password = body.get("newPassword") if isinstance(body.get("newPassword"), str) else ""
    fields: dict[str, str] = {}
    if len(new_password) < ADMIN_PASSWORD_MIN:
        fields["newPassword"] = "too_short"
    if current_password and new_password and current_password == new_password:
        fields["newPassword"] = "same_as_current"
    if not current_password:
        fields["currentPassword"] = "required"
    if fields:
        return json_response({"ok": False, "error": "validation", "fields": fields}, 400)

    try:
        async with SupabaseClient.from_env() as db:
            rows = await db.select(
                "admins",
                {
                    "select": "id,email,password_hash,token_version,must_change_password",
                    "id": f"eq.{admin['id']}",
                    "limit": "1",
                },
            )
    except Exception as exc:
        logger.warning("admin password lookup failed (%s)", type(exc).__name__)
        return _server_error()
    if not rows:
        return _admin_unauthorized()
    current = rows[0]
    if not verify_password(str(current.get("password_hash") or ""), current_password):
        return json_response({"ok": False, "error": "invalid_password"}, 401)

    next_version = int(current.get("token_version") or 0) + 1
    try:
        async with SupabaseClient.from_env() as db:
            await db.update(
                "admins",
                {"id": f"eq.{current['id']}"},
                {
                    "password_hash": hash_password(new_password),
                    "token_version": next_version,
                    "must_change_password": False,
                },
            )
    except Exception as exc:
        logger.warning("admin password update failed (%s)", type(exc).__name__)
        return _server_error()

    updated = {
        "id": current.get("id"),
        "email": current.get("email"),
        "token_version": next_version,
        "must_change_password": False,
    }
    token = _issue_admin_token(updated)
    if not token:
        return _admin_not_configured()
    response = json_response({"ok": True})
    _set_admin_cookie(response, token, request)
    return response


@app.get("/api/admin/bookings")
async def admin_bookings(request: Request) -> JSONResponse:
    """List bookings for the admin UI."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin

    status = _text(request.query_params.get("status")).lower()
    if status and status not in ADMIN_STATUSES:
        return json_response({"ok": False, "error": "validation", "fields": {"status": "invalid"}}, 400)

    date_filter = _text(request.query_params.get("date"))
    if date_filter and _parse_iso_date(date_filter) is None:
        return json_response({"ok": False, "error": "validation", "fields": {"date": "invalid"}}, 400)

    q = _text(request.query_params.get("q"))
    try:
        page = int(request.query_params.get("page", "1"))
    except ValueError:
        page = 1
    try:
        per_page = int(request.query_params.get("perPage", "20"))
    except ValueError:
        per_page = 20
    page = max(1, page)
    per_page = min(50, max(1, per_page))
    offset = (page - 1) * per_page

    params: dict[str, str] = {
        "select": "*",
        "order": "created_at.desc",
        "limit": str(per_page + 1),
        "offset": str(offset),
    }
    if status:
        params["status"] = f"eq.{status}"
    if date_filter:
        params["preferred_date"] = f"eq.{date_filter}"
    if q:
        # PostgREST OR filter; wildcard chars are minimal-risk here because this is
        # an authenticated admin query and values are parameterized by query string.
        safe_q = q.replace(",", " ").replace("(", " ").replace(")", " ").strip()
        params["or"] = (
            f"(tracking_code.ilike.*{safe_q}*,name.ilike.*{safe_q}*,phone.ilike.*{safe_q}*)"
        )

    try:
        async with SupabaseClient.from_env() as db:
            rows = await db.select("bookings", params)
    except Exception as exc:
        logger.warning("admin bookings list failed (%s)", type(exc).__name__)
        return _server_error()

    has_more = len(rows) > per_page
    items = rows[:per_page]
    return json_response({"ok": True, "items": items, "page": page, "perPage": per_page, "hasMore": has_more})


@app.get("/api/admin/bookings/{booking_id}")
async def admin_booking_detail(booking_id: str, request: Request) -> JSONResponse:
    """Get one booking and its full event timeline."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    if not booking_id:
        return _not_found()

    try:
        async with SupabaseClient.from_env() as db:
            rows = await db.select("bookings", {"select": "*", "id": f"eq.{booking_id}", "limit": "1"})
            if not rows:
                return _not_found()
            events = await db.select(
                "booking_events",
                {
                    "select": "*",
                    "booking_id": f"eq.{booking_id}",
                    "order": "created_at.asc",
                },
            )
    except Exception as exc:
        logger.warning("admin booking detail failed (%s)", type(exc).__name__)
        return _server_error()
    return json_response({"ok": True, "booking": rows[0], "events": events})


@app.patch("/api/admin/bookings/{booking_id}")
async def admin_booking_update(booking_id: str, request: Request) -> JSONResponse:
    """Update booking status/notes and record a status event when needed."""
    csrf_error = _require_admin_csrf(request)
    if csrf_error is not None:
        return csrf_error
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin

    body, body_error = await _read_json_body(request)
    if body_error is not None:
        return body_error
    assert body is not None

    fields: dict[str, str] = {}
    updates: dict[str, Any] = {}

    has_status = "status" in body
    next_status = None
    if has_status:
        next_status = _booking_status(body.get("status"))
        if next_status is None:
            fields["status"] = "invalid"
        else:
            updates["status"] = next_status

    if "estimatedReady" in body:
        raw = body.get("estimatedReady")
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            updates["estimated_ready"] = None
        else:
            parsed = _parse_admin_date(raw)
            if parsed is None:
                fields["estimatedReady"] = "invalid"
            else:
                updates["estimated_ready"] = parsed

    if "internalNotes" in body:
        notes = body.get("internalNotes")
        if notes is None:
            updates["internal_notes"] = None
        elif not isinstance(notes, str):
            fields["internalNotes"] = "invalid"
        elif len(notes) > ADMIN_NOTES_MAX:
            fields["internalNotes"] = "too_long"
        else:
            updates["internal_notes"] = notes

    customer_note, customer_note_ok = _sanitize_customer_note(body.get("customerNote"))
    if not customer_note_ok:
        fields["customerNote"] = "invalid"
    customer_visible = body.get("customerVisible")
    if customer_visible is None:
        customer_visible_bool = True
    elif isinstance(customer_visible, bool):
        customer_visible_bool = customer_visible
    else:
        fields["customerVisible"] = "invalid"
        customer_visible_bool = True

    if fields:
        return json_response({"ok": False, "error": "validation", "fields": fields}, 400)
    if not updates and not has_status:
        # No-op updates are allowed only when there is nothing to change.
        return json_response({"ok": False, "error": "validation", "fields": {"body": "empty"}}, 400)

    try:
        async with SupabaseClient.from_env() as db:
            rows = await db.select("bookings", {"select": "*", "id": f"eq.{booking_id}", "limit": "1"})
            if not rows:
                return _not_found()
            existing = rows[0]
            previous_status = str(existing.get("status") or "")
            status_changed = has_status and next_status is not None and next_status != previous_status

            if updates:
                updates["updated_at"] = _iso_timestamp(_now_utc())
                await db.update("bookings", {"id": f"eq.{booking_id}"}, updates)

            if status_changed:
                await db.insert(
                    "booking_events",
                    {
                        "booking_id": booking_id,
                        "status": next_status,
                        "note": customer_note,
                        "customer_visible": customer_visible_bool,
                        "changed_by": str(admin.get("email") or "admin"),
                    },
                    returning=False,
                )

            updated_rows = await db.select("bookings", {"select": "*", "id": f"eq.{booking_id}", "limit": "1"})
    except Exception as exc:
        logger.warning("admin booking update failed (%s)", type(exc).__name__)
        return _server_error()

    if not updated_rows:
        return _not_found()
    return json_response({"ok": True, "booking": updated_rows[0]})


@app.get("/api/admin/summary")
async def admin_summary(request: Request) -> JSONResponse:
    """Return booking counts by status and today's new bookings."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin

    counts = {status: 0 for status in ADMIN_STATUSES}
    today = shop_today().isoformat()
    today_new = 0
    try:
        async with SupabaseClient.from_env() as db:
            rows = await db.select("bookings", {"select": "status,created_at"})
    except Exception as exc:
        logger.warning("admin summary failed (%s)", type(exc).__name__)
        return _server_error()

    for row in rows:
        status = str(row.get("status") or "")
        if status in counts:
            counts[status] += 1
        created = _parse_timestamp(row.get("created_at"))
        if status == "new" and created is not None and created.astimezone(SHOP_TZ).date().isoformat() == today:
            today_new += 1

    return json_response({"ok": True, "counts": counts, "todayNew": today_new})


# ---------------------------------------------------------------------------
# Error handling: JSON everywhere, no stack traces ever
# ---------------------------------------------------------------------------


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse | HTMLResponse:
    """Turn framework 404s and 405s into the same clean shape.

    API paths keep the JSON error contract; non-API paths get a small friendly
    HTML 404 page so the root/site surface never looks like an API error.
    """
    if exc.status_code == 405:
        headers = {}
        for name, value in (exc.headers or {}).items():
            if name.lower() == "allow":
                headers["Allow"] = value
                break
        return json_response({"ok": False, "error": "method"}, 405, headers)
    if exc.status_code == 404:
        path = request.url.path
        if path == "/api" or path.startswith("/api/"):
            return _not_found()
        return _page_not_found()
    return json_response({"ok": False, "error": "request_failed"}, exc.status_code)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Last line of defence: log the type only, return a generic 500."""
    logger.warning("unhandled api error (%s)", type(exc).__name__)
    return _server_error()
