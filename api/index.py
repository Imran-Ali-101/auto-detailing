"""Gulf Standard API — FastAPI app served by Vercel as a single function.

Routes (the function sees the full request path):

    POST /api/bookings      create a booking request, return a tracking code
    POST /api/contact       store one public contact message (privacy-minimal)
    GET  /api/track/{code}  public status for one booking, never personal data
    GET  /api/config        demo flag and sample tracking codes
    GET  /api/health        demo/live mode and a boolean per database table
    POST /api/t             privacy-safe analytics beacon (stage 1: collection)
    GET  /api/cron/analytics-purge  delete analytics older than the retention
    GET  /api/admin/analytics/*     authenticated analytics aggregates (stage 2)
    */api/admin/facebook/*        admin Meta Conversions API (send/settings/logs)
    GET  /api/gtm/config          public GTM container id (fail-closed)
    */api/admin/gtm/*             admin GTM settings and test send

Environment (read on every request, never cached at import time):

    SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY   enable saving; both required
    DEMO_MODE                                 1/true/yes/on forces demo mode
    SITE_ORIGIN                               enables CORS for the static site
    ANALYTICS_SALT                            daily salt for analytics IP/UA hashes
    CRON_SECRET                               bearer secret for the purge cron
    META_CAPI_TOKEN                           Meta Conversions API token (server only)
    GTM_API_SECRET                            GA4 Measurement Protocol secret (server only)

Missing Supabase settings put the API in demo mode, where nothing is written
and the seeded sample orders are returned instead. Public docs and the OpenAPI
schema are disabled so the function only answers the three routes above.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import logging
import os
import random
import re
import secrets
import uuid
from collections import deque
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlencode, urlparse
from zoneinfo import ZoneInfo

import httpx
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

try:
    from user_agents import parse as _parse_user_agent_string
except Exception:  # pragma: no cover - requirements.txt pins user-agents
    _parse_user_agent_string = None  # type: ignore[assignment]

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

# Public contact form. The message floor stops one-word spam while staying
# friendly; the abuse limit reuses the booking window (RATE_LIMIT_WINDOW_SECONDS).
CONTACT_NAME_MAX = 120
CONTACT_MESSAGE_MIN = 10
CONTACT_MESSAGE_MAX = 4000
CONTACT_RATE_LIMIT = 5
CONTACT_STATUSES = ("new", "read", "archived")
# Optional WhatsApp number: digits only after normalization, international
# format without the "+". Blank/absent is fine (nothing stored).
WHATSAPP_DIGITS_MIN = 7
WHATSAPP_DIGITS_MAX = 15

# Analytics (stage 1). Events older than the retention window are purged by the
# daily cron; the beacon is deliberately tiny and drops almost everything.
ANALYTICS_RETENTION_DAYS = 190
ANALYTICS_EVENTS = (
    "pageview",
    "click_call",
    "click_whatsapp",
    "quote_start",
    "quote_result",
    "booking_open",
    "booking_submit",
    "track_lookup",
)
ANALYTICS_RATE_LIMIT_PER_MINUTE = 120
ANALYTICS_RATE_WINDOW_SECONDS = 60
ANALYTICS_EXTRA_MAX_BYTES = 1024
ANALYTICS_PATH_MAX = 300
ANALYTICS_TEXT_MAX = 200

# Admin analytics ranges (stage 2). Rolling ranges are inclusive shop-local
# calendar days ending today (shop timezone): 7d/30d are exact day counts and 6m is a rolling
# 183-day window (~6 months, and inside the 190-day retention). Custom ranges
# are validated against the retention span in _analytics_range_params.
ANALYTICS_RANGES = ("7d", "30d", "6m", "custom")
ANALYTICS_DEFAULT_RANGE = "30d"
ANALYTICS_RANGE_DAYS = {"7d": 7, "30d": 30, "6m": 183}
ANALYTICS_AGGREGATE_LIMIT = 100
ANALYTICS_VISITOR_EVENTS_LIMIT = 500
ANALYTICS_FUNNEL_STEPS = (
    "visit",
    "quote_started",
    "quote_result",
    "booking_opened",
    "booking_submitted",
    "confirmed",
    "completed",
)

# Meta Conversions API (Graph API v27.0). The access token lives only in the
# META_CAPI_TOKEN environment variable: it is read on each send and is never
# logged, returned, or stored in the database.
META_GRAPH_VERSION = "v27.0"
META_GRAPH_BASE = "https://graph.facebook.com"
FB_MODES = ("off", "manual", "auto")
FB_SETTINGS_KEYS = ("fb_pixel_id", "fb_mode", "fb_test_event_code")
FB_PIXEL_RE = re.compile(r"^[0-9]{10,20}$")
FB_TEST_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{4,40}$")
FB_COOKIE_RE = re.compile(r"^[A-Za-z0-9._-]{1,200}$")
FB_USER_AGENT_MAX = 512
FB_MAX_EVENT_AGE = timedelta(days=7)
FB_HASHED_USER_DATA_KEYS = ("em", "ph", "fn", "ln", "ct", "st", "zp", "country", "external_id")
FB_MATCH_KEYS = FB_HASHED_USER_DATA_KEYS + (
    "client_ip_address",
    "client_user_agent",
    "fbp",
    "fbc",
)

# Google Tag Manager / GA4. Settings live in the settings table
# (gtm_container_id, gtm_server_url, gtm_measurement_id); the GA4 API secret
# lives only in the GTM_API_SECRET environment variable and is never stored,
# returned, or logged (responses expose api_secret_set only).
GTM_SETTINGS_KEYS = (
    "gtm_container_id",
    "gtm_server_url",
    "gtm_measurement_id",
    "gtm_server_forward",
)
GTM_CONTAINER_RE = re.compile(r"^GTM-[A-Z0-9]{4,12}$")
GTM_MEASUREMENT_RE = re.compile(r"^G-[A-Z0-9]{4,14}$")
GTM_SERVER_URL_RE = re.compile(r"^https://[^ ]{1,280}$")
GTM_DIRECT_BASE = "https://www.google-analytics.com"
GTM_FORWARD_TIMEOUT_SECONDS = 1.5
GTM_EXTRA_MAX_KEYS = 10
GTM_EXTRA_MAX_CHARS = 100

# Substrings that mark a user agent as a bot/crawler/monitor rather than a
# person. Intentionally small and maintained here; "bot" alone catches most.
BOT_UA_TOKENS = (
    "bot",
    "crawler",
    "spider",
    "slurp",
    "headless",
    "lighthouse",
    "pagespeed",
    "pingdom",
    "uptime",
    "curl",
    "wget",
    "python-requests",
    "httpx",
    "go-http-client",
    "facebookexternalhit",
    "whatsapp",
    "telegrambot",
    "discordbot",
    "googlebot",
    "bingbot",
    "yandex",
)

# Tables /api/health probes; order is stable so the payload is easy to read.
HEALTH_TABLES = (
    "bookings",
    "booking_events",
    "admins",
    "rate_limits",
    "analytics_events",
    "facebook_events",
    "settings",
)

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


def _booking_event_note(note: Any) -> str | None:
    """Booking-event note safe to store, or None for system-generated text.

    Timeline rows are labelled by status in the UI, so storing the system's
    own wording ("Moved to confirmed", "Request received", ...) only ever
    duplicates the status. Such notes are dropped at insert time.
    """
    if not isinstance(note, str):
        return None
    text = note.strip()
    if not text:
        return None
    if re.match(r"^Moved to\s", text, re.IGNORECASE):
        return None
    if text.lower() in {value.lower() for value in STATUS_NOTES.values()}:
        return None
    return text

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

# Shop timezone, read from shop.timezone in the generated site data (the
# same _SITE_DATA loader as the other site values). Missing/invalid values
# fall back to America/New_York; the fixed UTC-5 offset is only a last
# resort if even the fallback zone cannot be loaded.
SHOP_TIMEZONE_FALLBACK = "America/New_York"
_SHOP_TZ_WARNING_EMITTED = False


def _warn_invalid_shop_timezone() -> None:
    global _SHOP_TZ_WARNING_EMITTED
    if not _SHOP_TZ_WARNING_EMITTED:
        _SHOP_TZ_WARNING_EMITTED = True
        logger.warning("invalid shop timezone in site data; using America/New_York")


def _raw_shop_timezone_name(data: Any = None) -> str:
    """Configured shop timezone name from site data, or '' when unset."""
    source = _SITE_DATA if data is None else data
    if not isinstance(source, dict):
        return ""
    candidates: list[Any] = []
    shop = source.get("shop")
    if isinstance(shop, dict):
        candidates.append(shop.get("timezone"))
    candidates.extend(
        [source.get("timezone"), source.get("shopTimezone"), source.get("shop_timezone")]
    )
    for candidate in candidates:
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    return ""


def _shop_timezone_name() -> str:
    """Validated shop timezone name (fallback America/New_York, never raises)."""
    raw = _raw_shop_timezone_name()
    if not raw:
        return SHOP_TIMEZONE_FALLBACK
    try:
        ZoneInfo(raw)
    except Exception:
        _warn_invalid_shop_timezone()
        return SHOP_TIMEZONE_FALLBACK
    return raw


def _shop_timezone() -> Any:
    """The shop tzinfo, resolved from site data on every call."""
    try:
        return ZoneInfo(_shop_timezone_name())
    except Exception:  # pragma: no cover - only hit on a broken tz database
        _warn_invalid_shop_timezone()
        return timezone(timedelta(hours=-5))


SHOP_TIMEZONE = _shop_timezone()
SHOP_TZ = SHOP_TIMEZONE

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
            "ANALYTICS_SALT": bool(_clean_env(os.environ.get("ANALYTICS_SALT", ""))),
            "CRON_SECRET": bool(_clean_env(os.environ.get("CRON_SECRET", ""))),
            "META_CAPI_TOKEN": bool(_clean_env(os.environ.get("META_CAPI_TOKEN", ""))),
            "GTM_API_SECRET": bool(_clean_env(os.environ.get("GTM_API_SECRET", ""))),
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
    """Today in the shop timezone, not as UTC sees it."""
    return _now_utc().astimezone(_shop_timezone()).date()


def _shop_day_bounds_utc(day: date, tz: Any = None) -> tuple[datetime, datetime]:
    """UTC [start, end) instants for one shop-local calendar day.

    Mirrors the SQL range bounds ((day)::timestamp AT TIME ZONE shop_tz):
    DST transition days come out 23 or 25 hours long.
    """
    zone = tz if tz is not None else _shop_timezone()
    next_day = day + timedelta(days=1)
    start = datetime(day.year, day.month, day.day, tzinfo=zone)
    end = datetime(next_day.year, next_day.month, next_day.day, tzinfo=zone)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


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


def contact_whatsapp(raw: Any) -> tuple[str | None, bool]:
    """Normalize the optional WhatsApp number from the contact form.

    Returns (digits or None, valid). An absent, non-string or blank value means
    "no number" (None, True) so the message still saves. Anything present is
    stripped of spaces, dashes, dots and parentheses; at most one leading "+"
    is allowed. What remains must be 7-15 ASCII digits, otherwise the value is
    invalid. Only the digits are returned for storage, so "+1 (813) 555-0123"
    becomes "18135550123".
    """
    if not isinstance(raw, str):
        return None, True
    text = raw.strip()
    if not text:
        return None, True
    if text.startswith("+"):
        text = text[1:]
    digits = re.sub(r"[\s().\-]", "", text)
    if not re.fullmatch(r"[0-9]{%d,%d}" % (WHATSAPP_DIGITS_MIN, WHATSAPP_DIGITS_MAX), digits):
        return None, False
    return digits, True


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

    async def rpc(self, name: str, params: dict[str, Any] | None = None) -> Any:
        """POST /rest/v1/rpc/<name> with a JSON body of named arguments.

        Same auth and error handling as every other call (see _request): the
        service role key travels in headers only, and a failure raises
        SupabaseError carrying the status/code, never the response body. The
        function name is interpolated into the path, so it is restricted to a
        plain SQL identifier; callers pass internal constants, never user
        input. Parameter values go in the JSON body (parameterized by
        PostgREST), never string-built into SQL.
        """
        if not re.fullmatch(r"[a-z_][a-z0-9_]*", name or ""):
            raise SupabaseError(400)
        return await self._request("POST", f"rpc/{name}", body=params or {})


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

    # Optional analytics visitor link. Absent/empty means "no visitor"; any
    # other present value must be a real UUID or the booking is rejected.
    visitor_raw = body.get("visitor_id", body.get("visitorId"))
    visitor_id: str | None = None
    if visitor_raw is None or (isinstance(visitor_raw, str) and not visitor_raw.strip()):
        visitor_id = None
    elif not isinstance(visitor_raw, str):
        fields["visitor_id"] = "invalid"
    else:
        try:
            visitor_id = str(uuid.UUID(visitor_raw.strip()))
        except ValueError:
            fields["visitor_id"] = "invalid"

    # Optional Meta/marketing metadata. Unlike the fields above these never
    # reject a booking: a malformed value is simply ignored (treated absent).
    marketing_raw = body.get("marketing_consent", False)
    marketing_consent = marketing_raw is True
    fb_event_id = _analytics_uuid(body.get("fb_event_id"))
    fbp = _fb_clean_cookie(body.get("fbp"))
    fbc = _fb_clean_cookie(body.get("fbc"))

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
        "visitor_id": visitor_id,
        "marketing_consent": marketing_consent,
        "fb_event_id": fb_event_id,
        "fbp": fbp,
        "fbc": fbc,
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
# Analytics helpers (stage 1: collection)
#
# Privacy rules baked in here: the full IP and the raw UA are never stored,
# returned or logged. Only a masked IP and a daily-salted hash of each leave
# this process. The salt itself is read from ANALYTICS_SALT on every call and
# is never logged.
# ---------------------------------------------------------------------------


def _analytics_no_content() -> Response:
    """204 with no body: the beacon's answer for accepted and dropped alike."""
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


