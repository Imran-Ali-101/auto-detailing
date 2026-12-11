/*
 * Gulf Standard preview store.
 *
 * One versioned localStorage document behind the client-side preview
 * dashboard and the tracking page. Sections are kept separate so analytics,
 * facebook and settings can be added later without touching orders.
 *
 *   gs_preview_v1 = {
 *     version: 1,
 *     seededAt, updatedAt,
 *     sections: { orders: { items, events }, analytics: {}, facebook: {}, gtm: {}, settings: {} }
 *   }
 *
 * Nothing here talks to the API. Real tracking codes never read this store.
 */
(function () {
  'use strict';

  var KEY = 'gs_preview_v1';
  var VERSION = 1;
  var STATUS_FLOW = ['new', 'confirmed', 'checked_in', 'in_progress', 'quality_check', 'ready', 'completed'];
  var STATUSES = STATUS_FLOW.concat(['cancelled']);
  var NAMES = [
    'Ana Martinez', 'Marco Ruiz', 'Priya Shah', 'Luis Ortega', 'Dana Brooks',
    'Eli Thompson', 'Sofia Reyes', 'Noah Kim', 'Maya Patel', 'Carlos Vega',
    'Grace Lee', 'Tomas Rivera', 'Jade Wilson', 'Omar Haddad'
  ];
  var VEHICLES = ['sedan', 'suv', 'truck'];
  var SERVICES = ['wash', 'polish', 'ceramic', 'interior'];
  var PACKAGES = ['essential', 'signature', 'ultimate'];
  var WINDOWS = ['morning', 'midday', 'afternoon'];
  var LOCATIONS = ['mobile', 'studio'];
  var CODE_ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789';
  var memoryRaw = null;

  function clone(value) {
    return JSON.parse(JSON.stringify(value));
  }

  function pad(n) {
    return n < 10 ? '0' + n : String(n);
  }

  function isoDate(date) {
    return date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' + pad(date.getDate());
  }

  function addDays(base, days) {
    var copy = new Date(base.getTime());
    copy.setDate(copy.getDate() + days);
    return copy;
  }

  function stamp(date, hour) {
    var copy = new Date(date.getTime());
    copy.setHours(hour || 9, 15, 0, 0);
    return copy.toISOString();
  }

  function pick(list, index) {
    return list[index % list.length];
  }

  function randomCode() {
    var code = '';
    for (var i = 0; i < 4; i += 1) {
      code += CODE_ALPHABET.charAt(Math.floor(Math.random() * CODE_ALPHABET.length));
    }
    return code;
  }

  function normalizeCode(value) {
    return String(value == null ? '' : value).trim().toUpperCase().replace(/[^A-Z0-9]/g, '');
  }

  function readRaw() {
    try {
      return window.localStorage.getItem(KEY);
    } catch (e) {
      return memoryRaw;
    }
  }

  function writeRaw(value) {
    try {
      window.localStorage.setItem(KEY, value);
    } catch (e) {
      memoryRaw = value;
    }
  }

  function emptySections() {
    return { orders: { items: [], events: {} }, analytics: { seededAt: null, events: [] }, facebook: {}, gtm: {}, settings: {}, messages: { items: [] } };
  }

  /* Migration path: keep orders written by an older flat shape, and fill any
     section added in a later version with an empty object. */
  function migrate(raw) {
    if (!raw || typeof raw !== 'object') return null;
    var store = raw;
    if (store.version !== VERSION || !store.sections || !Array.isArray(store.sections.orders && store.sections.orders.items)) {
      var legacyItems = Array.isArray(store.orders) ? store.orders : (Array.isArray(store.items) ? store.items : null);
      if (!legacyItems) return null;
      store = {
        version: VERSION,
        seededAt: store.seededAt || new Date().toISOString(),
        updatedAt: store.updatedAt || new Date().toISOString(),
        sections: { orders: { items: legacyItems, events: store.events && typeof store.events === 'object' ? store.events : {} }, analytics: {}, facebook: {}, gtm: {}, settings: {}, messages: { items: [] } }
      };
    }
    var defaults = emptySections();
    Object.keys(defaults).forEach(function (name) {
      if (!store.sections[name] || typeof store.sections[name] !== 'object') store.sections[name] = defaults[name];
    });
    if (!Array.isArray(store.sections.orders.items)) store.sections.orders.items = [];
    if (!store.sections.orders.events || typeof store.sections.orders.events !== 'object') store.sections.orders.events = {};
    if (!store.sections.analytics || typeof store.sections.analytics !== 'object') store.sections.analytics = defaults.analytics;
    if (!Array.isArray(store.sections.analytics.events)) store.sections.analytics.events = [];
    /* Fill analytics on migration when empty and helper is present */
    if (store.sections.analytics.events.length === 0 && window.GulfPreviewAnalytics && typeof window.GulfPreviewAnalytics.seed === 'function') {
      seedAnalytics(store.sections, new Date());
    }
    /* Ensure booked visitor IDs are tied to orders when analytics exist */
    if (store.sections.analytics.events.length > 0) {
      var hasTied = store.sections.orders.items.some(function (o) { return !!o.visitor_id; });
      if (!hasTied) tieBookedVisitors(store.sections);
    }
    /* Fill facebook on migration when empty and helper is present */
    ensureFacebook(store);
    /* Fill gtm on migration when missing and helper is present */
    ensureGtm(store);
    /* Fill messages on migration when missing or empty */
    ensureMessages(store);
    store.version = VERSION;
    return store;
  }

  function eventRow(order, status, at, note, visible, who) {
    return {
      id: 'ev-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 7),
      booking_id: order.id,
      status: status,
      note: note || '',
      customer_visible: visible !== false,
      changed_by: who || 'preview',
      created_at: at
    };
  }

  function seedOrder(index, now) {
    var status = STATUSES[index % STATUSES.length];
    var created = addDays(now, -(22 - index));
    var code = 'GS-DEMO-' + randomCode();
    var order = {
      id: 'prev-' + (index + 1) + '-' + randomCode().toLowerCase(),
      tracking_code: code,
      name: pick(NAMES, index),
      phone: '+1 (813) 555-01' + pad(10 + index),
      email: index % 3 === 0 ? 'sample' + (index + 1) + '@example.com' : '',
      vehicle: pick(VEHICLES, index),
      service: pick(SERVICES, index + 1),
      package: pick(PACKAGES, index),
      coating: index % 4 === 0,
      location_type: pick(LOCATIONS, index + 2),
      preferred_date: isoDate(addDays(now, (index % 10) - 3)),
      time_window: pick(WINDOWS, index),
      notes: index % 4 === 1 ? 'Please call when you arrive.' : '',
      status: status,
      estimated_ready: isoDate(addDays(now, (index % 10) - 1)),
      internal_notes: index % 5 === 2 ? 'Sample internal note.' : '',
      lang: 'en',
      created_at: stamp(created, 9 + (index % 6)),
      updated_at: stamp(created, 16 + (index % 4))
    };
    var path = status === 'cancelled' ? ['new', 'cancelled'] : STATUS_FLOW.slice(0, STATUS_FLOW.indexOf(status) + 1);
    var events = path.map(function (step, stepIndex) {
      var note = step === 'new' ? 'Request received' : (step === 'cancelled' ? 'Cancelled by the studio' : 'Moved to ' + step);
      return eventRow(order, step, new Date(created.getTime() + stepIndex * 6 * 60 * 60 * 1000).toISOString(), note, true, 'preview');
    });
    return { order: order, events: events };
  }

  function tieBookedVisitors(sections) {
    var bookedIds = [];
    if (window.GulfPreviewAnalytics && typeof window.GulfPreviewAnalytics.bookedVisitorIds === 'function') {
      bookedIds = window.GulfPreviewAnalytics.bookedVisitorIds() || [];
    }
    /* Fallback: derive from analytics events (visitors who submitted a booking) */
    if (!bookedIds.length && sections.analytics && Array.isArray(sections.analytics.events)) {
      var seen = {};
      sections.analytics.events.forEach(function (e) {
        if (e && e.event === 'booking_submit' && e.visitor_id && !seen[e.visitor_id]) {
          seen[e.visitor_id] = true;
          bookedIds.push(e.visitor_id);
        }
      });
    }
    if (!bookedIds.length) return;
    /* Assign booked visitor IDs to orders that reached a booking-like state.
       This makes preview visitor rows show booked=true and ties funnel counts. */
    var candidates = sections.orders.items.filter(function (o) {
      return o.status !== 'cancelled';
    });
    for (var i = 0; i < candidates.length && i < bookedIds.length; i++) {
      candidates[i].visitor_id = bookedIds[i];
    }
  }

  function seedAnalytics(sections, now) {
    if (window.GulfPreviewAnalytics && typeof window.GulfPreviewAnalytics.seed === 'function') {
      sections.analytics.seededAt = new Date().toISOString();
      sections.analytics.events = window.GulfPreviewAnalytics.seed(now);
      tieBookedVisitors(sections);
    }
  }

  function seedFacebook(sections, now) {
    if (window.GulfPreviewFacebook && typeof window.GulfPreviewFacebook.seed === 'function') {
      var seeded = window.GulfPreviewFacebook.seed(now) || {};
      sections.facebook = {
        seededAt: new Date().toISOString(),
        settings: seeded.settings || { pixel_id: '123456789012345', mode: 'manual', test_event_code: '' },
        customers: Array.isArray(seeded.customers) ? seeded.customers : [],
        events: Array.isArray(seeded.events) ? seeded.events : []
      };
    }
  }

  var _seedingFacebook = false;
  function ensureFacebook(store) {
    if (!store.sections.facebook || typeof store.sections.facebook !== 'object') {
      store.sections.facebook = {};
    }
    var fb = store.sections.facebook;
    var missingOrEmpty = !Array.isArray(fb.customers) || fb.customers.length === 0 || !Array.isArray(fb.events) || fb.events.length === 0;
    if (missingOrEmpty && !_seedingFacebook && window.GulfPreviewFacebook && typeof window.GulfPreviewFacebook.seed === 'function') {
      _seedingFacebook = true;
      try {
        seedFacebook(store.sections, new Date());
        write(store);
      } finally {
        _seedingFacebook = false;
      }
      return true;
    }
    if (!fb.settings) fb.settings = { pixel_id: '123456789012345', mode: 'manual', test_event_code: '' };
    if (!Array.isArray(fb.customers)) fb.customers = [];
    if (!Array.isArray(fb.events)) fb.events = [];
    return false;
  }

  function gtmDefaultSettings() {
    return { container_id: 'GTM-XXXXXXX', server_url: '', measurement_id: 'G-XXXXXXX', server_forward: false };
  }

  function seedGtm(sections, now) {
    if (window.GulfPreviewGtm && typeof window.GulfPreviewGtm.seed === 'function') {
      var seeded = window.GulfPreviewGtm.seed(now) || {};
      sections.gtm = {
        seededAt: new Date().toISOString(),
        settings: seeded.settings || gtmDefaultSettings(),
        apiSecretSet: true,
        lastTest: null
      };
    }
  }

  var _seedingGtm = false;
  function ensureGtm(store) {
    if (!store.sections.gtm || typeof store.sections.gtm !== 'object') {
      store.sections.gtm = {};
    }
    var gtm = store.sections.gtm;
    var missing = !gtm.settings || typeof gtm.settings !== 'object';
    if (missing && !_seedingGtm && window.GulfPreviewGtm && typeof window.GulfPreviewGtm.seed === 'function') {
      _seedingGtm = true;
      try {
        seedGtm(store.sections, new Date());
        write(store);
      } finally {
        _seedingGtm = false;
      }
      return true;
    }
    if (missing) gtm.settings = gtmDefaultSettings();
    if (typeof gtm.settings.container_id !== 'string') gtm.settings.container_id = '';
    if (typeof gtm.settings.server_url !== 'string') gtm.settings.server_url = '';
    if (typeof gtm.settings.measurement_id !== 'string') gtm.settings.measurement_id = '';
    if (typeof gtm.settings.server_forward !== 'boolean') {
      gtm.settings.server_forward = typeof gtm.settings.gtm_server_forward === 'boolean' ? gtm.settings.gtm_server_forward : false;
    }
    if (typeof gtm.apiSecretSet !== 'boolean') gtm.apiSecretSet = true;
    if (!Object.prototype.hasOwnProperty.call(gtm, 'lastTest')) gtm.lastTest = null;
    return false;
  }

  function seedMessages(sections, now) {
    var base = now instanceof Date ? now : new Date();
    sections.messages = {
      items: [
        {
          id: 'a1111111-1111-4111-8111-000000000001',
          name: 'Maria Santos',
          whatsapp: '18135550142',
          message: 'Hi, do you have availability this Saturday morning for a full interior detail on a midsize SUV? I would like to know how long it usually takes.',
          lang: 'en',
          status: 'new',
          created_at: stamp(addDays(base, -1), 9),
          updated_at: stamp(addDays(base, -1), 9)
        },
        {
          id: 'a1111111-1111-4111-8111-000000000002',
          name: 'Jorge Ramirez',
          whatsapp: '18135550143',
          message: 'Hola, ¿cuál es el precio de un lavado y encerado para una camioneta? También quiero saber si van a domicilio en Cape Coral.',
          lang: 'es',
          status: 'new',
          created_at: stamp(addDays(base, -2), 14),
          updated_at: stamp(addDays(base, -2), 14)
        },
        {
          id: 'a1111111-1111-4111-8111-000000000003',
          name: 'Tyler Brooks',
          whatsapp: '18135550144',
          message: 'I booked last week and the team did an amazing job on my truck. The ceramic coating looks incredible. Just wanted to say thanks!',
          lang: 'en',
          status: 'read',
          created_at: stamp(addDays(base, -4), 11),
          updated_at: stamp(addDays(base, -3), 10)
        },
        {
          id: 'a1111111-1111-4111-8111-000000000004',
          name: 'Elena Morales',
          whatsapp: null,
          message: 'Necesito reprogramar mi cita del jueves. ¿Tienen espacio el viernes por la tarde? Mi código de seguimiento es GS-1008.',
          lang: 'es',
          status: 'new',
          created_at: stamp(addDays(base, -5), 16),
          updated_at: stamp(addDays(base, -5), 16)
        },
        {
          id: 'a1111111-1111-4111-8111-000000000005',
          name: 'Chris Nolan',
          whatsapp: '18135550145',
          message: 'My last appointment started late and there was still some dust left on the dashboard. Can someone follow up with me about a touch-up?',
          lang: 'en',
          status: 'read',
          created_at: stamp(addDays(base, -7), 13),
          updated_at: stamp(addDays(base, -6), 9)
        },
        {
          id: 'a1111111-1111-4111-8111-000000000006',
          name: 'Alex Promo',
          whatsapp: '18135550146',
          message: 'Hello, we can help you get more leads for your business with our marketing package. Reply YES to get started.',
          lang: 'en',
          status: 'archived',
          created_at: stamp(addDays(base, -10), 8),
          updated_at: stamp(addDays(base, -9), 8)
        }
      ]
    };
  }

  var _seedingMessages = false;
  function ensureMessages(store) {
    if (!store.sections.messages || typeof store.sections.messages !== 'object') {
      store.sections.messages = { items: [] };
    }
    var messages = store.sections.messages;
    if (!Array.isArray(messages.items)) messages.items = [];
    var missingOrEmpty = messages.items.length === 0;
    if (missingOrEmpty && !_seedingMessages) {
      _seedingMessages = true;
      try {
        seedMessages(store.sections, new Date());
        write(store);
      } finally {
        _seedingMessages = false;
      }
      return true;
    }
    /* Backward compatibility: browsers seeded before the whatsapp field
       existed have items without it. Backfill known seeded ids only when
       whatsapp is undefined; never overwrite an existing value (including
       an explicit null). */
    var whatsappById = {
      'a1111111-1111-4111-8111-000000000001': '18135550142',
      'a1111111-1111-4111-8111-000000000002': '18135550143',
      'a1111111-1111-4111-8111-000000000003': '18135550144',
      'a1111111-1111-4111-8111-000000000004': null,
      'a1111111-1111-4111-8111-000000000005': '18135550145',
      'a1111111-1111-4111-8111-000000000006': '18135550146'
    };
    var backfilled = false;
    messages.items.forEach(function (item) {
      if (item && item.whatsapp === undefined &&
          Object.prototype.hasOwnProperty.call(whatsappById, item.id)) {
        item.whatsapp = whatsappById[item.id];
        backfilled = true;
      }
    });
    if (backfilled) write(store);
    return backfilled;
  }

  function seed() {
    var now = new Date();
    var sections = emptySections();
    for (var i = 0; i < 14; i += 1) {
      var seeded = seedOrder(i, now);
      sections.orders.items.push(seeded.order);
      sections.orders.events[seeded.order.id] = seeded.events;
    }
    /* Seed analytics events if the helper is available */
    seedAnalytics(sections, now);
    /* Seed facebook events if the helper is available */
    seedFacebook(sections, now);
    /* Seed gtm settings if the helper is available */
    seedGtm(sections, now);
    /* Seed sample messages */
    seedMessages(sections, now);
    var store = {
      version: VERSION,
      seededAt: new Date().toISOString(),
      updatedAt: new Date().toISOString(),
      sections: sections
    };
    writeRaw(JSON.stringify(store));
    return store;
  }

  function read() {
    var raw = readRaw();
    if (!raw) return seed();
    try {
      var migrated = migrate(JSON.parse(raw));
      if (migrated) {
        if (JSON.stringify(migrated) !== raw) writeRaw(JSON.stringify(migrated));
        return migrated;
      }
    } catch (e) {
      /* fall through to a fresh seed */
    }
    return seed();
  }

  function write(store) {
    store.updatedAt = new Date().toISOString();
    writeRaw(JSON.stringify(store));
    return store;
  }

  function ensure() {
    return read();
  }

  function reset() {
    try {
      window.localStorage.removeItem(KEY);
    } catch (e) {
      memoryRaw = null;
    }
    return seed();
  }

  function analyticsEvents() {
    var store = read();
    /* Ensure analytics section is seeded if empty but helper exists */
    if ((!store.sections.analytics.events || store.sections.analytics.events.length === 0) &&
        window.GulfPreviewAnalytics && typeof window.GulfPreviewAnalytics.seed === 'function') {
      var now = new Date();
      store.sections.analytics.seededAt = new Date().toISOString();
      store.sections.analytics.events = window.GulfPreviewAnalytics.seed(now);
      tieBookedVisitors(store.sections);
      write(store);
    } else if (store.sections.analytics.events.length > 0) {
      var hasTied = store.sections.orders.items.some(function (o) { return !!o.visitor_id; });
      if (!hasTied && window.GulfPreviewAnalytics && typeof window.GulfPreviewAnalytics.bookedVisitorIds === 'function') {
        tieBookedVisitors(store.sections);
        if (store.sections.orders.items.some(function (o) { return !!o.visitor_id; })) write(store);
      }
    }
    return store.sections.analytics.events.slice();
  }

  function listOrders(filters) {
    var store = read();
    var options = filters || {};
    var status = String(options.status || '').trim();
    var q = String(options.q || '').trim().toLowerCase();
    var date = String(options.date || '').trim();
    var page = Math.max(1, parseInt(options.page, 10) || 1);
    var perPage = Math.min(50, Math.max(1, parseInt(options.perPage, 10) || 20));

    var items = store.sections.orders.items.filter(function (order) {
      if (status && order.status !== status) return false;
      if (date && order.preferred_date !== date) return false;
      if (q) {
        var haystack = [order.tracking_code, order.name, order.phone].join(' ').toLowerCase();
        if (haystack.indexOf(q) === -1) return false;
      }
      return true;
    }).sort(function (a, b) {
      return String(b.created_at).localeCompare(String(a.created_at));
    });

    var offset = (page - 1) * perPage;
    return {
      ok: true,
      items: clone(items.slice(offset, offset + perPage)),
      page: page,
      perPage: perPage,
      hasMore: items.length > offset + perPage
    };
  }

  function getOrder(id) {
    var store = read();
    var order = store.sections.orders.items.filter(function (item) { return item.id === id; })[0];
    if (!order) return { ok: false, error: 'not_found', status: 404 };
    var events = (store.sections.orders.events[id] || []).slice().sort(function (a, b) {
      return String(a.created_at).localeCompare(String(b.created_at));
    });
    return { ok: true, booking: clone(order), events: clone(events) };
  }

  function updateOrder(id, payload) {
    var store = read();
    var body = payload || {};
    var order = store.sections.orders.items.filter(function (item) { return item.id === id; })[0];
    if (!order) return { ok: false, error: 'not_found', status: 404 };

    var fields = {};
    var nextStatus = null;
    if (Object.prototype.hasOwnProperty.call(body, 'status')) {
      nextStatus = STATUSES.indexOf(String(body.status)) === -1 ? null : String(body.status);
      if (!nextStatus) fields.status = 'invalid';
    }
    if (Object.prototype.hasOwnProperty.call(body, 'estimatedReady')) {
      var ready = body.estimatedReady;
      if (ready != null && String(ready).trim() && !/^\d{4}-\d{2}-\d{2}$/.test(String(ready))) fields.estimatedReady = 'invalid';
    }
    if (Object.prototype.hasOwnProperty.call(body, 'internalNotes') && body.internalNotes != null && String(body.internalNotes).length > 2000) {
      fields.internalNotes = 'too_long';
    }
    if (Object.keys(fields).length) return { ok: false, error: 'validation', fields: fields, status: 400 };

    var previous = order.status;
    if (nextStatus) order.status = nextStatus;
    if (Object.prototype.hasOwnProperty.call(body, 'estimatedReady')) order.estimated_ready = String(body.estimatedReady || '').trim() || null;
    if (Object.prototype.hasOwnProperty.call(body, 'internalNotes')) order.internal_notes = body.internalNotes == null ? null : String(body.internalNotes);
    order.updated_at = new Date().toISOString();

    if (nextStatus && nextStatus !== previous) {
      var note = body.customerNote == null ? '' : String(body.customerNote).trim();
      var visible = body.customerVisible === false ? false : true;
      if (!store.sections.orders.events[id]) store.sections.orders.events[id] = [];
      store.sections.orders.events[id].push(eventRow(order, nextStatus, order.updated_at, note, visible, 'preview'));
    }

    write(store);
    return { ok: true, booking: clone(order) };
  }

  function summary() {
    var store = read();
    var counts = {};
    STATUSES.forEach(function (status) { counts[status] = 0; });
    var today = isoDate(new Date());
    var todayNew = 0;
    store.sections.orders.items.forEach(function (order) {
      if (counts[order.status] != null) counts[order.status] += 1;
      if (order.status === 'new' && String(order.created_at).slice(0, 10) === today) todayNew += 1;
    });
    return { ok: true, counts: counts, todayNew: todayNew };
  }

  function isDemoCode(code, prefix) {
    var normalized = normalizeCode(code);
    var head = normalizeCode(prefix || 'GS') + 'DEMO';
    return normalized.indexOf(head) === 0;
  }

  function trackingOrder(code) {
    var store = read();
    var normalized = normalizeCode(code);
    var order = store.sections.orders.items.filter(function (item) {
      return normalizeCode(item.tracking_code) === normalized;
    })[0];
    if (!order) {
      var now = new Date();
      var status = 'new';
      order = {
        id: 'prev-track-' + normalized.toLowerCase(),
        tracking_code: String(code || '').trim().toUpperCase(),
        name: 'Sample Customer',
        phone: '+1 (813) 555-0199',
        email: '',
        vehicle: 'sedan',
        service: 'wash',
        package: 'essential',
        coating: false,
        location_type: 'mobile',
        preferred_date: isoDate(now),
        time_window: 'morning',
        notes: '',
        status: status,
        estimated_ready: isoDate(addDays(now, 1)),
        internal_notes: '',
        lang: 'en',
        created_at: stamp(now, 9),
        updated_at: stamp(now, 9)
      };
      store.sections.orders.items.push(order);
      store.sections.orders.events[order.id] = [eventRow(order, status, order.created_at, 'Request received', true, 'preview')];
      write(store);
    }
    var events = (store.sections.orders.events[order.id] || []).slice().sort(function (a, b) {
      return String(a.created_at).localeCompare(String(b.created_at));
    });
    return { order: order, events: events };
  }

  function trackingFor(code) {
    var found = trackingOrder(code);
    var first = String(found.order.name || '').trim().split(/\s+/)[0] || '';
    return {
      ok: true,
      tracking_code: found.order.tracking_code,
      first_name: first,
      vehicle: found.order.vehicle,
      service: found.order.service,
      location_type: found.order.location_type,
      status: found.order.status,
      estimated_ready: found.order.estimated_ready || null,
      timeline: found.events.map(function (event) {
        return { status: event.status, at: event.created_at, note: event.note };
      }),
      demo: true
    };
  }

  function facebookSection() {
    var store = read();
    ensureFacebook(store);
    return store.sections.facebook;
  }

  function facebookEvents() {
    var fb = facebookSection();
    return clone(Array.isArray(fb.events) ? fb.events : []);
  }

  function facebookCustomers() {
    var fb = facebookSection();
    return clone(Array.isArray(fb.customers) ? fb.customers : []);
  }

  function facebookSettings() {
    var fb = facebookSection();
    var settings = fb.settings || {};
    return clone({
      pixel_id: settings.pixel_id || '',
      mode: settings.mode || 'manual',
      test_event_code: settings.test_event_code || ''
    });
  }

  function facebookSaveSettings(patch) {
    var store = read();
    ensureFacebook(store);
    var fb = store.sections.facebook;
    var next = patch || {};
    if (!fb.settings || typeof fb.settings !== 'object') {
      fb.settings = { pixel_id: '', mode: 'manual', test_event_code: '' };
    }
    if (Object.prototype.hasOwnProperty.call(next, 'pixel_id')) fb.settings.pixel_id = String(next.pixel_id || '').trim();
    if (Object.prototype.hasOwnProperty.call(next, 'mode')) fb.settings.mode = String(next.mode || 'manual').trim() || 'manual';
    if (Object.prototype.hasOwnProperty.call(next, 'test_event_code')) fb.settings.test_event_code = String(next.test_event_code || '').trim();
    write(store);
    return facebookSettings();
  }

  function facebookAppendEvent(event) {
    var store = read();
    ensureFacebook(store);
    var fb = store.sections.facebook;
    if (!Array.isArray(fb.events)) fb.events = [];
    var row = clone(event || {});
    if (!row.id) row.id = 'fb-ev-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 7);
    if (!row.ts) row.ts = new Date().toISOString();
    fb.events.unshift(row);
    write(store);
    return clone(row);
  }

  function facebookMarkSent(bookingIds) {
    var store = read();
    ensureFacebook(store);
    var fb = store.sections.facebook;
    var ids = Array.isArray(bookingIds) ? bookingIds.map(function (v) { return String(v); }) : [];
    var nowIso = new Date().toISOString();
    var changed = [];
    (fb.customers || []).forEach(function (customer) {
      if (ids.indexOf(String(customer.booking_id)) === -1) return;
      customer.fb_status = 'sent';
      customer.fb_sent_at = nowIso;
      customer.fb_last_error = null;
      customer.has_event_id = true;
      changed.push(String(customer.booking_id));
    });
    write(store);
    return { ok: true, updated: changed };
  }

  function facebookClearMatchData(bookingId) {
    var store = read();
    ensureFacebook(store);
    var fb = store.sections.facebook;
    var id = String(bookingId);
    var found = null;
    (fb.customers || []).forEach(function (customer) {
      if (String(customer.booking_id) !== id) return;
      /* Clear fbp/fbc-like match flags/values for this customer. */
      customer.fbp = null;
      customer.fbc = null;
      customer.fb_match_cleared = true;
      customer.fb_match_cleared_at = new Date().toISOString();
      found = customer;
    });
    if (!found) return { ok: false, error: 'not_found', status: 404 };
    write(store);
    return { ok: true, booking_id: found.booking_id };
  }

  function gtmSection() {
    var store = read();
    ensureGtm(store);
    return store.sections.gtm;
  }

  function gtmSettings() {
    var section = gtmSection();
    var settings = section.settings || {};
    return clone({
      container_id: typeof settings.container_id === 'string' ? settings.container_id : '',
      server_url: typeof settings.server_url === 'string' ? settings.server_url : '',
      measurement_id: typeof settings.measurement_id === 'string' ? settings.measurement_id : '',
      server_forward: typeof settings.server_forward === 'boolean' ? settings.server_forward : false,
      api_secret_set: section.apiSecretSet !== false
    });
  }

  function gtmSaveSettings(patch) {
    var store = read();
    ensureGtm(store);
    var section = store.sections.gtm;
    var next = patch || {};
    if (!section.settings || typeof section.settings !== 'object') {
      section.settings = gtmDefaultSettings();
    }
    if (Object.prototype.hasOwnProperty.call(next, 'container_id')) section.settings.container_id = String(next.container_id || '').trim();
    if (Object.prototype.hasOwnProperty.call(next, 'server_url')) section.settings.server_url = String(next.server_url || '').trim();
    if (Object.prototype.hasOwnProperty.call(next, 'measurement_id')) section.settings.measurement_id = String(next.measurement_id || '').trim();
    if (Object.prototype.hasOwnProperty.call(next, 'server_forward')) section.settings.server_forward = !!next.server_forward;
    write(store);
    return gtmSettings();
  }

  function gtmRecordTest(test) {
    var store = read();
    ensureGtm(store);
    var section = store.sections.gtm;
    var row = clone(test || {});
    if (!row.ts) row.ts = new Date().toISOString();
    section.lastTest = row;
    write(store);
    return clone(row);
  }

  function messagesList(filters) {
    var store = read();
    ensureMessages(store);
    var options = filters || {};
    var status = String(options.status || '').trim();
    var page = Math.max(1, parseInt(options.page, 10) || 1);
    var perPage = Math.min(50, Math.max(1, parseInt(options.perPage, 10) || 20));

    var items = (store.sections.messages.items || []).filter(function (message) {
      if (status && message.status !== status) return false;
      return true;
    }).sort(function (a, b) {
      return String(b.created_at || '').localeCompare(String(a.created_at || ''));
    });

    var offset = (page - 1) * perPage;
    return {
      ok: true,
      items: clone(items.slice(offset, offset + perPage)),
      page: page,
      perPage: perPage,
      hasMore: items.length > offset + perPage
    };
  }

  function messagesDetail(id) {
    var store = read();
    ensureMessages(store);
    var message = (store.sections.messages.items || []).filter(function (item) { return item.id === id; })[0];
    if (!message) return { ok: false, error: 'not_found', status: 404 };
    return { ok: true, message: clone(message) };
  }

  function messagesUpdate(id, payload) {
    var store = read();
    ensureMessages(store);
    var body = payload || {};
    var items = store.sections.messages.items || [];
    var message = null;
    for (var i = 0; i < items.length; i += 1) {
      if (items[i].id === id) {
        message = items[i];
        break;
      }
    }
    if (!message) return { ok: false, error: 'not_found', status: 404 };

    var nextStatus = String(body.status || '').trim();
    if (['new', 'read', 'archived'].indexOf(nextStatus) === -1) {
      return { ok: false, error: 'invalid_status', status: 400 };
    }

    message.status = nextStatus;
    message.updated_at = new Date().toISOString();
    write(store);
    return { ok: true, message: clone(message) };
  }

  window.GulfPreviewStore = {
    KEY: KEY,
    VERSION: VERSION,
    STATUSES: STATUSES.slice(),
    normalizeCode: normalizeCode,
    ensure: ensure,
    read: read,
    reset: reset,
    listOrders: listOrders,
    getOrder: getOrder,
    updateOrder: updateOrder,
    summary: summary,
    analyticsEvents: analyticsEvents,
    isDemoCode: isDemoCode,
    trackingFor: trackingFor,
    facebookEvents: facebookEvents,
    facebookCustomers: facebookCustomers,
    facebookSettings: facebookSettings,
    facebookSaveSettings: facebookSaveSettings,
    facebookAppendEvent: facebookAppendEvent,
    facebookMarkSent: facebookMarkSent,
    facebookClearMatchData: facebookClearMatchData,
    gtmSettings: gtmSettings,
    gtmSaveSettings: gtmSaveSettings,
    gtmRecordTest: gtmRecordTest,
    messagesList: messagesList,
    messagesDetail: messagesDetail,
    messagesUpdate: messagesUpdate
  };
})();
