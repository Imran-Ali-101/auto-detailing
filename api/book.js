/*
 * Booking request endpoint — POST /api/book
 *
 * Vercel Node function. Requests are validated here, then written to Supabase
 * with the service role key (RLS is on with no public policies, so this is the
 * only writer). Telegram notifications are optional and never fail a booking.
 *
 * Env vars:
 *   SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY  — enable saving (both required)
 *   TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID     — optional new-booking ping
 *
 * Missing Supabase vars put the endpoint in demo mode: it returns
 * { ok: true, demo: true } and never pretends a request was saved.
 */

const MAX_BODY_BYTES = 10 * 1024;
const RATE_LIMIT_MAX = 5;
const RATE_LIMIT_WINDOW_MS = 10 * 60 * 1000;
const BOOKING_DAYS = 13;
const DAY_MS = 24 * 60 * 60 * 1000;

const VEHICLES = ['sedan', 'suv', 'truck'];
const SERVICES = ['wash', 'polish', 'ceramic', 'interior'];
const LOCATION_TYPES = ['mobile', 'studio'];
const TIME_WINDOWS = ['morning', 'midday', 'afternoon'];
const LANGS = ['en', 'es'];

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const PHONE_RE = /^[0-9+\-(). ]+$/;
const PACKAGE_RE = /^[a-z0-9-]+$/i;
const ISO_DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;

/*
 * Best-effort rate limit. Serverless instances do not share memory, so each
 * warm instance only sees its own slice of traffic. That makes this a cheap
 * abuse speed bump, not a global limit; real enforcement belongs upstream.
 */
const hits = new Map();

const nyDate = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'America/New_York',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit'
});

/* ---------- small helpers ---------- */

function text(value) {
  return typeof value === 'string' ? value.trim() : '';
}

function headerValue(value) {
  if (Array.isArray(value)) return value.length > 0 ? String(value[0]) : '';
  return value === undefined || value === null ? '' : String(value);
}

function send(res, status, payload, headers) {
  res.statusCode = status;
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  res.setHeader('Cache-Control', 'no-store');
  if (headers) {
    Object.keys(headers).forEach(function (name) {
      res.setHeader(name, headers[name]);
    });
  }
  res.end(JSON.stringify(payload));
}

function clientIp(req) {
  const forwarded = headerValue((req.headers || {})['x-forwarded-for']);
  const first = forwarded.split(',')[0].trim();
  if (first) return first;
  return (req.socket && req.socket.remoteAddress) || 'unknown';
}

function parseBody(raw) {
  let body = raw;
  if (typeof body === 'string') {
    try {
      body = JSON.parse(body);
    } catch (error) {
      return {};
    }
  }
  if (!body || typeof body !== 'object' || Array.isArray(body)) return {};
  return body;
}

function isHoneypotFilled(value) {
  if (value === undefined || value === null || value === false) return false;
  return String(value).trim() !== '';
}

/* ---------- dates ---------- */

// "Today" as the customer experiences it in Tampa, not as UTC sees it.
function todayInNewYork() {
  const parts = nyDate.formatToParts(new Date());
  const pick = function (type) {
    const part = parts.find(function (item) {
      return item.type === type;
    });
    return part ? part.value : '';
  };
  return `${pick('year')}-${pick('month')}-${pick('day')}`;
}

// Strict calendar date, returned as a UTC timestamp at midnight, or null.
function parseIsoDate(value) {
  const match = ISO_DATE_RE.exec(value);
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const stamp = Date.UTC(year, month - 1, day);
  const date = new Date(stamp);
  if (
    date.getUTCFullYear() !== year ||
    date.getUTCMonth() !== month - 1 ||
    date.getUTCDate() !== day
  ) {
    return null;
  }
  return stamp;
}

/* ---------- validation ---------- */

function validateBooking(body) {
  const fields = {};

  const name = text(body.name);
  if (!name) fields.name = 'required';
  else if (name.length > 80) fields.name = 'too_long';

  const phone = text(body.phone);
  const phoneDigits = phone.replace(/[^0-9]/g, '');
  if (!phone) fields.phone = 'required';
  else if (phone.length > 20) fields.phone = 'too_long';
  else if (phone.length < 7 || !PHONE_RE.test(phone) || phoneDigits.length < 10) {
    fields.phone = 'invalid';
  }

  const email = text(body.email);
  if (email) {
    if (email.length > 120) fields.email = 'too_long';
    else if (!EMAIL_RE.test(email)) fields.email = 'invalid';
  }

  const vehicle = text(body.vehicle);
  if (!vehicle) fields.vehicle = 'required';
  else if (VEHICLES.indexOf(vehicle) === -1) fields.vehicle = 'invalid';

  const service = text(body.service);
  if (!service) fields.service = 'required';
  else if (SERVICES.indexOf(service) === -1) fields.service = 'invalid';

  const packageName = text(body.package);
  if (packageName) {
    if (packageName.length > 40) fields.package = 'too_long';
    else if (!PACKAGE_RE.test(packageName)) fields.package = 'invalid';
  }

  const coating = body.coating;
  if (typeof coating !== 'boolean') fields.coating = 'invalid';

  const locationType = text(body.locationType);
  if (!locationType) fields.locationType = 'required';
  else if (LOCATION_TYPES.indexOf(locationType) === -1) fields.locationType = 'invalid';

  const preferredDate = text(body.preferredDate);
  const stamp = parseIsoDate(preferredDate);
  const todayStamp = parseIsoDate(todayInNewYork());
  if (!preferredDate) fields.preferredDate = 'required';
  else if (stamp === null) fields.preferredDate = 'invalid';
  else if (todayStamp === null || stamp < todayStamp || stamp > todayStamp + BOOKING_DAYS * DAY_MS) {
    fields.preferredDate = 'out_of_range';
  }

  const timeWindow = text(body.timeWindow);
  if (!timeWindow) fields.timeWindow = 'required';
  else if (TIME_WINDOWS.indexOf(timeWindow) === -1) fields.timeWindow = 'invalid';

  const notes = text(body.notes);
  if (notes.length > 600) fields.notes = 'too_long';

  let lang = text(body.lang);
  if (!lang) lang = 'en';
  else if (LANGS.indexOf(lang) === -1) fields.lang = 'invalid';

  return {
    fields: fields,
    values: {
      name: name,
      phone: phone,
      email: email || null,
      vehicle: vehicle,
      service: service,
      package: packageName || null,
      coating: coating,
      locationType: locationType,
      preferredDate: preferredDate,
      timeWindow: timeWindow,
      notes: notes || null,
      lang: lang
    }
  };
}