def _is_bot_ua(user_agent: Any) -> bool:
    """True when a user-agent string matches the maintained bot token list."""
    ua = _text(user_agent).lower()
    if not ua:
        return False
    return any(token in ua for token in BOT_UA_TOKENS)


def _is_prefetch_request(source: Any) -> bool:
    """True for prefetch requests (Sec-Purpose/Purpose/X-Moz say "prefetch").

    Accepts a Request or any mapping with a ``.get`` like headers.
    """
    headers = getattr(source, "headers", source)
    try:
        for name in ("sec-purpose", "purpose", "x-moz"):
            value = _text(headers.get(name, "")).lower()
            if "prefetch" in value:
                return True
    except Exception:
        return False
    return False


def _mask_ip(raw: Any) -> str:
    """Mask an IP for storage: IPv4 zeroes the last octet, IPv6 keeps /48.

    Invalid input (including empty and "unknown") returns ''.
    """
    text = _text(raw).split("%", 1)[0]  # drop any IPv6 zone id
    if not text:
        return ""
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return ""
    if isinstance(address, ipaddress.IPv4Address):
        return str(ipaddress.IPv4Address(int(address) & 0xFFFFFF00))
    keep48 = ((1 << 128) - 1) ^ ((1 << 80) - 1)
    return ipaddress.IPv6Address(int(address) & keep48).compressed


def _analytics_client_ip(request: Request) -> str:
    """Client IP for analytics: first XFF hop, then X-Real-IP, then the peer."""
    forwarded = request.headers.get("x-forwarded-for", "")
    first = forwarded.split(",")[0].strip()
    if first:
        return first
    real_ip = _text(request.headers.get("x-real-ip", ""))
    if real_ip:
        return real_ip
    if request.client and request.client.host:
        return request.client.host
    return ""


def _analytics_daily_salt(day: date | datetime | None = None) -> str:
    """SHA-256 of "ANALYTICS_SALT:YYYY-MM-DD" for one day.

    ``day`` may be a date or datetime; omitting it uses today (UTC). Passing
    an explicit day lets a caller derive yesterday's salt too (e.g. for
    sessions that straddle midnight) without ever storing the salt itself.
    """
    if day is None:
        day_value = _now_utc().date()
    elif isinstance(day, datetime):
        day_value = day.date()
    else:
        day_value = day
    secret = _clean_env(os.environ.get("ANALYTICS_SALT", ""))
    if not secret:
        # Never hash with an empty secret: callers store no hash at all.
        return ""
    return hashlib.sha256(f"{secret}:{day_value.isoformat()}".encode("utf-8")).hexdigest()


def _analytics_hash(value: Any, day: date | datetime | None = None) -> str:
    """Daily-salted SHA-256 of a value (IP or UA).

    Returns '' for empty input or when ANALYTICS_SALT is unset/empty.
    """
    text = value if isinstance(value, str) else ""
    if not text:
        return ""
    salt = _analytics_daily_salt(day)
    if not salt:
        return ""
    return hashlib.sha256(f"{salt}:{text}".encode("utf-8")).hexdigest()


def _parse_user_agent(user_agent: Any) -> dict[str, Any]:
    """Browser/OS/device from the maintained `user-agents` package.

    Never a hand-written UA parser: when the package (or the string) is
    unavailable the result is simply unknown/other.
    """
    fallback: dict[str, Any] = {
        "browser": None,
        "browser_version": None,
        "os": None,
        "device": "other",
    }
    ua_text = _text(user_agent)
    if not ua_text or _parse_user_agent_string is None:
        return fallback
    try:
        parsed = _parse_user_agent_string(ua_text)
    except Exception:
        return fallback

    def _family(obj: Any) -> str | None:
        family = _text(getattr(obj, "family", ""))
        if not family or family.lower() == "other":
            return None
        return family[:100]

    browser_family = _family(getattr(parsed, "browser", None))
    version_parts = [
        str(part)
        for part in (getattr(getattr(parsed, "browser", None), "version", ()) or ())
        if part is not None and str(part) != ""
    ]
    browser_version = ".".join(version_parts)[:100] or None
    if getattr(parsed, "is_mobile", False):
        device = "mobile"
    elif getattr(parsed, "is_tablet", False):
        device = "tablet"
    elif getattr(parsed, "is_desktop", False) or getattr(parsed, "is_pc", False):
        device = "desktop"
    else:
        device = "other"
    return {
        "browser": browser_family,
        "browser_version": browser_version,
        "os": _family(getattr(parsed, "os", None)),
        "device": device,
    }


def _parse_coordinate(raw: Any, low: float, high: float) -> float | None:
    """A rounded (2dp) latitude/longitude, or None when missing/out of range."""
    try:
        value = float(_text(raw))
    except (TypeError, ValueError):
        return None
    if not (low <= value <= high):
        return None
    return round(value, 2)


def _analytics_geo(request: Request) -> dict[str, Any]:
    """Geolocation from Vercel headers only; missing headers become None.

    The city header is RFC 3986 URL-encoded by Vercel, so it is decoded here.
    """
    headers = getattr(request, "headers", {}) or {}

    def _header(name: str) -> str | None:
        value = _text(headers.get(name, ""))
        return value[:100] or None

    city_raw = _text(headers.get("x-vercel-ip-city", ""))
    city = unquote(city_raw).strip()[:100] if city_raw else None
    region_raw = _text(headers.get("x-vercel-ip-country-region", ""))
    region = unquote(region_raw).strip()[:100] if region_raw else None
    return {
        "country": _header("x-vercel-ip-country"),
        "region": region or None,
        "city": city or None,
        "lat": _parse_coordinate(headers.get("x-vercel-ip-latitude", ""), -90.0, 90.0),
        "lng": _parse_coordinate(headers.get("x-vercel-ip-longitude", ""), -180.0, 180.0),
        "tz": _header("x-vercel-ip-timezone"),
    }


# In-memory analytics rate limit. This is best effort ONLY: serverless
# instances do not share memory, so 120/min/IP is enforced per warm instance,
# not globally. It slows a runaway beacon; it is not a strict quota (that
# belongs at the edge). The buckets hold timestamps, never anything written
# to the database or logs.
_ANALYTICS_RATE_BUCKETS: dict[str, deque[datetime]] = {}


def _analytics_rate_limit_allowed(key: str, *, now: datetime | None = None) -> bool:
    """Sliding-window check: at most 120 events/minute for one key."""
    moment = now or _now_utc()
    bucket_key = key or "unknown"
    bucket = _ANALYTICS_RATE_BUCKETS.setdefault(bucket_key, deque())
    cutoff = moment - timedelta(seconds=ANALYTICS_RATE_WINDOW_SECONDS)
    while bucket and bucket[0] <= cutoff:
        bucket.popleft()
    if len(bucket) >= ANALYTICS_RATE_LIMIT_PER_MINUTE:
        return False
    bucket.append(moment)
    if len(_ANALYTICS_RATE_BUCKETS) > 10000:  # bound a long-lived warm instance
        for stale, stamps in list(_ANALYTICS_RATE_BUCKETS.items()):
            while stamps and stamps[0] <= cutoff:
                stamps.popleft()
            if not stamps:
                del _ANALYTICS_RATE_BUCKETS[stale]
    return True


def _reset_analytics_rate_limit() -> None:
    """Clear the in-memory buckets (used by tests)."""
    _ANALYTICS_RATE_BUCKETS.clear()


def _analytics_consent_granted(value: Any) -> bool:
    """True only when consent is explicitly granted (True or "granted")."""
    if value is True:
        return True
    if isinstance(value, str):
        return value.strip().lower() == "granted"
    if isinstance(value, dict):
        if value.get("granted") is True or value.get("analytics") is True:
            return True
        status = value.get("status")
        return isinstance(status, str) and status.strip().lower() == "granted"
    return False


def _analytics_origin_allowed(request: Request) -> bool:
    """Same-origin check: the request's own origin or SITE_ORIGIN."""
    origin = _text(request.headers.get("origin", "")).rstrip("/")
    if not origin:
        return False
    allowed = {f"{request.url.scheme}://{request.url.netloc}".rstrip("/").lower()}
    configured = _clean_env(os.environ.get("SITE_ORIGIN", "")).rstrip("/")
    if configured:
        allowed.add(configured.lower())
    return origin.lower() in allowed


def _referrer_host(referrer: Any) -> str | None:
    """Host only from a referrer URL, or None when there is none."""
    text = _text(referrer)
    if not text:
        return None
    try:
        host = urlparse(text).hostname
    except ValueError:
        return None
    return host.lower()[:ANALYTICS_TEXT_MAX] if host else None


def _utm_field(values: dict[str, Any], *names: str) -> str | None:
    for name in names:
        raw = values.get(name)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()[:ANALYTICS_TEXT_MAX]
    return None


def _analytics_utm(utm_raw: Any, referrer: str) -> tuple[str | None, str | None, str | None]:
    """UTM source/medium/campaign from the body utm object or referrer query."""
    source = medium = campaign = None
    if isinstance(utm_raw, dict):
        source = _utm_field(utm_raw, "utm_source", "source")
        medium = _utm_field(utm_raw, "utm_medium", "medium")
        campaign = _utm_field(utm_raw, "utm_campaign", "campaign")
    if referrer and (source is None or medium is None or campaign is None):
        try:
            query = parse_qs(urlparse(referrer).query)
        except ValueError:
            query = {}

        def _from_query(name: str) -> str | None:
            values = query.get(name) or []
            for value in values:
                if isinstance(value, str) and value.strip():
                    return value.strip()[:ANALYTICS_TEXT_MAX]
            return None

        source = source or _from_query("utm_source")
        medium = medium or _from_query("utm_medium")
        campaign = campaign or _from_query("utm_campaign")
    return source, medium, campaign


def _analytics_uuid(value: Any) -> str | None:
    """Normalised UUID string, or None for anything that is not a UUID."""
    if not isinstance(value, str):
        return None
    try:
        return str(uuid.UUID(value.strip()))
    except ValueError:
        return None


def _analytics_lang(request: Request, body: dict[str, Any]) -> str | None:
    """Body lang first, then the first Accept-Language token."""
    text = _text(body.get("lang"))
    if not text:
        try:
            text = _text(request.headers.get("accept-language", ""))
            text = text.split(",")[0].split(";")[0].strip()
        except Exception:
            text = ""
    return text[:35] or None


# Friendly aliases so callers/tests do not need to guess the private names.
is_bot_ua = _is_bot_ua
_is_prefetch = _is_prefetch_request
_daily_salt = _analytics_daily_salt


# ---------------------------------------------------------------------------
# Facebook / Meta Conversions API
#
# Pure normalization and hashing first (unit-tested), then settings access,
# the raw Graph sender, and one attempt orchestrator shared by the auto
# booking flow and the manual admin send. The token is read from the
# environment on each send and never logged or returned; only the hashed
# payload (plus event meta) is written to the facebook_events log.
# ---------------------------------------------------------------------------


