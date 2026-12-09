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
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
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
        allow_methods=["GET", "POST"],
        allow_headers=["content-type"],
        allow_credentials=False,
    )

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


def _supabase_config() -> tuple[str, str]:
    """Return the current Supabase URL and service role key, or empty strings."""
    url = os.environ.get("SUPABASE_URL", "").strip()
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    return url, key


def is_demo() -> bool:
    """True when the API must not touch a database.

    DEMO_MODE can force it for a demo deploy; missing Supabase settings put a
    fresh checkout in demo mode automatically so the form never breaks.
    """
    flag = os.environ.get("DEMO_MODE", "").strip().lower() in ("1", "true", "yes", "on")
    url, key = _supabase_config()
    return flag or not url or not key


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


def _not_found() -> JSONResponse:
    """One generic body for invalid and unknown codes alike."""
    return json_response({"ok": False, "error": "not_found"}, 404)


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
    """Always 200: demo/live mode plus one boolean per expected table.

    Only booleans leave the server. A probe failure (missing table, bad key,
    network) is reported as false and never as an error message, URL or stack
    trace, so the payload is safe to expose publicly.
    """
    if is_demo():
        return json_response({"ok": True, "mode": "demo", "tables": None})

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

    return json_response({"ok": True, "mode": "live", "tables": tables})


# ---------------------------------------------------------------------------
# Error handling: JSON everywhere, no stack traces ever
# ---------------------------------------------------------------------------


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Turn framework 404s and 405s into the same clean JSON shape."""
    if exc.status_code == 405:
        headers = {}
        for name, value in (exc.headers or {}).items():
            if name.lower() == "allow":
                headers["Allow"] = value
                break
        return json_response({"ok": False, "error": "method"}, 405, headers)
    if exc.status_code == 404:
        return _not_found()
    return json_response({"ok": False, "error": "request_failed"}, exc.status_code)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Last line of defence: log the type only, return a generic 500."""
    logger.warning("unhandled api error (%s)", type(exc).__name__)
    return _server_error()