/* ---------- rate limit ---------- */

function withinRateLimit(ip) {
  const now = Date.now();

  hits.forEach(function (times, key) {
    const fresh = times.filter(function (stamp) {
      return now - stamp < RATE_LIMIT_WINDOW_MS;
    });
    if (fresh.length === 0) hits.delete(key);
    else hits.set(key, fresh);
  });

  const times = hits.get(ip) || [];
  if (times.length >= RATE_LIMIT_MAX) return false;
  times.push(now);
  hits.set(ip, times);
  return true;
}

/* ---------- persistence ---------- */

async function saveBooking(values, supabaseUrl, serviceKey, req) {
  const userAgent = text(headerValue((req.headers || {})['user-agent'])).slice(0, 300);

  const row = {
    name: values.name,
    phone: values.phone,
    email: values.email,
    vehicle: values.vehicle,
    service: values.service,
    package: values.package,
    coating: values.coating,
    location_type: values.locationType,
    preferred_date: values.preferredDate,
    time_window: values.timeWindow,
    notes: values.notes,
    lang: values.lang,
    user_agent: userAgent || null
  };

  const response = await fetch(`${supabaseUrl.replace(/\/+$/, '')}/rest/v1/bookings`, {
    method: 'POST',
    headers: {
      apikey: serviceKey,
      Authorization: `Bearer ${serviceKey}`,
      'Content-Type': 'application/json',
      Prefer: 'return=minimal'
    },
    body: JSON.stringify(row)
  });

  if (!response.ok) {
    let detail = '';
    try {
      detail = await response.text();
    } catch (error) {
      detail = '';
    }
    // Logged server-side only; the client never sees Supabase details.
    throw new Error(`insert failed (${response.status}): ${detail.slice(0, 300)}`);
  }
}

async function notifyTelegram(values) {
  const token = process.env.TELEGRAM_BOT_TOKEN;
  const chatId = process.env.TELEGRAM_CHAT_ID;
  if (!token || !chatId) return;

  const message = [
    'New booking request',
    `Name: ${values.name}`,
    `Phone: ${values.phone}`,
    `Service: ${values.service}`,
    `Vehicle: ${values.vehicle}`,
    `Date: ${values.preferredDate}`,
    `Window: ${values.timeWindow}`,
    `Lang: ${values.lang}`
  ].join('\n');

  const controller = new AbortController();
  const timer = setTimeout(function () {
    controller.abort();
  }, 3000);

  try {
    const response = await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        chat_id: chatId,
        text: message,
        disable_web_page_preview: true
      }),
      signal: controller.signal
    });
    if (!response.ok) {
      console.error('book: Telegram notification rejected', response.status);
    }
  } catch (error) {
    // A missed ping is annoying, not a failed booking.
    console.error('book: Telegram notification failed:', error && error.message ? error.message : error);
  } finally {
    clearTimeout(timer);
  }
}

/* ---------- handler ---------- */

export default async function handler(req, res) {
  if (req.method !== 'POST') {
    return send(res, 405, { ok: false, error: 'method' }, { Allow: 'POST' });
  }

  const headers = req.headers || {};

  const contentType = headerValue(headers['content-type']).toLowerCase();
  if (contentType.indexOf('application/json') === -1) {
    return send(res, 415, { ok: false, error: 'content_type' });
  }

  const declaredLength = Number(headerValue(headers['content-length']));
  if (Number.isFinite(declaredLength) && declaredLength > MAX_BODY_BYTES) {
    return send(res, 413, { ok: false, error: 'too_large' });
  }
  if (typeof req.body === 'string' && Buffer.byteLength(req.body) > MAX_BODY_BYTES) {
    return send(res, 413, { ok: false, error: 'too_large' });
  }

  if (!withinRateLimit(clientIp(req))) {
    return send(res, 429, { ok: false, error: 'rate_limited' });
  }

  const body = parseBody(req.body);

  // Honeypot: bots that fill "website" get a happy 200 and nothing else.
  if (isHoneypotFilled(body.website)) {
    return send(res, 200, { ok: true });
  }

  const result = validateBooking(body);
  if (Object.keys(result.fields).length > 0) {
    return send(res, 400, { ok: false, error: 'validation', fields: result.fields });
  }

  const supabaseUrl = process.env.SUPABASE_URL;
  const serviceKey = process.env.SUPABASE_SERVICE_ROLE_KEY;
  if (!supabaseUrl || !serviceKey) {
    return send(res, 200, { ok: true, demo: true });
  }

  try {
    await saveBooking(result.values, supabaseUrl, serviceKey, req);
  } catch (error) {
    console.error('book: save failed:', error && error.message ? error.message : error);
    return send(res, 500, { ok: false, error: 'server_error' });
  }

  // Only after a confirmed insert. Failures here are logged, never surfaced.
  await notifyTelegram(result.values);

  return send(res, 200, { ok: true });
}