def _fb_clean_cookie(value: Any) -> str | None:
    """Clean an _fbp/_fbc cookie value, or None when it is not safe to store."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or len(text) > 200 or not FB_COOKIE_RE.fullmatch(text):
        return None
    return text


def _fb_norm_email(value: Any) -> str:
    return _text(value).lower()


def _fb_norm_phone(value: Any) -> str:
    digits = re.sub(r"[^0-9]", "", _text(value))
    if len(digits) == 10:
        return "1" + digits
    return digits


def _fb_split_name(full_name: Any) -> tuple[str, str]:
    """(first, last) lower-cased words with punctuation removed."""
    cleaned = "".join(ch for ch in _text(full_name).lower() if ch.isalnum() or ch.isspace())
    words = cleaned.split()
    if not words:
        return "", ""
    if len(words) == 1:
        return words[0], ""
    return words[0], words[-1]


def _fb_norm_city(value: Any) -> str:
    return "".join(ch for ch in _text(value).lower() if ch.isalnum())


def _fb_norm_state(value: Any) -> str:
    letters = [ch for ch in _text(value).lower() if ch.isalpha()]
    return "".join(letters[:2])


def _fb_norm_zip(value: Any) -> str:
    return re.sub(r"[^0-9]", "", _text(value))[:5]


def _fb_norm_country(value: Any) -> str:
    letters = [ch for ch in _text(value).lower() if ch.isalpha()]
    return "".join(letters[:2]) or "us"


def _fb_sha256(value: Any) -> str:
    """SHA-256 hex of an already-normalized value, or '' when empty."""
    text = value if isinstance(value, str) else ""
    if not text:
        return ""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _fb_build_user_data(
    booking: dict[str, Any],
    *,
    client_ip_address: Any = None,
    client_user_agent: Any = None,
    fbp: Any = None,
    fbc: Any = None,
) -> dict[str, Any]:
    """Meta user_data: hashed match fields plus raw ip/ua/fbp/fbc, gaps omitted."""
    source = booking if isinstance(booking, dict) else {}
    data: dict[str, Any] = {}

    def _add_hashed(key: str, normalized: str) -> None:
        hashed = _fb_sha256(normalized)
        if hashed:
            data[key] = hashed

    _add_hashed("em", _fb_norm_email(source.get("email")))
    _add_hashed("ph", _fb_norm_phone(source.get("phone")))
    first_name, last_name = _fb_split_name(source.get("name"))
    _add_hashed("fn", first_name)
    _add_hashed("ln", last_name)
    _add_hashed("ct", _fb_norm_city(source.get("city")))
    _add_hashed("st", _fb_norm_state(source.get("state")))
    _add_hashed("zp", _fb_norm_zip(source.get("zip") or source.get("zip_code") or source.get("postal_code")))
    _add_hashed("country", _fb_norm_country(source.get("country")))
    external_raw = source.get("visitor_id") or source.get("tracking_code") or ""
    _add_hashed("external_id", str(external_raw).strip().lower() if external_raw else "")

    ip_value = client_ip_address if client_ip_address is not None else source.get("client_ip")
    ip_text = _text(ip_value)
    if ip_text and ip_text.lower() != "unknown":
        data["client_ip_address"] = ip_text
    ua_value = client_user_agent if client_user_agent is not None else source.get("client_user_agent")
    ua_text = _text(ua_value)[:FB_USER_AGENT_MAX]
    if ua_text:
        data["client_user_agent"] = ua_text
    for key, raw in (("fbp", fbp if fbp is not None else source.get("fbp")), ("fbc", fbc if fbc is not None else source.get("fbc"))):
        cookie = _fb_clean_cookie(raw)
        if cookie:
            data[key] = cookie
    return data


_fb_user_data = _fb_build_user_data


def _fb_build_event(
    event_name: str,
    booking: dict[str, Any] | None,
    *,
    event_time: int,
    event_id: str,
    event_source_url: str,
    client_ip_address: Any = None,
    client_user_agent: Any = None,
    fbp: Any = None,
    fbc: Any = None,
    custom_data: dict[str, Any] | None = None,
    user_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One Conversions API event (Lead by default via _fb_build_lead_event)."""
    if user_data is None:
        user_data = _fb_build_user_data(
            booking or {},
            client_ip_address=client_ip_address,
            client_user_agent=client_user_agent,
            fbp=fbp,
            fbc=fbc,
        )
    return {
        "event_name": event_name,
        "event_time": int(event_time),
        "event_id": event_id,
        "action_source": "website",
        "event_source_url": event_source_url,
        "user_data": user_data,
        "custom_data": dict(custom_data or {}),
    }


def _fb_build_lead_event(
    booking: dict[str, Any],
    *,
    event_time: int,
    event_id: str,
    event_source_url: str,
    client_ip_address: Any = None,
    client_user_agent: Any = None,
    fbp: Any = None,
    fbc: Any = None,
) -> dict[str, Any]:
    return _fb_build_event(
        "Lead",
        booking,
        event_time=event_time,
        event_id=event_id,
        event_source_url=event_source_url,
        client_ip_address=client_ip_address,
        client_user_agent=client_user_agent,
        fbp=fbp,
        fbc=fbc,
        custom_data={"content_name": "booking", "currency": "usd"},
    )


def _fb_log_payload(event: dict[str, Any]) -> dict[str, Any]:
    """Log-safe payload: event meta plus hashed user_data only, never raw PII."""
    user_data = event.get("user_data") if isinstance(event.get("user_data"), dict) else {}
    return {
        "event_name": event.get("event_name", ""),
        "event_time": event.get("event_time"),
        "action_source": event.get("action_source", "website"),
        "event_source_url": event.get("event_source_url", ""),
        "user_data": {key: user_data[key] for key in FB_HASHED_USER_DATA_KEYS if key in user_data},
        "custom_data": event.get("custom_data") or {},
    }


def _fb_data_quality(booking: dict[str, Any]) -> int:
    """0-100 integer: share of Meta match params present for this booking."""
    user_data = _fb_build_user_data(booking or {})
    present = sum(1 for key in FB_MATCH_KEYS if key in user_data)
    return int(round(100 * present / len(FB_MATCH_KEYS)))


def _fb_token() -> str:
    """The Conversions API token from the environment (never logged/returned)."""
    return _clean_env(os.environ.get("META_CAPI_TOKEN", ""))


def _fb_event_source_url(request: Request) -> str:
    return _admin_origin(request) + "/booking.html"


async def _fb_fetch_settings(db: SupabaseClient) -> dict[str, str]:
    """Read the three fb_* settings keys; unknown modes fall back to 'off'."""
    rows = await db.select(
        "settings",
        {
            "select": "key,value",
            "key": "in.(fb_pixel_id,fb_mode,fb_test_event_code)",
        },
    )
    values: dict[str, str] = {}
    for row in rows:
        if isinstance(row, dict) and _text(row.get("key")) in FB_SETTINGS_KEYS:
            values[_text(row.get("key"))] = _text(row.get("value"))
    mode = values.get("fb_mode", "").lower()
    return {
        "pixel_id": values.get("fb_pixel_id", ""),
        "mode": mode if mode in FB_MODES else "off",
        "test_event_code": values.get("fb_test_event_code", ""),
    }


async def _fb_public_pixel_id() -> str:
    """Pixel id for the public site, fail-closed to '' on any problem.

    Demo mode (no Supabase settings) and database errors both return '' so
    the public page keeps working and simply loads no pixel.
    """
    if is_demo():
        return ""
    try:
        async with SupabaseClient.from_env() as db:
            settings = await _fb_fetch_settings(db)
    except Exception as exc:
        logger.warning("facebook public config failed (%s)", type(exc).__name__)
        return ""
    return _text(settings.get("pixel_id"))


async def _fb_save_settings(db: SupabaseClient, values: dict[str, str]) -> None:
    """Upsert the three fb_* settings keys by select-then-insert/update."""
    now = _iso_timestamp(_now_utc())
    stored = {
        "fb_pixel_id": values.get("pixel_id", ""),
        "fb_mode": values.get("mode", "off"),
        "fb_test_event_code": values.get("test_event_code", ""),
    }
    for key, value in stored.items():
        existing = await db.select(
            "settings",
            {"select": "key", "key": f"eq.{key}", "limit": "1"},
        )
        if existing:
            await db.update("settings", {"key": f"eq.{key}"}, {"value": value, "updated_at": now})
        else:
            await db.insert(
                "settings",
                {"key": key, "value": value, "updated_at": now},
                returning=False,
            )


def _fb_is_too_old(created_at: Any, *, now: datetime | None = None) -> bool:
    """True when a booking timestamp is more than 7 days in the past."""
    parsed = _parse_timestamp(created_at) if isinstance(created_at, str) else None
    if parsed is None and isinstance(created_at, datetime):
        parsed = created_at
    if parsed is None:
        return False
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed < (now or _now_utc()) - FB_MAX_EVENT_AGE


def _fb_meta_response(parsed: Any) -> dict[str, Any]:
    if not isinstance(parsed, dict):
        return {}
    response: dict[str, Any] = {}
    if "events_received" in parsed:
        response["events_received"] = _int_or_zero(parsed.get("events_received"))
    trace = _text(parsed.get("fbtrace_id"))
    if trace:
        response["fbtrace_id"] = trace[:200]
    return response


async def _fb_send_event(
    event: dict[str, Any],
    pixel_id: Any,
    token: Any,
    test_event_code: Any = None,
) -> tuple[str, dict[str, Any], str]:
    """Send one event to Meta. Returns (status, response, error_text).

    Status is 'sent' or 'failed'; the error text is short (HTTP status plus
    Meta's message, token-scrubbed) and the token is never logged or echoed.
    No retries: callers decide whether a later manual retry is wanted.
    """
    pixel = _text(pixel_id)
    clean_token = _clean_env(token if isinstance(token, str) else "")
    code = _text(test_event_code)
    if not pixel or not clean_token:
        return "failed", {}, "not_configured"
    body: dict[str, Any] = {"data": [event], "access_token": clean_token}
    if code:
        body["test_event_code"] = code
    url = f"{META_GRAPH_BASE}/{META_GRAPH_VERSION}/{pixel}/events"
    try:
        # Awaited on purpose: Vercel's Python runtime may not run work after the response is sent.
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.post(url, json=body)
    except Exception as exc:
        return "failed", {}, f"network:{type(exc).__name__}"

    try:
        parsed = response.json()
    except Exception:
        parsed = None
    meta_response = _fb_meta_response(parsed)
    status_code = int(getattr(response, "status_code", 0) or 0)
    if 200 <= status_code < 300:
        received = meta_response.get("events_received")
        if received is None or received > 0:
            return "sent", meta_response, ""
        return "failed", meta_response, f"http_{status_code}:events_received_0"
    message = ""
    if isinstance(parsed, dict):
        error_obj = parsed.get("error")
        if isinstance(error_obj, dict):
            message = _text(error_obj.get("message"))
        elif error_obj is not None:
            message = _text(error_obj)
    if clean_token and clean_token in message:
        message = message.replace(clean_token, "[redacted]")
    error_text = f"http_{status_code}: {message}" if message else f"http_{status_code}"
    return "failed", meta_response, error_text.strip()[:300]


async def _fb_attempt_booking_event(
    booking: dict[str, Any],
    *,
    pixel_id: str,
    token: str,
    test_event_code: str | None = None,
    event_source_url: str,
) -> dict[str, Any]:
    """Send (or skip, when too old) the Lead event for one booking, logging it.

    Persists the event_id before sending and the outcome afterwards, so a
    manual retry reuses the same dedupe id. Raises only on DB failures; Meta
    failures are returned as a 'failed' result.
    """
    booking_id = str(booking.get("id") or "")
    created_raw = booking.get("created_at")
    created = _parse_timestamp(created_raw) if isinstance(created_raw, str) else None
    event = _fb_build_lead_event(
        booking,
        event_time=int((created or _now_utc()).timestamp()),
        event_id=_text(booking.get("fb_event_id")),
        event_source_url=event_source_url,
        client_ip_address=booking.get("client_ip"),
        client_user_agent=booking.get("client_user_agent"),
        fbp=booking.get("fbp"),
        fbc=booking.get("fbc"),
    )
    if _fb_is_too_old(created_raw):
        async with SupabaseClient.from_env() as db:
            await db.update(
                "bookings",
                {"id": f"eq.{booking_id}"},
                {"fb_status": "skipped", "fb_last_error": "too_old", "fb_sent_at": None},
            )
            await db.insert(
                "facebook_events",
                {
                    "booking_id": booking_id or None,
                    "event_name": "Lead",
                    "event_id": _text(booking.get("fb_event_id")) or None,
                    "source": "server",
                    "status": "skipped",
                    "payload": _fb_log_payload(event),
                    "response": {},
                    "error": "too_old",
                },
                returning=False,
            )
        return {
            "booking_id": booking_id,
            "status": "skipped",
            "error": "too_old",
            "event_id": _text(booking.get("fb_event_id")),
            "response": {},
        }

    event_id = _text(event.get("event_id"))
    if not event_id:
        event_id = str(uuid.uuid4())
        event["event_id"] = event_id
        try:
            async with SupabaseClient.from_env() as db:
                await db.update(
                    "bookings",
                    {"id": f"eq.{booking_id}"},
                    {"fb_event_id": event_id},
                )
        except Exception as exc:
            # The outcome update below carries the same id; do not lose the send.
            logger.warning("facebook event_id persist failed (%s)", type(exc).__name__)

    status, meta_response, error = await _fb_send_event(
        event, pixel_id, token, test_event_code
    )
    async with SupabaseClient.from_env() as db:
        await db.update(
            "bookings",
            {"id": f"eq.{booking_id}"},
            {
                "fb_event_id": event_id,
                "fb_status": status,
                "fb_last_error": error or None,
                "fb_sent_at": _iso_timestamp(_now_utc()) if status == "sent" else None,
            },
        )
        await db.insert(
            "facebook_events",
            {
                "booking_id": booking_id or None,
                "event_name": "Lead",
                "event_id": event_id,
                "source": "server",
                "status": status,
                "payload": _fb_log_payload(event),
                "response": meta_response,
                "error": error or None,
            },
            returning=False,
        )
    return {
        "booking_id": booking_id,
        "status": status,
        "error": error or None,
        "event_id": event_id,
        "response": meta_response,
    }


async def _fb_maybe_auto_send(
    values: dict[str, Any], booking: dict[str, Any], request: Request
) -> dict[str, Any] | None:
    """Auto-mode send after a booking save; None when auto-send is not armed."""
    if is_demo() or not values.get("marketing_consent"):
        return None
    async with SupabaseClient.from_env() as db:
        settings = await _fb_fetch_settings(db)
    token = _fb_token()
    if settings["mode"] != "auto" or not settings["pixel_id"] or not token:
        return None
    event_booking = {
        "id": booking.get("id"),
        "tracking_code": booking.get("tracking_code") or "",
        "created_at": booking.get("created_at"),
        "name": values.get("name", ""),
        "email": values.get("email") or "",
        "phone": values.get("phone", ""),
        "city": values.get("city", ""),
        "state": values.get("state", ""),
        "zip": values.get("zip", ""),
        "country": values.get("country", ""),
        "visitor_id": values.get("visitor_id"),
        "fb_event_id": values.get("fb_event_id"),
        "fbp": values.get("fbp"),
        "fbc": values.get("fbc"),
        "client_ip": booking.get("client_ip") or client_ip(request),
        "client_user_agent": booking.get("client_user_agent")
        or (_text(request.headers.get("user-agent", ""))[:FB_USER_AGENT_MAX] or None),
    }
    return await _fb_attempt_booking_event(
        event_booking,
        pixel_id=settings["pixel_id"],
        token=token,
        test_event_code=settings["test_event_code"] or None,
        event_source_url=_fb_event_source_url(request),
    )


# ---------------------------------------------------------------------------
# Google Tag Manager / GA4 forwarding
#
# Settings live in the settings table (gtm_container_id, gtm_server_url,
# gtm_measurement_id). The GA4 API secret is read from GTM_API_SECRET on
# each forward and never stored, returned, or logged (the collect URL
# carries it, so it is never included in a log line or error text).
# ---------------------------------------------------------------------------


def _gtm_api_secret() -> str:
    """The GA4 Measurement Protocol secret from the environment."""
    return _clean_env(os.environ.get("GTM_API_SECRET", ""))


def _gtm_server_forward_value(value: Any) -> bool:
    """Parse a stored/ supplied gtm_server_forward value; default is off."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1")
    return False


async def _gtm_fetch_settings(db: SupabaseClient) -> dict[str, Any]:
    """Read the gtm_* settings keys (server_url trimmed, server_forward bool)."""
    rows = await db.select(
        "settings",
        {
            "select": "key,value",
            "key": "in.(gtm_container_id,gtm_server_url,gtm_measurement_id,gtm_server_forward)",
        },
    )
    values: dict[str, str] = {}
    for row in rows:
        if isinstance(row, dict) and _text(row.get("key")) in GTM_SETTINGS_KEYS:
            values[_text(row.get("key"))] = _text(row.get("value"))
    return {
        "container_id": values.get("gtm_container_id", ""),
        "server_url": values.get("gtm_server_url", "").rstrip("/"),
        "measurement_id": values.get("gtm_measurement_id", ""),
        "server_forward": _gtm_server_forward_value(values.get("gtm_server_forward", "")),
    }


async def _gtm_save_settings(db: SupabaseClient, values: dict[str, Any]) -> None:
    """Upsert the gtm_* settings keys by select-then-insert/update."""
    now = _iso_timestamp(_now_utc())
    stored = {
        "gtm_container_id": values.get("container_id", ""),
        "gtm_server_url": values.get("server_url", "").rstrip("/"),
        "gtm_measurement_id": values.get("measurement_id", ""),
        "gtm_server_forward": "true" if _gtm_server_forward_value(values.get("server_forward")) else "false",
    }
    for key, value in stored.items():
        existing = await db.select(
            "settings",
            {"select": "key", "key": f"eq.{key}", "limit": "1"},
        )
        if existing:
            await db.update("settings", {"key": f"eq.{key}"}, {"value": value, "updated_at": now})
        else:
            await db.insert(
                "settings",
                {"key": key, "value": value, "updated_at": now},
                returning=False,
            )


async def _gtm_public_container_id() -> str:
    """Container id for the public site, fail-closed to '' on any problem."""
    if is_demo():
        return ""
    try:
        async with SupabaseClient.from_env() as db:
            settings = await _gtm_fetch_settings(db)
    except Exception as exc:
        logger.warning("gtm public config failed (%s)", type(exc).__name__)
        return ""
    return _text(settings.get("container_id"))


def _gtm_endpoint(settings: dict[str, Any]) -> str:
    """GA4 collect URL: GTM server container path, or direct GA4 otherwise."""
    query = urlencode(
        {
            "measurement_id": _text(settings.get("measurement_id")),
            "api_secret": _gtm_api_secret(),
        }
    )
    server_url = _text(settings.get("server_url")).rstrip("/")
    if server_url:
        return f"{server_url}/g/collect?{query}"
    return f"{GTM_DIRECT_BASE}/mp/collect?{query}"


def _gtm_ga4_payload(event_row: dict[str, Any]) -> dict[str, Any]:
    """GA4 Measurement Protocol payload for one stored analytics event.

    Only page/engagement/UTM facts and flattened scalar extras travel:
    never ip_override, a full IP, a raw user agent, email, phone, or hashed
    match data. GA4 may still geolocate from the request IP, so the
    explicit user_location below is what keeps reports correct.
    """
    visitor_id = _text(event_row.get("visitor_id"))
    session_id = _text(event_row.get("session_id"))
    client_id = visitor_id or (f"anon-{session_id}" if session_id else "anon")
    event_name = _text(event_row.get("event"))
    mapped_name = "page_view" if event_name == "pageview" else event_name

    explicit_location = _text(event_row.get("page_location"))
    if explicit_location:
        page_location = explicit_location
    else:
        base = _clean_env(os.environ.get("SITE_ORIGIN", "")).rstrip("/")
        page_location = base + _text(event_row.get("path"))

    params: dict[str, Any] = {
        "session_id": session_id,
        "page_location": page_location,
        "page_referrer": _text(event_row.get("referrer_host")),
        "language": _text(event_row.get("lang")),
        "engagement_time_msec": 1,
    }
    for row_key, param_key in (
        ("utm_source", "source"),
        ("utm_medium", "medium"),
        ("utm_campaign", "campaign"),
    ):
        utm_value = _text(event_row.get(row_key))
        if utm_value:
            params[param_key] = utm_value

    extra = event_row.get("extra")
    if isinstance(extra, dict):
        included = 0
        for key, value in extra.items():
            if included >= GTM_EXTRA_MAX_KEYS:
                break
            if not isinstance(key, str) or not key:
                continue
            if isinstance(value, bool) or isinstance(value, (int, float)):
                params[key] = value
                included += 1
            elif isinstance(value, str):
                params[key] = value[:GTM_EXTRA_MAX_CHARS]
                included += 1
            # Nested/list/null extras are skipped and do not consume a slot.

    payload: dict[str, Any] = {
        "client_id": client_id,
        "events": [{"name": mapped_name, "params": params}],
    }

    # Explicit location from the stored geo headers (never ip_override: see
    # the docstring note on request-IP geolocation).
    country_id = "".join(
        ch for ch in _text(event_row.get("country")).upper() if ch.isalpha()
    )[:2]
    user_location: dict[str, Any] = {}
    if len(country_id) == 2:
        user_location["country_id"] = country_id
        region = _text(event_row.get("region")).upper()
        if re.fullmatch(r"[A-Z]{2}", region):
            user_location["region_id"] = f"{country_id}-{region}"
    city = _text(event_row.get("city"))
    if city:
        user_location["city"] = city
    if user_location:
        payload["user_location"] = user_location

    device: dict[str, Any] = {}
    for row_key, device_key in (
        ("device", "category"),
        ("lang", "language"),
        ("os", "operating_system"),
        ("browser", "browser"),
        ("browser_version", "browser_version"),
    ):
        device_value = _text(event_row.get(row_key))
        if device_value:
            device[device_key] = device_value
    if device:
        payload["device"] = device

    ts_raw = event_row.get("ts")
    parsed_ts = _parse_timestamp(ts_raw) if isinstance(ts_raw, str) else None
    if parsed_ts is None and isinstance(ts_raw, datetime):
        parsed_ts = ts_raw
    if parsed_ts is not None:
        if parsed_ts.tzinfo is None:
            parsed_ts = parsed_ts.replace(tzinfo=timezone.utc)
        payload["timestamp_micros"] = int(parsed_ts.timestamp() * 1_000_000)

    return payload


async def _gtm_forward_event(
    event_row: dict[str, Any], settings: dict[str, Any], *, force: bool = False
) -> int | None:
    """Forward one accepted analytics event to GTM/GA4. Returns HTTP status.

    Returns None when forwarding is skipped (demo, consent not granted,
    server_forward off, measurement id or secret missing) or when the send
    fails; failures are logged by error class only and never change the
    caller's response. ``force`` is for the admin test send only: an admin
    explicitly testing the pipeline bypasses the server_forward toggle,
    while beacon forwarding always requires it to be on.
    """
    if is_demo():
        return None
    if _text(event_row.get("consent")) != "granted":
        return None
    if not force and not _gtm_server_forward_value(settings.get("server_forward")):
        return None
    if not _text(settings.get("measurement_id")) or not _gtm_api_secret():
        return None
    try:
        # Awaited on purpose: Vercel's Python runtime may not run work after the response is sent.
        async with httpx.AsyncClient(timeout=GTM_FORWARD_TIMEOUT_SECONDS) as client:
            response = await client.post(
                _gtm_endpoint(settings), json=_gtm_ga4_payload(event_row)
            )
        return int(getattr(response, "status_code", 0) or 0)
    except Exception as exc:
        logger.warning("gtm forward failed (%s)", type(exc).__name__)
        return None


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
        "visitor_id": values["visitor_id"],
        # Meta match data: fbp/fbc and IP/UA are stored only with consent.
        "marketing_consent": values["marketing_consent"],
        "consent_at": _iso_timestamp(_now_utc()) if values["marketing_consent"] else None,
        "fb_event_id": values["fb_event_id"],
        "fbp": values["fbp"] if values["marketing_consent"] else None,
        "fbc": values["fbc"] if values["marketing_consent"] else None,
        "client_ip": client_ip(request) if values["marketing_consent"] else None,
        "client_user_agent": (
            _text(request.headers.get("user-agent", ""))[:FB_USER_AGENT_MAX] or None
        )
        if values["marketing_consent"]
        else None,
        "fb_status": "not_sent",
        "fb_sent_at": None,
        "fb_last_error": None,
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
                    "note": _booking_event_note(STATUS_NOTES["new"]),
                    "customer_visible": True,
                    "changed_by": "system",
                },
                returning=False,
            )
        # Meta auto-send is best-effort only: a Meta or DB hiccup here must
        # never fail a booking that has already been saved.
        try:
            await _fb_maybe_auto_send(values, booking, request)
        except Exception as exc:
            logger.warning("facebook auto-send failed (%s)", type(exc).__name__)
    except DuplicateBooking as dup:
        # Lost the race to an identical submit: return the code that won, and
        # do not write another event row.
        return json_response({"ok": True, "tracking_code": dup.tracking_code})
    except Exception as exc:
        # Generic on purpose: the client gets no Supabase or row details.
        logger.warning("booking save failed (%s)", type(exc).__name__)
        return _server_error()

    return json_response({"ok": True, "tracking_code": tracking_code})


@app.post("/api/contact")
async def create_contact_message(request: Request) -> JSONResponse:
    """Store one public contact-form message.

    Privacy by construction: only the submitted name, message, language and the
    optional WhatsApp number are written to contact_messages. The WhatsApp
    number is stored only because the customer provides it so the shop can
    reply (digits only). The client IP is used transiently for the abuse
    rate-limit key and is never stored; no user agent, cookie or email is
    accepted or logged.
    """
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

    # Honeypot: a bot filled the hidden field; answer like a save but write
    # nothing, and do not reveal that the message was dropped.
    if _honeypot_filled(body.get("website")):
        return json_response({"ok": True})

    fields: dict[str, str] = {}

    name = _text(body.get("name"))
    if not name:
        fields["name"] = "required"
    elif len(name) > CONTACT_NAME_MAX:
        fields["name"] = "too_long"

    message = _text(body.get("message"))
    if len(message) < CONTACT_MESSAGE_MIN:
        fields["message"] = "too_short"
    elif len(message) > CONTACT_MESSAGE_MAX:
        fields["message"] = "too_long"

    # Language is optional metadata, never a validation blocker: keep en/es
    # and store nothing for anything else.
    lang_raw = _text(body.get("lang")).lower()
    lang = lang_raw if lang_raw in LANGS else None

    # Optional WhatsApp number. Blank or absent means the customer did not
    # share one; a malformed value blocks the save so the shop never stores a
    # number it cannot dial. Only digits are kept (no leading "+").
    whatsapp, whatsapp_ok = contact_whatsapp(body.get("whatsapp"))
    if not whatsapp_ok:
        fields["whatsapp"] = "invalid"

    if fields:
        return json_response({"ok": False, "error": "validation", "fields": fields}, 400)

    try:
        allowed = await check_rate_limit(
            "contact:" + client_ip(request), CONTACT_RATE_LIMIT, RATE_LIMIT_WINDOW_SECONDS
        )
    except Exception:
        # Fail open, like bookings: a broken counter must not block a real
        # message. The login counter is the one that fails closed.
        logger.warning("rate limit check failed for contact; continuing")
        allowed = True
    if not allowed:
        return _rate_limited()

    if is_demo():
        # Nothing is written in demo mode; the client shows its demo note.
        return json_response({"ok": True, "demo": True})

    try:
        async with SupabaseClient.from_env() as db:
            await db.insert(
                "contact_messages",
                {"name": name, "message": message, "lang": lang, "whatsapp": whatsapp},
                returning=False,
            )
    except Exception as exc:
        # Log the exception type only: the row body is personal and the
        # Supabase response can echo it.
        logger.warning("contact message save failed (%s)", type(exc).__name__)
        return _server_error()

    return json_response({"ok": True})


@app.post("/api/t")
async def collect_analytics(request: Request) -> Response:
    """Privacy-safe analytics beacon: collect one event or silently drop it.

    Accepted and dropped both answer 204 with no body, so a dropped event is
    indistinguishable from a stored one. Only a bad Origin (403), a non-JSON
    Content-Type (415), an oversize body (413) and the per-instance rate
    limit (429) answer differently. Nothing here ever returns internal
    details, and neither the full IP, the raw UA, nor the salt is logged.
    """
    if not _analytics_origin_allowed(request):
        return json_response({"ok": False, "error": "forbidden"}, 403)

    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type != "application/json" and not media_type.endswith("+json"):
        return json_response({"ok": False, "error": "content_type"}, 415)

    declared = _content_length(request)
    if declared is not None and declared > MAX_BODY_BYTES:
        return json_response({"ok": False, "error": "too_large"}, 413)

    analytics_ip = _analytics_client_ip(request)
    if not _analytics_rate_limit_allowed(analytics_ip):
        return json_response({"ok": False, "error": "rate_limited"}, 429)

    try:
        raw = await request.body()
    except Exception:
        return _analytics_no_content()
    if len(raw) > MAX_BODY_BYTES:
        return json_response({"ok": False, "error": "too_large"}, 413)
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return _analytics_no_content()
    if not isinstance(body, dict):
        return _analytics_no_content()

    user_agent = request.headers.get("user-agent", "")
    if _is_bot_ua(user_agent) or _is_prefetch_request(request):
        return _analytics_no_content()
    # Our own admin browsing must not pollute the numbers.
    if _decode_admin_token(request.cookies.get(ADMIN_COOKIE, "")):
        return _analytics_no_content()
    if not _analytics_consent_granted(body.get("consent")):
        return _analytics_no_content()

    event = _text(body.get("event"))
    if event not in ANALYTICS_EVENTS:
        return _analytics_no_content()

    visitor_id = _analytics_uuid(body.get("visitor_id"))
    session_id = _analytics_uuid(body.get("session_id"))
    if visitor_id is None or session_id is None:
        return _analytics_no_content()

    path_raw = body.get("path")
    if not isinstance(path_raw, str):
        return _analytics_no_content()
    path = path_raw.strip()
    if not path.startswith("/") or len(path) > ANALYTICS_PATH_MAX:
        return _analytics_no_content()
    lowered_path = path.lower()
    if lowered_path == "/admin" or lowered_path.startswith("/admin/"):
        return _analytics_no_content()

    if "referrer" in body:
        referrer_raw: Any = body.get("referrer")
    else:
        referrer_raw = body.get("referer")
    if referrer_raw is None:
        referrer = ""
    elif not isinstance(referrer_raw, str) or len(referrer_raw.strip()) > ANALYTICS_TEXT_MAX:
        return _analytics_no_content()
    else:
        referrer = referrer_raw.strip()

    utm_raw = body.get("utm")
    if utm_raw is not None:
        if not isinstance(utm_raw, dict):
            return _analytics_no_content()
        for utm_key in ("utm_source", "source", "utm_medium", "medium", "utm_campaign", "campaign"):
            if utm_key in utm_raw and utm_raw[utm_key] is not None:
                utm_value = utm_raw[utm_key]
                if not isinstance(utm_value, str) or len(utm_value.strip()) > ANALYTICS_TEXT_MAX:
                    return _analytics_no_content()

    extra_raw = body.get("extra")
    if extra_raw is None:
        extra: dict[str, Any] = {}
    elif not isinstance(extra_raw, dict):
        return _analytics_no_content()
    else:
        try:
            extra_encoded = json.dumps(
                extra_raw, ensure_ascii=False, separators=(",", ":")
            ).encode("utf-8")
        except (TypeError, ValueError):
            return _analytics_no_content()
        if len(extra_encoded) > ANALYTICS_EXTRA_MAX_BYTES:
            return _analytics_no_content()
        extra = dict(extra_raw)

    if event == "quote_result":
        for extra_key, allowed_ids in (("vehicle", VEHICLES), ("service", SERVICES)):
            if extra_key in extra:
                extra_value = extra[extra_key]
                if not isinstance(extra_value, str) or extra_value.strip().lower() not in allowed_ids:
                    return _analytics_no_content()
                extra[extra_key] = extra_value.strip().lower()

    geo = _analytics_geo(request)
    ua_info = _parse_user_agent(user_agent)
    utm_source, utm_medium, utm_campaign = _analytics_utm(utm_raw, referrer)
    ip_masked = _mask_ip(analytics_ip)
    # Without a configured salt there is no hash to store (NULL, not '').
    salt_configured = bool(_analytics_daily_salt())

    row = {
        "ts": _iso_timestamp(_now_utc()),
        "visitor_id": visitor_id,
        "session_id": session_id,
        "event": event,
        "path": path,
        "referrer_host": _referrer_host(referrer),
        "utm_source": utm_source,
        "utm_medium": utm_medium,
        "utm_campaign": utm_campaign,
        "country": geo["country"],
        "region": geo["region"],
        "city": geo["city"],
        "lat": geo["lat"],
        "lng": geo["lng"],
        "tz": geo["tz"],
        "browser": ua_info["browser"],
        "browser_version": ua_info["browser_version"],
        "os": ua_info["os"],
        "device": ua_info["device"],
        "lang": _analytics_lang(request, body),
        "ip_masked": ip_masked,
        "ip_hash": (_analytics_hash(analytics_ip) if ip_masked else "") if salt_configured else None,
        "ua_hash": _analytics_hash(_text(user_agent)) if salt_configured else None,
        "consent": "granted",
        "extra": extra,
    }

    if is_demo():
        # Demo/no-Supabase mode: accept and drop without touching a database.
        return _analytics_no_content()

    stored = False
    try:
        async with SupabaseClient.from_env() as db:
            await db.insert("analytics_events", row, returning=False)
        stored = True
    except Exception as exc:
        # The beacon stays silent either way; only the error type is logged.
        logger.warning("analytics insert failed (%s)", type(exc).__name__)

    if stored and not is_demo():
        # GTM/GA4 forwarding is best-effort only: it must never change the
        # beacon's 204 (or log the API secret), whatever happens downstream.
        try:
            async with SupabaseClient.from_env() as db:
                gtm_settings = await _gtm_fetch_settings(db)
            await _gtm_forward_event(row, gtm_settings)
        except Exception as exc:
            logger.warning("gtm forward failed (%s)", type(exc).__name__)
    return _analytics_no_content()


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


@app.get("/api/cron/analytics-purge")
async def purge_analytics(request: Request) -> Response:
    """Retention purge, older than ANALYTICS_RETENTION_DAYS (190 days):

    delete analytics_events and facebook_events rows, and clear the Meta
    match identifiers (client_ip/client_user_agent/fbp/fbc) on bookings
    whose fb_sent_at or created_at is older than the window.

    Protected by the CRON_SECRET bearer token Vercel Cron sends: unset secret
    is a 503, a missing/wrong token a 403. Demo mode and success both answer
    204; every response is no-store and carries no body details.
    """
    secret = _clean_env(os.environ.get("CRON_SECRET", ""))
    if not secret:
        return json_response({"ok": False, "error": "cron_not_configured"}, 503)
    auth = _text(request.headers.get("authorization", ""))
    scheme, _, token = auth.partition(" ")
    if scheme.lower() != "bearer" or not token or not secrets.compare_digest(token.strip(), secret):
        return json_response({"ok": False, "error": "forbidden"}, 403)

    if is_demo():
        return _analytics_no_content()

    cutoff = _iso_timestamp(_now_utc() - timedelta(days=ANALYTICS_RETENTION_DAYS))
    try:
        async with SupabaseClient.from_env() as db:
            await db.delete("analytics_events", {"ts": f"lt.{cutoff}"})
            await db.update(
                "bookings",
                {"or": f"(fb_sent_at.lt.{cutoff},created_at.lt.{cutoff})"},
                {
                    "client_ip": None,
                    "client_user_agent": None,
                    "fbp": None,
                    "fbc": None,
                },
            )
            await db.delete("facebook_events", {"ts": f"lt.{cutoff}"})
    except Exception as exc:
        logger.warning("analytics purge failed (%s)", type(exc).__name__)
        return _server_error()
    return _analytics_no_content()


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
                        "note": _booking_event_note(customer_note),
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


# ---------------------------------------------------------------------------
# Admin contact messages
# ---------------------------------------------------------------------------


@app.get("/api/admin/messages")
async def admin_messages(request: Request) -> JSONResponse:
    """List contact-form messages for the admin inbox, newest first."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin

    status = _text(request.query_params.get("status")).lower()
    if status and status not in CONTACT_STATUSES:
        return json_response(
            {"ok": False, "error": "validation", "fields": {"status": "invalid"}}, 400
        )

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

    try:
        async with SupabaseClient.from_env() as db:
            rows = await db.select("contact_messages", params)
    except Exception as exc:
        logger.warning("admin messages list failed (%s)", type(exc).__name__)
        return _server_error()

    has_more = len(rows) > per_page
    items = rows[:per_page]
    return json_response(
        {"ok": True, "items": items, "page": page, "perPage": per_page, "hasMore": has_more}
    )


@app.get("/api/admin/messages/{message_id}")
async def admin_message_detail(message_id: str, request: Request) -> JSONResponse:
    """Get one contact-form message by id."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin

    message_uuid = _analytics_uuid(message_id)
    if message_uuid is None:
        return _not_found()

    try:
        async with SupabaseClient.from_env() as db:
            rows = await db.select(
                "contact_messages",
                {"select": "*", "id": f"eq.{message_uuid}", "limit": "1"},
            )
    except Exception as exc:
        logger.warning("admin message detail failed (%s)", type(exc).__name__)
        return _server_error()

    if not rows:
        return _not_found()
    return json_response({"ok": True, "message": rows[0]})


@app.patch("/api/admin/messages/{message_id}")
async def admin_message_update(message_id: str, request: Request) -> JSONResponse:
    """Move one contact-form message between new/read/archived."""
    csrf_error = _require_admin_csrf(request)
    if csrf_error is not None:
        return csrf_error
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin

    message_uuid = _analytics_uuid(message_id)
    if message_uuid is None:
        return _not_found()

    body, body_error = await _read_json_body(request)
    if body_error is not None:
        return body_error
    assert body is not None

    status = _text(body.get("status")).lower()
    if status not in CONTACT_STATUSES:
        return json_response(
            {"ok": False, "error": "validation", "fields": {"status": "invalid"}}, 400
        )

    updates = {"status": status, "updated_at": _iso_timestamp(_now_utc())}
    try:
        async with SupabaseClient.from_env() as db:
            rows = await db.select(
                "contact_messages",
                {"select": "*", "id": f"eq.{message_uuid}", "limit": "1"},
            )
            if not rows:
                return _not_found()
            await db.update("contact_messages", {"id": f"eq.{message_uuid}"}, updates)
            updated_rows = await db.select(
                "contact_messages",
                {"select": "*", "id": f"eq.{message_uuid}", "limit": "1"},
            )
    except Exception as exc:
        logger.warning("admin message update failed (%s)", type(exc).__name__)
        return _server_error()

    if not updated_rows:
        return _not_found()
    return json_response({"ok": True, "message": updated_rows[0]})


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
        if status == "new" and created is not None and created.astimezone(_shop_timezone()).date().isoformat() == today:
            today_new += 1

    return json_response({"ok": True, "counts": counts, "todayNew": today_new})


# ---------------------------------------------------------------------------
# Admin analytics (stage 2): authenticated aggregates via SQL RPC only
#
# The dashboard never downloads raw analytics rows here. Every endpoint calls
# a parameterized Postgres function (supabase/schema.sql) through
# SupabaseClient.rpc and then whitelists/normalizes the returned fields, so
# hashes or anything else unexpected in a row can never reach the response
# (ip_masked is the only IP-derived field exposed). Ranges are inclusive
# shop-timezone calendar days (see _shop_timezone): rolling ranges end on
# the shop-local today, custom ranges must end by then and span at most the
# retention window, and the SQL receives p_tz so bounds/day buckets/DST
# transitions are all shop-local. Response start/end stay the local dates.
# ---------------------------------------------------------------------------


def _analytics_validation_error(fields: dict[str, str]) -> JSONResponse:
    return json_response({"ok": False, "error": "validation", "fields": fields}, 400)


def _analytics_range_params(request: Request) -> tuple[str, date, date] | JSONResponse:
    """Resolve ?range=&start=&end= to local (range, start, end) dates, or a 400."""
    fields: dict[str, str] = {}
    range_name = _text(request.query_params.get("range", "")).lower() or ANALYTICS_DEFAULT_RANGE
    if range_name not in ANALYTICS_RANGES:
        return _analytics_validation_error({"range": "invalid"})

    today = shop_today()
    if range_name != "custom":
        days = ANALYTICS_RANGE_DAYS[range_name]
        return range_name, today - timedelta(days=days - 1), today

    start_raw = _text(request.query_params.get("start", ""))
    end_raw = _text(request.query_params.get("end", ""))
    start = _parse_iso_date(start_raw) if start_raw else None
    end = _parse_iso_date(end_raw) if end_raw else None
    if not start_raw:
        fields["start"] = "required"
    elif start is None:
        fields["start"] = "invalid"
    if not end_raw:
        fields["end"] = "required"
    elif end is None:
        fields["end"] = "invalid"
    if fields:
        return _analytics_validation_error(fields)
    assert start is not None and end is not None
    if end < start:
        fields["end"] = "before_start"
    elif end > today:
        fields["end"] = "future"
    elif (end - start).days + 1 > ANALYTICS_RETENTION_DAYS:
        fields["end"] = "too_long"
    if fields:
        return _analytics_validation_error(fields)
    return range_name, start, end


def _analytics_page_params(request: Request) -> tuple[int, int] | JSONResponse:
    """Resolve ?page=&perPage= (defaults 1/20, perPage capped at 100), or a 400."""
    fields: dict[str, str] = {}
    page_raw = _text(request.query_params.get("page", "")) or "1"
    per_page_raw = _text(request.query_params.get("perPage", "")) or "20"
    try:
        page = int(page_raw)
    except ValueError:
        page = 0
    if page < 1:
        fields["page"] = "invalid"
        page = 1
    try:
        per_page = int(per_page_raw)
    except ValueError:
        per_page = 0
    if per_page < 1 or per_page > 100:
        fields["perPage"] = "invalid"
        per_page = 20
    if fields:
        return _analytics_validation_error(fields)
    return page, per_page


async def _analytics_rpc_rows(name: str, params: dict[str, Any]) -> list[dict[str, Any]] | JSONResponse:
    """Call one analytics RPC function and normalize its result to row dicts."""
    try:
        async with SupabaseClient.from_env() as db:
            result = await db.rpc(name, params)
    except Exception as exc:
        logger.warning("admin analytics rpc failed (%s)", type(exc).__name__)
        return _server_error()
    if isinstance(result, dict):
        return [result]
    if isinstance(result, list):
        return [row for row in result if isinstance(row, dict)]
    return []


def _analytics_int(value: Any) -> int:
    """Int from a PostgREST number/string, or 0 when it is not numeric."""
    if isinstance(value, bool):
        return int(value)
    try:
        return int(value)
    except (TypeError, ValueError):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return 0


def _analytics_float_or_none(value: Any, low: float, high: float) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not (low <= number <= high):
        return None
    return round(number, 2)


def _analytics_text_or_none(value: Any) -> str | None:
    text = value.strip() if isinstance(value, str) else ""
    return text[:ANALYTICS_TEXT_MAX] or None


def _analytics_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return False


def _analytics_ts_text(value: Any) -> str | None:
    if value is None:
        return None
    text = value if isinstance(value, str) else str(value)
    return text.strip() or None


def _normalize_analytics_visitor(row: dict[str, Any]) -> dict[str, Any]:
    """Whitelist one visitor row to the exact dashboard shape."""
    return {
        "visitor_id": _analytics_text_or_none(row.get("visitor_id")) or "",
        "ip_masked": _text(row.get("ip_masked")),
        "country": _analytics_text_or_none(row.get("country")),
        "region": _analytics_text_or_none(row.get("region")),
        "city": _analytics_text_or_none(row.get("city")),
        "first_seen": _analytics_ts_text(row.get("first_seen")),
        "last_seen": _analytics_ts_text(row.get("last_seen")),
        "pages_viewed": _analytics_int(row.get("pages_viewed")),
        "source": _text(row.get("source")) or "direct",
        "device": _text(row.get("device")) or "other",
        "booked": _analytics_bool(row.get("booked")),
    }


def _analytics_totals_from(row: dict[str, Any], prefix: str) -> dict[str, Any]:
    visits = _analytics_int(row.get(f"{prefix}visits"))
    visitors = _analytics_int(row.get(f"{prefix}visitors"))
    sessions = _analytics_int(row.get(f"{prefix}sessions"))
    bookings = _analytics_int(row.get(f"{prefix}bookings"))
    conversion = round(bookings / visitors, 6) if visitors > 0 else 0.0
    return {
        "visits": visits,
        "visitors": visitors,
        "sessions": sessions,
        "bookings": bookings,
        "conversion": conversion,
    }


def _analytics_change(current: dict[str, Any], previous: dict[str, Any]) -> dict[str, Any]:
    change: dict[str, Any] = {}
    for key in ("visits", "visitors", "sessions", "bookings", "conversion"):
        prior = float(previous.get(key) or 0)
        change[key] = round((float(current.get(key) or 0) - prior) / prior, 6) if prior > 0 else 0.0
    return change


@app.get("/api/admin/analytics/summary")
async def admin_analytics_summary(request: Request) -> JSONResponse:
    """Totals for the range plus the equal-length previous range, with change."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    parsed = _analytics_range_params(request)
    if isinstance(parsed, JSONResponse):
        return parsed
    range_name, start, end = parsed

    rows = await _analytics_rpc_rows(
        "analytics_summary_range",
        {"p_start": start.isoformat(), "p_end": end.isoformat(), "p_tz": _shop_timezone_name()},
    )
    if isinstance(rows, JSONResponse):
        return rows
    row = rows[0] if rows else {}
    totals = _analytics_totals_from(row, "")
    previous = _analytics_totals_from(row, "previous_")
    return json_response(
        {
            "ok": True,
            "range": range_name,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "totals": totals,
            "previous": previous,
            "change": _analytics_change(totals, previous),
        }
    )


@app.get("/api/admin/analytics/timeseries")
async def admin_analytics_timeseries(request: Request) -> JSONResponse:
    """Per-day visits/uniques for every day in the range (zero-filled)."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    parsed = _analytics_range_params(request)
    if isinstance(parsed, JSONResponse):
        return parsed
    _range_name, start, end = parsed

    rows = await _analytics_rpc_rows(
        "analytics_timeseries_range",
        {"p_start": start.isoformat(), "p_end": end.isoformat(), "p_tz": _shop_timezone_name()},
    )
    if isinstance(rows, JSONResponse):
        return rows

    by_day: dict[str, dict[str, Any]] = {}
    for row in rows:
        day = _text(row.get("day"))[:10]
        if day:
            by_day[day] = row
    items: list[dict[str, Any]] = []
    cursor = start
    while cursor <= end:
        row = by_day.get(cursor.isoformat(), {})
        items.append(
            {
                "day": cursor.isoformat(),
                "visits": _analytics_int(row.get("visits")),
                "uniques": _analytics_int(row.get("uniques")),
            }
        )
        cursor += timedelta(days=1)
    return json_response({"ok": True, "items": items})


@app.get("/api/admin/analytics/geo")
async def admin_analytics_geo(request: Request) -> JSONResponse:
    """Top country/region/city combinations by visits in the range."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    parsed = _analytics_range_params(request)
    if isinstance(parsed, JSONResponse):
        return parsed
    _range_name, start, end = parsed

    rows = await _analytics_rpc_rows(
        "analytics_geo_range",
        {
            "p_start": start.isoformat(),
            "p_end": end.isoformat(),
            "p_tz": _shop_timezone_name(),
            "p_limit": ANALYTICS_AGGREGATE_LIMIT,
        },
    )
    if isinstance(rows, JSONResponse):
        return rows
    items = [
        {
            "country": _analytics_text_or_none(row.get("country")),
            "region": _analytics_text_or_none(row.get("region")),
            "city": _analytics_text_or_none(row.get("city")),
            "lat": _analytics_float_or_none(row.get("lat"), -90.0, 90.0),
            "lng": _analytics_float_or_none(row.get("lng"), -180.0, 180.0),
            "visits": _analytics_int(row.get("visits")),
            "uniques": _analytics_int(row.get("uniques")),
        }
        for row in rows[:ANALYTICS_AGGREGATE_LIMIT]
    ]
    return json_response({"ok": True, "items": items})


@app.get("/api/admin/analytics/sources")
async def admin_analytics_sources(request: Request) -> JSONResponse:
    """Top UTM sources by visits in the range."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    parsed = _analytics_range_params(request)
    if isinstance(parsed, JSONResponse):
        return parsed
    _range_name, start, end = parsed

    rows = await _analytics_rpc_rows(
        "analytics_sources_range",
        {
            "p_start": start.isoformat(),
            "p_end": end.isoformat(),
            "p_tz": _shop_timezone_name(),
            "p_limit": ANALYTICS_AGGREGATE_LIMIT,
        },
    )
    if isinstance(rows, JSONResponse):
        return rows
    items = [
        {
            "source": _analytics_text_or_none(row.get("source") or row.get("utm_source")),
            "medium": _analytics_text_or_none(row.get("medium") or row.get("utm_medium")),
            "campaign": _analytics_text_or_none(row.get("campaign") or row.get("utm_campaign")),
            "visits": _analytics_int(row.get("visits")),
            "uniques": _analytics_int(row.get("uniques")),
        }
        for row in rows[:ANALYTICS_AGGREGATE_LIMIT]
    ]
    return json_response({"ok": True, "items": items})


@app.get("/api/admin/analytics/pages")
async def admin_analytics_pages(request: Request) -> JSONResponse:
    """Top paths by visits in the range."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    parsed = _analytics_range_params(request)
    if isinstance(parsed, JSONResponse):
        return parsed
    _range_name, start, end = parsed

    rows = await _analytics_rpc_rows(
        "analytics_pages_range",
        {
            "p_start": start.isoformat(),
            "p_end": end.isoformat(),
            "p_tz": _shop_timezone_name(),
            "p_limit": ANALYTICS_AGGREGATE_LIMIT,
        },
    )
    if isinstance(rows, JSONResponse):
        return rows
    items = [
        {
            "path": _text(row.get("path")),
            "visits": _analytics_int(row.get("visits")),
            "uniques": _analytics_int(row.get("uniques")),
        }
        for row in rows[:ANALYTICS_AGGREGATE_LIMIT]
    ]
    return json_response({"ok": True, "items": items})


@app.get("/api/admin/analytics/devices")
async def admin_analytics_devices(request: Request) -> JSONResponse:
    """Top browser/OS/device combinations by visits in the range."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    parsed = _analytics_range_params(request)
    if isinstance(parsed, JSONResponse):
        return parsed
    _range_name, start, end = parsed

    rows = await _analytics_rpc_rows(
        "analytics_devices_range",
        {
            "p_start": start.isoformat(),
            "p_end": end.isoformat(),
            "p_tz": _shop_timezone_name(),
            "p_limit": ANALYTICS_AGGREGATE_LIMIT,
        },
    )
    if isinstance(rows, JSONResponse):
        return rows
    items = [
        {
            "browser": _analytics_text_or_none(row.get("browser")),
            "os": _analytics_text_or_none(row.get("os")),
            "device": _analytics_text_or_none(row.get("device")),
            "visits": _analytics_int(row.get("visits")),
            "uniques": _analytics_int(row.get("uniques")),
        }
        for row in rows[:ANALYTICS_AGGREGATE_LIMIT]
    ]
    return json_response({"ok": True, "items": items})


@app.get("/api/admin/analytics/funnel")
async def admin_analytics_funnel(request: Request) -> JSONResponse:
    """Fixed funnel steps for the range, with per-step dropoff rates.

    Event steps count distinct visitors; confirmed/completed count bookings
    in those statuses. Dropoff rate is the share lost between consecutive
    steps (1 - next/current, clamped to 0..1, 0 when the step is empty).
    """
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    parsed = _analytics_range_params(request)
    if isinstance(parsed, JSONResponse):
        return parsed
    _range_name, start, end = parsed

    rows = await _analytics_rpc_rows(
        "analytics_funnel_range",
        {"p_start": start.isoformat(), "p_end": end.isoformat(), "p_tz": _shop_timezone_name()},
    )
    if isinstance(rows, JSONResponse):
        return rows

    counts: dict[str, int] = {step: 0 for step in ANALYTICS_FUNNEL_STEPS}
    for row in rows:
        step = _text(row.get("id") or row.get("step"))
        if step in counts:
            counts[step] = _analytics_int(row.get("count", row.get("step_count")))
    steps = [{"id": step, "count": counts[step]} for step in ANALYTICS_FUNNEL_STEPS]
    dropoff: list[dict[str, Any]] = []
    for current, following in zip(steps, steps[1:]):
        from_count = int(current["count"])
        to_count = int(following["count"])
        if from_count > 0:
            rate = max(0.0, min(1.0, 1.0 - (to_count / from_count)))
        else:
            rate = 0.0
        dropoff.append(
            {"from": current["id"], "to": following["id"], "rate": round(rate, 6)}
        )
    return json_response({"ok": True, "steps": steps, "dropoff": dropoff})


@app.get("/api/admin/analytics/heatmap")
async def admin_analytics_heatmap(request: Request) -> JSONResponse:
    """Full day-of-week × hour visit grid (shop-local) for the range, zero-filled."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    parsed = _analytics_range_params(request)
    if isinstance(parsed, JSONResponse):
        return parsed
    _range_name, start, end = parsed

    rows = await _analytics_rpc_rows(
        "analytics_heatmap_range",
        {"p_start": start.isoformat(), "p_end": end.isoformat(), "p_tz": _shop_timezone_name()},
    )
    if isinstance(rows, JSONResponse):
        return rows

    by_slot: dict[tuple[int, int], int] = {}
    for row in rows:
        dow = _analytics_int(row.get("dow"))
        hour = _analytics_int(row.get("hour"))
        if 0 <= dow <= 6 and 0 <= hour <= 23:
            by_slot[(dow, hour)] = _analytics_int(row.get("visits"))
    items = [
        {"dow": dow, "hour": hour, "visits": by_slot.get((dow, hour), 0)}
        for dow in range(7)
        for hour in range(24)
    ]
    return json_response({"ok": True, "items": items})


@app.get("/api/admin/analytics/visitors")
async def admin_analytics_visitors(request: Request) -> JSONResponse:
    """Paginated visitor aggregates for the range, most recent activity first."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    parsed = _analytics_range_params(request)
    if isinstance(parsed, JSONResponse):
        return parsed
    _range_name, start, end = parsed
    paged = _analytics_page_params(request)
    if isinstance(paged, JSONResponse):
        return paged
    page, per_page = paged

    rows = await _analytics_rpc_rows(
        "analytics_visitors_range",
        {
            "p_start": start.isoformat(),
            "p_end": end.isoformat(),
            "p_tz": _shop_timezone_name(),
            "p_limit": per_page + 1,
            "p_offset": (page - 1) * per_page,
        },
    )
    if isinstance(rows, JSONResponse):
        return rows
    has_more = len(rows) > per_page
    items = [_normalize_analytics_visitor(row) for row in rows[:per_page]]
    return json_response(
        {"ok": True, "items": items, "page": page, "perPage": per_page, "hasMore": has_more}
    )


@app.get("/api/admin/analytics/visitors/{visitor_id}")
async def admin_analytics_visitor_detail(visitor_id: str, request: Request) -> JSONResponse:
    """One visitor's aggregate plus their bounded event timeline in the range.

    Raw rows are exposed only for this single, explicitly requested visitor.
    """
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    parsed = _analytics_range_params(request)
    if isinstance(parsed, JSONResponse):
        return parsed
    _range_name, start, end = parsed
    visitor_uuid = _analytics_uuid(visitor_id)
    if visitor_uuid is None:
        return _analytics_validation_error({"visitor_id": "invalid"})

    visitor_rows = await _analytics_rpc_rows(
        "analytics_visitor_range",
        {
            "p_visitor_id": visitor_uuid,
            "p_start": start.isoformat(),
            "p_end": end.isoformat(),
            "p_tz": _shop_timezone_name(),
        },
    )
    if isinstance(visitor_rows, JSONResponse):
        return visitor_rows
    if not visitor_rows:
        return _not_found()

    event_rows = await _analytics_rpc_rows(
        "analytics_visitor_events_range",
        {
            "p_visitor_id": visitor_uuid,
            "p_start": start.isoformat(),
            "p_end": end.isoformat(),
            "p_tz": _shop_timezone_name(),
            "p_limit": ANALYTICS_VISITOR_EVENTS_LIMIT,
        },
    )
    if isinstance(event_rows, JSONResponse):
        return event_rows

    events: list[dict[str, Any]] = []
    for row in event_rows:
        extra_raw = row.get("extra")
        extra: dict[str, Any] = extra_raw if isinstance(extra_raw, dict) else {}
        events.append(
            {
                "ts": _analytics_ts_text(row.get("ts")),
                "event": _text(row.get("event")),
                "path": _text(row.get("path")),
                "browser": _analytics_text_or_none(row.get("browser")),
                "os": _analytics_text_or_none(row.get("os")),
                "device": _analytics_text_or_none(row.get("device")),
                "country": _analytics_text_or_none(row.get("country")),
                "region": _analytics_text_or_none(row.get("region")),
                "city": _analytics_text_or_none(row.get("city")),
                "ip_masked": _text(row.get("ip_masked")),
                "extra": extra,
            }
        )
    return json_response(
        {
            "ok": True,
            "visitor": _normalize_analytics_visitor(visitor_rows[0]),
            "events": events,
        }
    )


# ---------------------------------------------------------------------------
# Admin Facebook (Meta Conversions API)
# ---------------------------------------------------------------------------


def _fb_settings_payload(settings: dict[str, Any]) -> dict[str, Any]:
    """Settings shape shared by GET/PUT: never the token, only whether set."""
    return {
        "ok": True,
        "pixel_id": _text(settings.get("pixel_id")),
        "mode": settings.get("mode") if settings.get("mode") in FB_MODES else "off",
        "test_event_code": _text(settings.get("test_event_code")),
        "token_set": bool(_fb_token()),
    }


def _fb_customer_item(row: dict[str, Any]) -> dict[str, Any]:
    """Whitelist one booking to the customers shape (no IP/UA hashes)."""
    return {
        "booking_id": str(row.get("id") or ""),
        "tracking_code": _text(row.get("tracking_code")),
        "name": _text(row.get("name")),
        "email": _text(row.get("email")),
        "phone": _text(row.get("phone")),
        "city": _analytics_text_or_none(row.get("city")),
        "state": _analytics_text_or_none(row.get("state")),
        "zip": _analytics_text_or_none(
            row.get("zip") or row.get("zip_code") or row.get("postal_code")
        ),
        "country": _analytics_text_or_none(row.get("country")),
        "created_at": _analytics_ts_text(row.get("created_at")),
        "marketing_consent": _analytics_bool(row.get("marketing_consent")),
        "consent_at": _analytics_ts_text(row.get("consent_at")),
        "fb_status": _text(row.get("fb_status")) or "not_sent",
        "fb_sent_at": _analytics_ts_text(row.get("fb_sent_at")),
        "fb_last_error": _analytics_text_or_none(row.get("fb_last_error")),
        "data_quality": _fb_data_quality(row),
        "has_event_id": bool(_text(row.get("fb_event_id"))),
        "too_old": _fb_is_too_old(row.get("created_at")),
    }


def _fb_event_item(row: dict[str, Any]) -> dict[str, Any]:
    """Whitelist one facebook_events row; the payload is never returned."""
    response = row.get("response")
    booking_id = row.get("booking_id")
    return {
        "id": _analytics_int(row.get("id")),
        "ts": _analytics_ts_text(row.get("ts")),
        "booking_id": str(booking_id) if booking_id is not None else None,
        "event_name": _text(row.get("event_name")),
        "event_id": _analytics_text_or_none(row.get("event_id")),
        "source": _text(row.get("source")),
        "status": _text(row.get("status")),
        "response": response if isinstance(response, dict) else {},
        "error": _analytics_text_or_none(row.get("error")),
    }


async def _fb_has_test_event(db: SupabaseClient) -> bool:
    test_rows = await db.select(
        "facebook_events",
        {"select": "id", "event_name": "like.Test*", "limit": "1"},
    )
    if test_rows:
        return True
    sent_rows = await db.select(
        "facebook_events",
        {"select": "id", "status": "eq.sent", "limit": "1"},
    )
    return bool(sent_rows)


@app.get("/api/facebook/config")
async def public_facebook_config() -> JSONResponse:
    """Public pixel id for the browser pixel script.

    No auth, Origin or CSRF requirement, and only the pixel id leaves the
    server (never the mode, test code, or token). Always 200: demo mode and
    database errors fail closed to an empty pixel id.
    """
    return json_response({"ok": True, "pixel_id": await _fb_public_pixel_id()})


@app.get("/api/admin/facebook/overview")
async def admin_facebook_overview(request: Request) -> JSONResponse:
    """Pixel/mode/token presence, booking send counts and the latest event."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    settings: dict[str, Any] = {"pixel_id": "", "mode": "off", "test_event_code": ""}
    counts = {"sent": 0, "failed": 0, "skipped": 0, "not_sent": 0}
    last_event: dict[str, Any] | None = None
    try:
        async with SupabaseClient.from_env() as db:
            settings = await _fb_fetch_settings(db)
            booking_rows = await db.select("bookings", {"select": "fb_status"})
            event_rows = await db.select(
                "facebook_events",
                {
                    "select": "ts,event_name,status,event_id",
                    "order": "ts.desc",
                    "limit": "1",
                },
            )
    except Exception as exc:
        logger.warning("facebook overview failed (%s)", type(exc).__name__)
        return _server_error()
    for row in booking_rows:
        status = _text(row.get("fb_status")) or "not_sent"
        if status in counts:
            counts[status] += 1
    if event_rows:
        latest = event_rows[0]
        last_event = {
            "ts": _analytics_ts_text(latest.get("ts")),
            "event_name": _text(latest.get("event_name")),
            "status": _text(latest.get("status")),
            "event_id": _analytics_text_or_none(latest.get("event_id")),
        }
    return json_response(
        {
            "ok": True,
            "pixel_id": settings["pixel_id"],
            "token_set": bool(_fb_token()),
            "mode": settings["mode"],
            "counts": counts,
            "last_event": last_event,
        }
    )


@app.get("/api/admin/facebook/customers")
async def admin_facebook_customers(request: Request) -> JSONResponse:
    """Paginated bookings with match-data quality for the Facebook dashboard."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    paged = _analytics_page_params(request)
    if isinstance(paged, JSONResponse):
        return paged
    page, per_page = paged
    try:
        async with SupabaseClient.from_env() as db:
            rows = await db.select(
                "bookings",
                {
                    "select": "*",
                    "order": "created_at.desc",
                    "limit": str(per_page + 1),
                    "offset": str((page - 1) * per_page),
                },
            )
    except Exception as exc:
        logger.warning("facebook customers failed (%s)", type(exc).__name__)
        return _server_error()
    has_more = len(rows) > per_page
    return json_response(
        {
            "ok": True,
            "items": [_fb_customer_item(row) for row in rows[:per_page]],
            "page": page,
            "perPage": per_page,
            "hasMore": has_more,
        }
    )


@app.get("/api/admin/facebook/events")
async def admin_facebook_events(request: Request) -> JSONResponse:
    """Paginated facebook_events log (payload deliberately not selected)."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    paged = _analytics_page_params(request)
    if isinstance(paged, JSONResponse):
        return paged
    page, per_page = paged
    try:
        async with SupabaseClient.from_env() as db:
            rows = await db.select(
                "facebook_events",
                {
                    "select": "id,ts,booking_id,event_name,event_id,source,status,response,error",
                    "order": "ts.desc",
                    "limit": str(per_page + 1),
                    "offset": str((page - 1) * per_page),
                },
            )
    except Exception as exc:
        logger.warning("facebook events list failed (%s)", type(exc).__name__)
        return _server_error()
    has_more = len(rows) > per_page
    return json_response(
        {
            "ok": True,
            "items": [_fb_event_item(row) for row in rows[:per_page]],
            "page": page,
            "perPage": per_page,
            "hasMore": has_more,
        }
    )


@app.get("/api/admin/facebook/settings")
async def admin_facebook_settings_get(request: Request) -> JSONResponse:
    """Current Facebook settings (pixel/mode/test code, token presence only)."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    try:
        async with SupabaseClient.from_env() as db:
            settings = await _fb_fetch_settings(db)
    except Exception as exc:
        logger.warning("facebook settings load failed (%s)", type(exc).__name__)
        return _server_error()
    return json_response(_fb_settings_payload(settings))


@app.put("/api/admin/facebook/settings")
async def admin_facebook_settings_put(request: Request) -> JSONResponse:
    """Validate and upsert the three fb_* settings keys."""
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
    pixel_raw = body.get("pixel_id")
    pixel_id = _text(pixel_raw)
    if pixel_raw is not None and not isinstance(pixel_raw, str):
        fields["pixel_id"] = "invalid"
    elif pixel_id and not FB_PIXEL_RE.fullmatch(pixel_id):
        fields["pixel_id"] = "invalid"
    mode_raw = body.get("mode")
    mode = _text(mode_raw).lower()
    if not isinstance(mode_raw, str) or mode not in FB_MODES:
        fields["mode"] = "invalid"
    test_raw = body.get("test_event_code")
    test_code = _text(test_raw)
    if test_raw is not None and not isinstance(test_raw, str):
        fields["test_event_code"] = "invalid"
    elif test_code and not FB_TEST_CODE_RE.fullmatch(test_code):
        fields["test_event_code"] = "invalid"
    if fields:
        return _analytics_validation_error(fields)

    settings = {"pixel_id": pixel_id, "mode": mode, "test_event_code": test_code}
    try:
        async with SupabaseClient.from_env() as db:
            await _fb_save_settings(db, settings)
    except Exception as exc:
        logger.warning("facebook settings save failed (%s)", type(exc).__name__)
        return _server_error()
    return json_response(_fb_settings_payload(settings))


@app.get("/api/admin/facebook/checklist")
async def admin_facebook_checklist(request: Request) -> JSONResponse:
    """Setup checklist steps with done flags and short, non-secret notes."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    settings: dict[str, Any] = {"pixel_id": "", "mode": "off", "test_event_code": ""}
    has_test_event = False
    try:
        async with SupabaseClient.from_env() as db:
            settings = await _fb_fetch_settings(db)
            has_test_event = await _fb_has_test_event(db)
    except Exception as exc:
        logger.warning("facebook checklist failed (%s)", type(exc).__name__)
        return _server_error()
    pixel_done = bool(settings["pixel_id"])
    token_done = bool(_fb_token())
    steps = [
        {
            "id": "pixel_created",
            "done": pixel_done,
            "note": "" if pixel_done else "pixel_id is not set",
        },
        {
            "id": "pixel_id_copied",
            "done": pixel_done,
            "note": "" if pixel_done else "pixel_id is not set",
        },
        {
            "id": "token_added",
            "done": token_done,
            "note": "" if token_done else "META_CAPI_TOKEN is not set",
        },
        {
            "id": "test_code",
            "done": bool(settings["test_event_code"]),
            "note": "" if settings["test_event_code"] else "test_event_code is not set",
        },
        {
            "id": "test_event_sent",
            "done": has_test_event,
            "note": "" if has_test_event else "no test event sent yet",
        },
        {
            "id": "domain_verified",
            "done": False,
            "note": "needs a domain the shop owns; a vercel.app subdomain cannot be verified",
        },
        {
            "id": "consent_banner_live",
            "done": bool(_clean_env(os.environ.get("SITE_ORIGIN", ""))),
            "note": "Verify on the live site",
        },
    ]
    return json_response({"ok": True, "steps": steps})


@app.post("/api/admin/facebook/send")
async def admin_facebook_send(request: Request) -> JSONResponse:
    """Manually send Lead events for the given bookings, sequentially.

    Per-item guard failures come back as skipped/not_found results with a
    reason; only bookings that pass every guard produce a Meta attempt (and
    a facebook_events log row). A booking already marked sent is never
    re-sent; a failed one may be retried.

    With {"dry_run": true} nothing is sent or written: each consented,
    not-too-old booking returns status 'preview' with the exact Lead payload
    a real send would post. The pixel/token/already-sent guards are
    send-only and do not apply to a preview; not_found, no_consent and
    too_old still skip with their usual reasons (and no side effects).
    """
    csrf_error = _require_admin_csrf(request)
    if csrf_error is not None:
        return csrf_error
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    if is_demo():
        return _admin_not_configured()
    body, body_error = await _read_json_body(request)
    if body_error is not None:
        return body_error
    assert body is not None
    ids_raw = body.get("booking_ids")
    if not isinstance(ids_raw, list) or not (1 <= len(ids_raw) <= 100):
        return _analytics_validation_error({"booking_ids": "invalid"})
    dry_run = body.get("dry_run", False) is True

    try:
        async with SupabaseClient.from_env() as db:
            settings = await _fb_fetch_settings(db)
    except Exception as exc:
        logger.warning("facebook send settings load failed (%s)", type(exc).__name__)
        return _server_error()
    pixel_id = settings["pixel_id"]
    token = _fb_token()

    results: list[dict[str, Any]] = []
    for raw_id in ids_raw:
        booking_uuid = _analytics_uuid(raw_id) if isinstance(raw_id, str) else None
        if booking_uuid is None:
            results.append({"booking_id": raw_id, "status": "not_found", "error": "not_found"})
            continue
        try:
            async with SupabaseClient.from_env() as db:
                rows = await db.select(
                    "bookings",
                    {"select": "*", "id": f"eq.{booking_uuid}", "limit": "1"},
                )
        except Exception as exc:
            logger.warning("facebook send booking load failed (%s)", type(exc).__name__)
            return _server_error()
        if not rows:
            results.append(
                {"booking_id": booking_uuid, "status": "not_found", "error": "not_found"}
            )
            continue
        booking = rows[0]
        if not _analytics_bool(booking.get("marketing_consent")):
            results.append(
                {"booking_id": booking_uuid, "status": "skipped", "error": "no_consent"}
            )
            continue
        if dry_run:
            # Preview only: build the exact payload a real send would post,
            # with no Meta call, no log row, and no booking mutation (a
            # generated event_id is ephemeral here, never persisted).
            if _fb_is_too_old(booking.get("created_at")):
                results.append(
                    {"booking_id": booking_uuid, "status": "skipped", "error": "too_old"}
                )
                continue
            created = (
                _parse_timestamp(booking.get("created_at"))
                if isinstance(booking.get("created_at"), str)
                else None
            )
            payload = _fb_build_lead_event(
                booking,
                event_time=int((created or _now_utc()).timestamp()),
                event_id=_text(booking.get("fb_event_id")) or str(uuid.uuid4()),
                event_source_url=_fb_event_source_url(request),
                client_ip_address=booking.get("client_ip"),
                client_user_agent=booking.get("client_user_agent"),
                fbp=booking.get("fbp"),
                fbc=booking.get("fbc"),
            )
            results.append(
                {"booking_id": booking_uuid, "status": "preview", "payload": payload}
            )
            continue
        if not pixel_id:
            results.append(
                {"booking_id": booking_uuid, "status": "skipped", "error": "no_pixel"}
            )
            continue
        if not token:
            results.append(
                {"booking_id": booking_uuid, "status": "skipped", "error": "no_token"}
            )
            continue
        if _text(booking.get("fb_status")) == "sent":
            results.append(
                {"booking_id": booking_uuid, "status": "skipped", "error": "already_sent"}
            )
            continue
        try:
            outcome = await _fb_attempt_booking_event(
                booking,
                pixel_id=pixel_id,
                token=token,
                test_event_code=settings["test_event_code"] or None,
                event_source_url=_fb_event_source_url(request),
            )
        except Exception as exc:
            logger.warning("facebook manual send failed (%s)", type(exc).__name__)
            results.append(
                {"booking_id": booking_uuid, "status": "failed", "error": "send_failed"}
            )
            continue
        item: dict[str, Any] = {"booking_id": booking_uuid, "status": outcome["status"]}
        if outcome.get("error"):
            item["error"] = outcome["error"]
        results.append(item)
    return json_response({"ok": True, "results": results})


@app.post("/api/admin/facebook/test")
async def admin_facebook_test(request: Request) -> JSONResponse:
    """Send one sample Lead event with the configured test code, and log it."""
    csrf_error = _require_admin_csrf(request)
    if csrf_error is not None:
        return csrf_error
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    if is_demo():
        return _admin_not_configured()
    body, body_error = await _read_json_body(request)
    if body_error is not None:
        return body_error
    try:
        async with SupabaseClient.from_env() as db:
            settings = await _fb_fetch_settings(db)
    except Exception as exc:
        logger.warning("facebook test settings load failed (%s)", type(exc).__name__)
        return _server_error()
    token = _fb_token()
    if not settings["pixel_id"] or not token:
        return _admin_not_configured()

    sample_booking = {
        "name": "Test User",
        "email": "test@example.com",
        "phone": "813-555-0100",
        "city": "Tampa",
        "state": "FL",
        "zip": "33601",
        "country": "us",
        "tracking_code": "TEST-EVENT",
    }
    event = _fb_build_lead_event(
        sample_booking,
        event_time=int(_now_utc().timestamp()),
        event_id=str(uuid.uuid4()),
        event_source_url=_fb_event_source_url(request),
    )
    status, meta_response, error = await _fb_send_event(
        event,
        settings["pixel_id"],
        token,
        settings["test_event_code"] or None,
    )
    try:
        async with SupabaseClient.from_env() as db:
            await db.insert(
                "facebook_events",
                {
                    "booking_id": None,
                    "event_name": event["event_name"],
                    "event_id": event["event_id"],
                    "source": "server",
                    "status": status,
                    "payload": _fb_log_payload(event),
                    "response": meta_response,
                    "error": error or None,
                },
                returning=False,
            )
    except Exception as exc:
        logger.warning("facebook test log failed (%s)", type(exc).__name__)
        return _server_error()
    if status != "sent":
        return json_response(
            {"ok": False, "error": "meta_send_failed", "detail": error}, 502
        )
    return json_response(
        {
            "ok": True,
            "events_received": _analytics_int(meta_response.get("events_received")),
            "fbtrace_id": _analytics_text_or_none(meta_response.get("fbtrace_id")),
        }
    )


@app.delete("/api/admin/facebook/booking/{booking_id}/match-data")
async def admin_facebook_delete_match_data(
    booking_id: str, request: Request
) -> JSONResponse:
    """Clear the stored Meta match identifiers for one booking (admin action)."""
    csrf_error = _require_admin_csrf(request)
    if csrf_error is not None:
        return csrf_error
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    booking_uuid = _analytics_uuid(booking_id)
    if booking_uuid is None:
        return _not_found()
    try:
        async with SupabaseClient.from_env() as db:
            rows = await db.select(
                "bookings",
                {"select": "id", "id": f"eq.{booking_uuid}", "limit": "1"},
            )
            if not rows:
                return _not_found()
            await db.update(
                "bookings",
                {"id": f"eq.{booking_uuid}"},
                {
                    "client_ip": None,
                    "client_user_agent": None,
                    "fbp": None,
                    "fbc": None,
                },
            )
    except Exception as exc:
        logger.warning("facebook match-data delete failed (%s)", type(exc).__name__)
        return _server_error()
    return json_response({"ok": True})


# ---------------------------------------------------------------------------
# Google Tag Manager (public config + admin)
# ---------------------------------------------------------------------------


def _gtm_settings_payload(settings: dict[str, Any]) -> dict[str, Any]:
    """Settings shape shared by GET/PUT: never the secret, only whether set."""
    return {
        "ok": True,
        "container_id": _text(settings.get("container_id")),
        "server_url": _text(settings.get("server_url")).rstrip("/"),
        "measurement_id": _text(settings.get("measurement_id")),
        "server_forward": _gtm_server_forward_value(settings.get("server_forward")),
        "api_secret_set": bool(_gtm_api_secret()),
    }


@app.get("/api/gtm/config")
async def public_gtm_config() -> JSONResponse:
    """Public GTM container id for the browser tag.

    No auth requirement, and only the container id leaves the server.
    Always 200: demo mode and database errors fail closed to an empty id.
    """
    return json_response({"ok": True, "container_id": await _gtm_public_container_id()})


@app.get("/api/admin/gtm/settings")
async def admin_gtm_settings_get(request: Request) -> JSONResponse:
    """Current GTM settings (container/server/measurement, secret presence)."""
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    try:
        async with SupabaseClient.from_env() as db:
            settings = await _gtm_fetch_settings(db)
    except Exception as exc:
        logger.warning("gtm settings load failed (%s)", type(exc).__name__)
        return _server_error()
    return json_response(_gtm_settings_payload(settings))


@app.put("/api/admin/gtm/settings")
async def admin_gtm_settings_put(request: Request) -> JSONResponse:
    """Validate and upsert the gtm_* settings keys."""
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
    container_raw = body.get("container_id")
    container_id = _text(container_raw)
    if container_raw is not None and not isinstance(container_raw, str):
        fields["container_id"] = "invalid"
    elif container_id and not GTM_CONTAINER_RE.fullmatch(container_id):
        fields["container_id"] = "invalid"

    server_raw = body.get("server_url")
    server_url = _text(server_raw).rstrip("/")
    if server_raw is not None and not isinstance(server_raw, str):
        fields["server_url"] = "invalid"
    elif server_url and not GTM_SERVER_URL_RE.fullmatch(server_url):
        fields["server_url"] = "invalid"

    measurement_raw = body.get("measurement_id")
    measurement_id = _text(measurement_raw)
    if measurement_raw is not None and not isinstance(measurement_raw, str):
        fields["measurement_id"] = "invalid"
    elif measurement_id and not GTM_MEASUREMENT_RE.fullmatch(measurement_id):
        fields["measurement_id"] = "invalid"

    server_forward_raw = body.get("server_forward", False)
    if not isinstance(server_forward_raw, bool):
        fields["server_forward"] = "invalid"
        server_forward = False
    else:
        server_forward = server_forward_raw
    if fields:
        return _analytics_validation_error(fields)

    settings = {
        "container_id": container_id,
        "server_url": server_url,
        "measurement_id": measurement_id,
        "server_forward": server_forward,
    }
    try:
        async with SupabaseClient.from_env() as db:
            await _gtm_save_settings(db, settings)
    except Exception as exc:
        logger.warning("gtm settings save failed (%s)", type(exc).__name__)
        return _server_error()
    return json_response(_gtm_settings_payload(settings))


@app.post("/api/admin/gtm/test")
async def admin_gtm_test(request: Request) -> JSONResponse:
    """Send one sample test_event through the same forwarder. Logs nothing."""
    csrf_error = _require_admin_csrf(request)
    if csrf_error is not None:
        return csrf_error
    admin = await require_ready(request)
    if isinstance(admin, JSONResponse):
        return admin
    if is_demo():
        return _admin_not_configured()
    body, body_error = await _read_json_body(request)
    if body_error is not None:
        return body_error
    try:
        async with SupabaseClient.from_env() as db:
            settings = await _gtm_fetch_settings(db)
    except Exception as exc:
        logger.warning("gtm test settings load failed (%s)", type(exc).__name__)
        return _server_error()
    if not settings["measurement_id"] or not _gtm_api_secret():
        return json_response({"ok": False, "error": "not_configured"}, 502)

    sample_row = {
        "event": "test_event",
        "visitor_id": str(uuid.uuid4()),
        "session_id": str(uuid.uuid4()),
        "ts": _iso_timestamp(_now_utc()),
        "path": "/",
        "page_location": _admin_origin(request) + "/",
        "referrer_host": "",
        "lang": "en",
        "consent": "granted",
        "extra": {},
    }
    # An explicit admin test bypasses the server_forward toggle (the beacon
    # gate); measurement/secret/demo checks still apply inside the helper.
    status = await _gtm_forward_event(sample_row, settings, force=True)
    if status is None or not (200 <= status < 300):
        return json_response({"ok": False, "error": "forward_failed"}, 502)
    return json_response(
        {
            "ok": True,
            "transport": "server" if settings["server_url"] else "direct",
            "status": status,
        }
    )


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
