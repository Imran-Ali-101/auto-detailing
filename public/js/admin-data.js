/*
 * One data adapter for every admin page.
 *
 * LIVE     calls /api/admin/* exactly as before.
 * PREVIEW  reads and writes the gs_preview_v1 localStorage store through
 *          preview-store.js. It never calls an admin API endpoint.
 *
 * The UI only ever calls AdminData.listBookings / getBooking / updateBooking /
 * summary, so a later section (analytics, facebook, settings) adds a method
 * here instead of a second data path in the templates.
 */
(function () {
  'use strict';

  var MODE_KEY = 'gs_preview_mode';
  var enabled = !!(document.body && document.body.getAttribute('data-preview-enabled') === 'true');
  var store = window.GulfPreviewStore;

  function sessionGet(key) {
    try {
      return window.sessionStorage.getItem(key);
    } catch (e) {
      return null;
    }
  }

  function sessionSet(key, value) {
    try {
      if (value == null) window.sessionStorage.removeItem(key);
      else window.sessionStorage.setItem(key, value);
    } catch (e) {
      /* A blocked sessionStorage means preview mode lasts this page only. */
    }
  }

  function isPreview() {
    if (!enabled) {
      sessionSet(MODE_KEY, null);
      return false;
    }
    return sessionGet(MODE_KEY) === 'preview';
  }

  function enterPreview() {
    if (!enabled) return false;
    sessionSet(MODE_KEY, 'preview');
    if (store) store.ensure();
    return true;
  }

  function exitPreview() {
    sessionSet(MODE_KEY, null);
  }

  function requestJson(url, options) {
    var opts = options || {};
    var headers = opts.headers || {};
    if (opts.body && !headers['Content-Type']) headers['Content-Type'] = 'application/json';
    return fetch(url, {
      method: opts.method || 'GET',
      headers: headers,
      credentials: 'same-origin',
      body: opts.body || undefined
    }).then(function (res) {
      var contentType = res.headers.get('content-type') || '';
      var parse = contentType.indexOf('application/json') !== -1
        ? res.json().catch(function () { return null; })
        : Promise.resolve(null);
      return parse.then(function (data) {
        return { ok: res.ok, status: res.status, data: data };
      });
    }).catch(function () {
      return { ok: false, status: 0, data: null };
    });
  }

  var live = {
    listBookings: function (filters) {
      var options = filters || {};
      var params = new URLSearchParams();
      if (options.status) params.set('status', options.status);
      if (options.q) params.set('q', options.q);
      if (options.date) params.set('date', options.date);
      if (options.page && Number(options.page) > 1) params.set('page', String(options.page));
      var query = params.toString();
      return requestJson('/api/admin/bookings' + (query ? '?' + query : ''), { method: 'GET' });
    },
    getBooking: function (id) {
      return requestJson('/api/admin/bookings/' + encodeURIComponent(String(id)), { method: 'GET' });
    },
    updateBooking: function (id, payload) {
      return requestJson('/api/admin/bookings/' + encodeURIComponent(String(id)), {
        method: 'PATCH',
        headers: { 'X-Admin-Action': '1' },
        body: JSON.stringify(payload || {})
      });
    },
    summary: function () {
      return requestJson('/api/admin/summary', { method: 'GET' });
    },
    analyticsSummary: function (filters) {
      var params = buildAnalyticsParams(filters);
      return requestJson('/api/admin/analytics/summary' + (params ? '?' + params : ''), { method: 'GET' });
    },
    analyticsTimeseries: function (filters) {
      var params = buildAnalyticsParams(filters);
      return requestJson('/api/admin/analytics/timeseries' + (params ? '?' + params : ''), { method: 'GET' });
    },
    analyticsGeo: function (filters) {
      var params = buildAnalyticsParams(filters);
      return requestJson('/api/admin/analytics/geo' + (params ? '?' + params : ''), { method: 'GET' });
    },
    analyticsSources: function (filters) {
      var params = buildAnalyticsParams(filters);
      return requestJson('/api/admin/analytics/sources' + (params ? '?' + params : ''), { method: 'GET' });
    },
    analyticsPages: function (filters) {
      var params = buildAnalyticsParams(filters);
      return requestJson('/api/admin/analytics/pages' + (params ? '?' + params : ''), { method: 'GET' });
    },
    analyticsDevices: function (filters) {
      var params = buildAnalyticsParams(filters);
      return requestJson('/api/admin/analytics/devices' + (params ? '?' + params : ''), { method: 'GET' });
    },
    analyticsFunnel: function (filters) {
      var params = buildAnalyticsParams(filters);
      return requestJson('/api/admin/analytics/funnel' + (params ? '?' + params : ''), { method: 'GET' });
    },
    analyticsHeatmap: function (filters) {
      var params = buildAnalyticsParams(filters);
      return requestJson('/api/admin/analytics/heatmap' + (params ? '?' + params : ''), { method: 'GET' });
    },
    analyticsVisitors: function (filters) {
      var params = buildAnalyticsParams(filters);
      return requestJson('/api/admin/analytics/visitors' + (params ? '?' + params : ''), { method: 'GET' });
    },
    analyticsVisitor: function (id, filters) {
      var params = buildAnalyticsParams(filters);
      var url = '/api/admin/analytics/visitors/' + encodeURIComponent(String(id));
      return requestJson(url + (params ? '?' + params : ''), { method: 'GET' });
    },
    fbOverview: function () {
      return requestJson('/api/admin/facebook/overview', { method: 'GET' });
    },
    fbCustomers: function (filters) {
      var options = filters || {};
      var params = new URLSearchParams();
      if (options.page && Number(options.page) > 1) params.set('page', String(options.page));
      if (options.perPage) params.set('perPage', String(options.perPage));
      var query = params.toString();
      return requestJson('/api/admin/facebook/customers' + (query ? '?' + query : ''), { method: 'GET' });
    },
    fbEvents: function (filters) {
      var options = filters || {};
      var params = new URLSearchParams();
      if (options.page && Number(options.page) > 1) params.set('page', String(options.page));
      if (options.perPage) params.set('perPage', String(options.perPage));
      var query = params.toString();
      return requestJson('/api/admin/facebook/events' + (query ? '?' + query : ''), { method: 'GET' });
    },
    fbSend: function (bookingIds, options) {
      var payload = { booking_ids: Array.isArray(bookingIds) ? bookingIds : [] };
      if (options && options.dryRun) payload.dry_run = true;
      return requestJson('/api/admin/facebook/send', {
        method: 'POST',
        headers: { 'X-Admin-Action': '1' },
        body: JSON.stringify(payload)
      });
    },
    fbTest: function () {
      return requestJson('/api/admin/facebook/test', {
        method: 'POST',
        headers: { 'X-Admin-Action': '1' },
        body: JSON.stringify({})
      });
    },
    fbSettings: function () {
      return requestJson('/api/admin/facebook/settings', { method: 'GET' });
    },
    fbSaveSettings: function (payload) {
      var body = payload || {};
      return requestJson('/api/admin/facebook/settings', {
        method: 'PUT',
        headers: { 'X-Admin-Action': '1' },
        body: JSON.stringify({
          pixel_id: body.pixel_id || '',
          mode: body.mode || 'manual',
          test_event_code: body.test_event_code || ''
        })
      });
    },
    fbChecklist: function () {
      return requestJson('/api/admin/facebook/checklist', { method: 'GET' });
    },
    fbDeleteMatchData: function (bookingId) {
      return requestJson('/api/admin/facebook/booking/' + encodeURIComponent(String(bookingId)) + '/match-data', {
        method: 'DELETE',
        headers: { 'X-Admin-Action': '1' }
      });
    },
    gtmSettings: function () {
      return requestJson('/api/admin/gtm/settings', { method: 'GET' });
    },
    gtmSaveSettings: function (payload) {
      var body = payload || {};
      return requestJson('/api/admin/gtm/settings', {
        method: 'PUT',
        headers: { 'X-Admin-Action': '1' },
        body: JSON.stringify({
          container_id: body.container_id || '',
          server_url: body.server_url || '',
          measurement_id: body.measurement_id || ''
        })
      });
    },
    gtmTest: function () {
      return requestJson('/api/admin/gtm/test', {
        method: 'POST',
        headers: { 'X-Admin-Action': '1' },
        body: JSON.stringify({})
      });
    },
    messagesList: function (filters) {
      var options = filters || {};
      var params = new URLSearchParams();
      if (options.status && options.status !== 'all') params.set('status', options.status);
      if (options.page) params.set('page', String(options.page));
      if (options.perPage) params.set('perPage', String(options.perPage));
      var query = params.toString();
      return requestJson('/api/admin/messages' + (query ? '?' + query : ''), { method: 'GET' });
    },
    messageDetail: function (id) {
      return requestJson('/api/admin/messages/' + encodeURIComponent(String(id)), { method: 'GET' });
    },
    messageUpdate: function (id, payload) {
      return requestJson('/api/admin/messages/' + encodeURIComponent(String(id)), {
        method: 'PATCH',
        headers: { 'X-Admin-Action': '1' },
        body: JSON.stringify(payload || {})
      });
    }
  };

  function buildAnalyticsParams(filters) {
    var options = filters || {};
    var params = new URLSearchParams();
    if (options.range) params.set('range', options.range);
    if (options.start) params.set('start', options.start);
    if (options.end) params.set('end', options.end);
    if (options.page && Number(options.page) > 1) params.set('page', String(options.page));
    if (options.perPage) params.set('perPage', String(options.perPage));
    return params.toString();
  }

  function previewResult(data) {
    var ok = !!(data && data.ok);
    return {
      ok: ok,
      status: ok ? 200 : Number((data && data.status) || 400),
      data: data
    };
  }

  /* ---------- Preview analytics aggregation ---------- */

  function resolveRange(filters) {
    var options = filters || {};
    var range = options.range || (options.start || options.end ? 'custom' : '30d');
    var now = new Date();
    var end = new Date(now);
    end.setUTCHours(23, 59, 59, 999);
    var start = new Date(end);

    if (range === '7d') {
      start.setUTCDate(start.getUTCDate() - 6);
    } else if (range === '30d') {
      start.setUTCDate(start.getUTCDate() - 29);
    } else if (range === '6m') {
      start.setUTCDate(start.getUTCDate() - 182);
    } else {
      range = 'custom';
      if (options.start) start = new Date(options.start + 'T00:00:00.000Z');
      if (options.end) end = new Date(options.end + 'T23:59:59.999Z');
    }

    if (range !== 'custom') {
      if (options.start) start = new Date(options.start + 'T00:00:00.000Z');
      if (options.end) end = new Date(options.end + 'T23:59:59.999Z');
      if (options.start || options.end) range = 'custom';
    }

    return { range: range, start: start, end: end };
  }

  function getPreviewEvents(filters) {
    var events = store.analyticsEvents();
    var bounds = resolveRange(filters);
    var startMs = bounds.start.getTime();
    var endMs = bounds.end.getTime();

    return events.filter(function (e) {
      var t = new Date(e.ts).getTime();
      return t >= startMs && t <= endMs;
    });
  }

  function getPreviousPeriodRange(filters) {
    var bounds = resolveRange(filters);
    var lengthMs = bounds.end.getTime() - bounds.start.getTime();
    var prevEnd = new Date(bounds.start.getTime() - 1);
    var prevStart = new Date(prevEnd.getTime() - lengthMs);
    return { start: prevStart, end: prevEnd, current: bounds };
  }

  function uniqueVisitors(events) {
    var set = {};
    events.forEach(function (e) { set[e.visitor_id] = true; });
    return Object.keys(set).length;
  }

  function uniqueSessions(events) {
    var set = {};
    events.forEach(function (e) { set[e.session_id] = true; });
    return Object.keys(set).length;
  }

  function bookingsCount(events) {
    var set = {};
    events.forEach(function (e) {
      if (e.event === 'booking_submit') set[e.visitor_id] = true;
    });
    return Object.keys(set).length;
  }

  function aggregateByDay(events) {
    var map = {};
    events.forEach(function (e) {
      var day = e.ts.slice(0, 10);
      if (!map[day]) map[day] = { visits: 0, uniques: {} };
      map[day].visits += 1;
      map[day].uniques[e.visitor_id] = true;
    });
    return Object.keys(map).sort().map(function (day) {
      return { day: day, visits: map[day].visits, uniques: Object.keys(map[day].uniques).length };
    });
  }

  function aggregateGeo(events) {
    var map = {};
    events.forEach(function (e) {
      var key = e.country + '|' + e.region + '|' + e.city;
      if (!map[key]) map[key] = { country: e.country, region: e.region, city: e.city, lat: e.lat, lng: e.lng, visits: 0, uniques: {} };
      map[key].visits += 1;
      map[key].uniques[e.visitor_id] = true;
    });
    return Object.keys(map).map(function (key) {
      var v = map[key];
      return { country: v.country, region: v.region, city: v.city, lat: v.lat, lng: v.lng, visits: v.visits, uniques: Object.keys(v.uniques).length };
    }).sort(function (a, b) { return b.visits - a.visits; });
  }

  function aggregateSources(events) {
    var map = {};
    events.forEach(function (e) {
      var key = (e.utm_source || 'direct') + '|' + (e.utm_medium || 'none') + '|' + (e.utm_campaign || '(not set)');
      if (!map[key]) map[key] = { source: e.utm_source || 'direct', medium: e.utm_medium || 'none', campaign: e.utm_campaign || '(not set)', visits: 0, uniques: {} };
      map[key].visits += 1;
      map[key].uniques[e.visitor_id] = true;
    });
    return Object.keys(map).map(function (key) {
      var v = map[key];
      return { source: v.source, medium: v.medium, campaign: v.campaign, visits: v.visits, uniques: Object.keys(v.uniques).length };
    }).sort(function (a, b) { return b.visits - a.visits; });
  }

  function aggregatePages(events) {
    var map = {};
    events.forEach(function (e) {
      if (!map[e.path]) map[e.path] = { visits: 0, uniques: {} };
      map[e.path].visits += 1;
      map[e.path].uniques[e.visitor_id] = true;
    });
    return Object.keys(map).map(function (path) {
      var v = map[path];
      return { path: path, visits: v.visits, uniques: Object.keys(v.uniques).length };
    }).sort(function (a, b) { return b.visits - a.visits; });
  }

  function aggregateDevices(events) {
    var map = {};
    events.forEach(function (e) {
      var key = e.browser + '|' + e.os + '|' + e.device;
      if (!map[key]) map[key] = { browser: e.browser, os: e.os, device: e.device, visits: 0, uniques: {} };
      map[key].visits += 1;
      map[key].uniques[e.visitor_id] = true;
    });
    return Object.keys(map).map(function (key) {
      var v = map[key];
      return { browser: v.browser, os: v.os, device: v.device, visits: v.visits, uniques: Object.keys(v.uniques).length };
    }).sort(function (a, b) { return b.visits - a.visits; });
  }

  function aggregateFunnel(events) {
    var steps = [
      { id: 'visit', event: 'pageview' },
      { id: 'quote_started', event: 'quote_start' },
      { id: 'quote_result', event: 'quote_result' },
      { id: 'booking_opened', event: 'booking_open' },
      { id: 'booking_submitted', event: 'booking_submit' },
      { id: 'confirmed', event: 'booking_submit' }, // confirmed = booking_submit for preview
      { id: 'completed', event: 'booking_submit' }  // completed = booking_submit for preview
    ];
    var visitorEvents = {};
    events.forEach(function (e) {
      if (!visitorEvents[e.visitor_id]) visitorEvents[e.visitor_id] = [];
      visitorEvents[e.visitor_id].push(e.event);
    });
    var counts = {};
    steps.forEach(function (s) { counts[s.id] = 0; });
    Object.keys(visitorEvents).forEach(function (vid) {
      var evs = visitorEvents[vid];
      var hasVisit = evs.indexOf('pageview') !== -1;
      var hasQuoteStart = evs.indexOf('quote_start') !== -1;
      var hasQuoteResult = evs.indexOf('quote_result') !== -1;
      var hasBookingOpen = evs.indexOf('booking_open') !== -1;
      var hasBookingSubmit = evs.indexOf('booking_submit') !== -1;
      if (hasVisit) counts.visit++;
      if (hasQuoteStart) counts.quote_started++;
      if (hasQuoteResult) counts.quote_result++;
      if (hasBookingOpen) counts.booking_opened++;
      if (hasBookingSubmit) counts.booking_submitted++;
      if (hasBookingSubmit) counts.confirmed++;
      if (hasBookingSubmit) counts.completed++;
    });
    var stepList = steps.map(function (s) { return { id: s.id, count: counts[s.id] || 0 }; });
    var dropoff = [];
    for (var i = 0; i < stepList.length - 1; i++) {
      var from = stepList[i];
      var to = stepList[i + 1];
      var rate = from.count > 0 ? 1 - to.count / from.count : 0;
      dropoff.push({ from: from.id, to: to.id, rate: Math.round(rate * 10000) / 10000 });
    }
    return { steps: stepList, dropoff: dropoff };
  }

  function aggregateHeatmap(events) {
    var map = {};
    for (var dow = 0; dow < 7; dow++) {
      for (var hour = 0; hour < 24; hour++) {
        map[dow + ',' + hour] = 0;
      }
    }
    events.forEach(function (e) {
      var d = new Date(e.ts);
      var dow = d.getUTCDay();
      var hour = d.getUTCHours();
      map[dow + ',' + hour] += 1;
    });
    var items = [];
    for (var dow = 0; dow < 7; dow++) {
      for (var hour = 0; hour < 24; hour++) {
        items.push({ dow: dow, hour: hour, visits: map[dow + ',' + hour] });
      }
    }
    return items;
  }

  function aggregateVisitors(events, page, perPage) {
    var visitorMap = {};
    events.forEach(function (e) {
      if (!visitorMap[e.visitor_id]) {
        visitorMap[e.visitor_id] = {
          visitor_id: e.visitor_id,
          ip_masked: e.ip_masked,
          country: e.country,
          region: e.region,
          city: e.city,
          first_seen: e.ts,
          last_seen: e.ts,
          pages_viewed: 0,
          source: e.utm_source || 'direct',
          device: e.device,
          events: [],
          hasBookingSubmit: false
        };
      }
      var v = visitorMap[e.visitor_id];
      if (new Date(e.ts) < new Date(v.first_seen)) v.first_seen = e.ts;
      if (new Date(e.ts) > new Date(v.last_seen)) v.last_seen = e.ts;
      if (e.event === 'pageview') v.pages_viewed += 1;
      if (e.event === 'booking_submit') v.hasBookingSubmit = true;
      v.events.push(e);
    });
    var bookedVisitorIds = new Set();
    var orders = store.listOrders({}).items || [];
    orders.forEach(function (o) {
      if (o.visitor_id) bookedVisitorIds.add(o.visitor_id);
    });
    var list = Object.keys(visitorMap).map(function (vid) {
      var v = visitorMap[vid];
      return {
        visitor_id: v.visitor_id,
        ip_masked: v.ip_masked,
        country: v.country,
        region: v.region,
        city: v.city,
        first_seen: v.first_seen,
        last_seen: v.last_seen,
        pages_viewed: v.pages_viewed,
        source: v.source,
        device: v.device,
        booked: v.hasBookingSubmit || bookedVisitorIds.has(v.visitor_id)
      };
    }).sort(function (a, b) {
      return new Date(b.last_seen).getTime() - new Date(a.last_seen).getTime();
    });
    var offset = (page - 1) * perPage;
    var paged = list.slice(offset, offset + perPage);
    return {
      items: paged,
      page: page,
      perPage: perPage,
      hasMore: list.length > offset + perPage
    };
  }

  function visitorDetail(events, id) {
    var visitorEvents = events.filter(function (e) { return e.visitor_id === id; });
    if (!visitorEvents.length) return null;
    visitorEvents.sort(function (a, b) { return new Date(a.ts).getTime() - new Date(b.ts).getTime(); });
    var first = visitorEvents[0];
    var last = visitorEvents[visitorEvents.length - 1];
    var pages = 0;
    var hasBookingSubmit = false;
    visitorEvents.forEach(function (e) {
      if (e.event === 'pageview') pages++;
      if (e.event === 'booking_submit') hasBookingSubmit = true;
    });
    var bookedVisitorIds = new Set();
    var orders = store.listOrders({}).items || [];
    orders.forEach(function (o) { if (o.visitor_id) bookedVisitorIds.add(o.visitor_id); });
    var visitor = {
      visitor_id: id,
      ip_masked: first.ip_masked,
      country: first.country,
      region: first.region,
      city: first.city,
      first_seen: first.ts,
      last_seen: last.ts,
      pages_viewed: pages,
      source: first.utm_source || 'direct',
      device: first.device,
      booked: hasBookingSubmit || bookedVisitorIds.has(id)
    };
    var timeline = visitorEvents.slice(0, 500).map(function (e) {
      return {
        ts: e.ts,
        event: e.event,
        path: e.path,
        browser: e.browser,
        os: e.os,
        device: e.device,
        country: e.country,
        region: e.region,
        city: e.city,
        ip_masked: e.ip_masked,
        extra: e.extra || {}
      };
    });
    return { visitor: visitor, events: timeline };
  }

  function computeSummary(currentEvents, previousEvents, bounds) {
    var currVisits = currentEvents.length;
    var currVisitors = uniqueVisitors(currentEvents);
    var currSessions = uniqueSessions(currentEvents);
    var currBookings = bookingsCount(currentEvents);
    var currConversion = currVisitors > 0 ? currBookings / currVisitors : 0;

    var prevVisits = previousEvents.length;
    var prevVisitors = uniqueVisitors(previousEvents);
    var prevSessions = uniqueSessions(previousEvents);
    var prevBookings = bookingsCount(previousEvents);
    var prevConversion = prevVisitors > 0 ? prevBookings / prevVisitors : 0;

    function change(curr, prev) {
      return prev > 0 ? (curr - prev) / prev : 0;
    }

    return {
      ok: true,
      range: bounds ? bounds.range : 'custom',
      start: bounds ? bounds.start.toISOString().slice(0, 10) : null,
      end: bounds ? bounds.end.toISOString().slice(0, 10) : null,
      totals: {
        visits: currVisits,
        visitors: currVisitors,
        sessions: currSessions,
        bookings: currBookings,
        conversion: Math.round(currConversion * 10000) / 10000
      },
      previous: {
        visits: prevVisits,
        visitors: prevVisitors,
        sessions: prevSessions,
        bookings: prevBookings,
        conversion: Math.round(prevConversion * 10000) / 10000
      },
      change: {
        visits: Math.round(change(currVisits, prevVisits) * 10000) / 10000,
        visitors: Math.round(change(currVisitors, prevVisitors) * 10000) / 10000,
        sessions: Math.round(change(currSessions, prevSessions) * 10000) / 10000,
        bookings: Math.round(change(currBookings, prevBookings) * 10000) / 10000,
        conversion: Math.round(change(currConversion, prevConversion) * 10000) / 10000
      }
    };
  }

  function fbIsTooOld(createdAt, now) {
    var t = new Date(createdAt).getTime();
    if (!t) return false;
    return ((now || new Date()).getTime() - t) > 7 * 24 * 60 * 60 * 1000;
  }

  function paginateItems(items, filters, defaultPerPage) {
    var options = filters || {};
    var page = Math.max(1, parseInt(options.page, 10) || 1);
    var perPage = Math.min(100, Math.max(1, parseInt(options.perPage, 10) || defaultPerPage || 20));
    var offset = (page - 1) * perPage;
    return {
      items: items.slice(offset, offset + perPage),
      page: page,
      perPage: perPage,
      hasMore: items.length > offset + perPage
    };
  }

  function fbPreviewCustomers() {
    var now = new Date();
    var customers = (store && typeof store.facebookCustomers === 'function') ? store.facebookCustomers() : [];
    return customers.map(function (c) {
      var copy = JSON.parse(JSON.stringify(c));
      copy.too_old = fbIsTooOld(copy.created_at, now);
      return copy;
    });
  }

  function fbPreviewEvents() {
    var events = (store && typeof store.facebookEvents === 'function') ? store.facebookEvents() : [];
    return events.slice().sort(function (a, b) {
      return String(b.ts).localeCompare(String(a.ts));
    });
  }

  function fbPreviewSettings() {
    if (store && typeof store.facebookSettings === 'function') return store.facebookSettings();
    return { pixel_id: '123456789012345', mode: 'manual', test_event_code: '' };
  }

  function gtmPreviewSettings() {
    if (store && typeof store.gtmSettings === 'function') return store.gtmSettings();
    return {
      container_id: 'GTM-XXXXXXX',
      server_url: '',
      measurement_id: 'G-XXXXXXX',
      api_secret_set: true
    };
  }

  function fbHashSample(value) {
    /* Preview-only sample hash placeholder (not a real SHA-256). */
    var raw = String(value || '');
    var out = '';
    for (var i = 0; i < raw.length && out.length < 16; i++) {
      out += raw.charCodeAt(i).toString(16);
    }
    return (out + '0000000000000000').slice(0, 16) + '...';
  }

  function fbDryRunPayload(customer) {
    return {
      event_name: 'Lead',
      action_source: 'website',
      user_data: {
        em: fbHashSample(customer && (customer.email || 'sample@example.com')),
        ph: fbHashSample(customer && (customer.phone || '+18135550100'))
      },
      note: 'simulated'
    };
  }

  var preview = {
    listBookings: function (filters) {
      return Promise.resolve(previewResult(store.listOrders(filters)));
    },
    getBooking: function (id) {
      return Promise.resolve(previewResult(store.getOrder(id)));
    },
    updateBooking: function (id, payload) {
      return Promise.resolve(previewResult(store.updateOrder(id, payload)));
    },
    summary: function () {
      return Promise.resolve(previewResult(store.summary()));
    },
    analyticsSummary: function (filters) {
      var bounds = resolveRange(filters);
      var currentEvents = getPreviewEvents(filters);
      var prevRange = getPreviousPeriodRange(filters);
      var prevFilters = { start: prevRange.start.toISOString().slice(0, 10), end: prevRange.end.toISOString().slice(0, 10), range: 'custom' };
      var previousEvents = getPreviewEvents(prevFilters);
      return Promise.resolve(previewResult(computeSummary(currentEvents, previousEvents, bounds)));
    },
    analyticsTimeseries: function (filters) {
      var events = getPreviewEvents(filters);
      var items = aggregateByDay(events);
      return Promise.resolve(previewResult({ ok: true, items: items }));
    },
    analyticsGeo: function (filters) {
      var events = getPreviewEvents(filters);
      var items = aggregateGeo(events);
      return Promise.resolve(previewResult({ ok: true, items: items }));
    },
    analyticsSources: function (filters) {
      var events = getPreviewEvents(filters);
      var items = aggregateSources(events);
      return Promise.resolve(previewResult({ ok: true, items: items }));
    },
    analyticsPages: function (filters) {
      var events = getPreviewEvents(filters);
      var items = aggregatePages(events);
      return Promise.resolve(previewResult({ ok: true, items: items }));
    },
    analyticsDevices: function (filters) {
      var events = getPreviewEvents(filters);
      var items = aggregateDevices(events);
      return Promise.resolve(previewResult({ ok: true, items: items }));
    },
    analyticsFunnel: function (filters) {
      var events = getPreviewEvents(filters);
      var funnel = aggregateFunnel(events);
      return Promise.resolve(previewResult({ ok: true, steps: funnel.steps, dropoff: funnel.dropoff }));
    },
    analyticsHeatmap: function (filters) {
      var events = getPreviewEvents(filters);
      var items = aggregateHeatmap(events);
      return Promise.resolve(previewResult({ ok: true, items: items }));
    },
    analyticsVisitors: function (filters) {
      var options = filters || {};
      var page = Math.max(1, parseInt(options.page, 10) || 1);
      var perPage = Math.min(100, Math.max(1, parseInt(options.perPage, 10) || 20));
      var events = getPreviewEvents(filters);
      var result = aggregateVisitors(events, page, perPage);
      return Promise.resolve(previewResult({ ok: true, items: result.items, page: result.page, perPage: result.perPage, hasMore: result.hasMore }));
    },
    analyticsVisitor: function (id, filters) {
      var events = getPreviewEvents(filters);
      var detail = visitorDetail(events, id);
      if (!detail) return Promise.resolve(previewResult({ ok: false, error: 'not_found', status: 404 }));
      return Promise.resolve(previewResult({ ok: true, visitor: detail.visitor, events: detail.events }));
    },
    fbOverview: function () {
      var settings = fbPreviewSettings();
      var customers = fbPreviewCustomers();
      var events = fbPreviewEvents();
      var counts = { sent: 0, failed: 0, skipped: 0, not_sent: 0 };
      customers.forEach(function (c) {
        if (counts[c.fb_status] != null) counts[c.fb_status] += 1;
      });
      var last = events.length ? events[0] : null;
      return Promise.resolve(previewResult({
        ok: true,
        pixel_id: settings.pixel_id || '',
        token_set: true, /* preview: fixed sample boolean (no real token stored) */
        mode: settings.mode || 'manual',
        counts: counts,
        last_event: last ? {
          ts: last.ts,
          event_name: last.event_name,
          status: last.status,
          event_id: last.event_id
        } : null
      }));
    },
    fbCustomers: function (filters) {
      var customers = fbPreviewCustomers();
      var paged = paginateItems(customers, filters, 20);
      return Promise.resolve(previewResult({
        ok: true,
        items: paged.items,
        page: paged.page,
        perPage: paged.perPage,
        hasMore: paged.hasMore
      }));
    },
    fbEvents: function (filters) {
      var events = fbPreviewEvents();
      var paged = paginateItems(events, filters, 20);
      return Promise.resolve(previewResult({
        ok: true,
        items: paged.items,
        page: paged.page,
        perPage: paged.perPage,
        hasMore: paged.hasMore
      }));
    },
    fbSend: function (bookingIds, options) {
      var ids = Array.isArray(bookingIds) ? bookingIds.slice() : [];
      var customers = fbPreviewCustomers();
      var byId = {};
      customers.forEach(function (c) { byId[String(c.booking_id)] = c; });

      if (options && options.dryRun) {
        return Promise.resolve(previewResult({
          ok: true,
          results: ids.map(function (id) {
            return {
              booking_id: id,
              status: 'preview',
              payload: fbDryRunPayload(byId[String(id)])
            };
          })
        }));
      }

      var results = [];
      var nowIso = new Date().toISOString();
      ids.forEach(function (id, index) {
        var customer = byId[String(id)];
        var eventId = 'preview-' + Date.now().toString(36) + '-' + index + '-' + Math.random().toString(36).slice(2, 8);
        var row = {
          id: 'fb-ev-sim-' + Date.now().toString(36) + '-' + index,
          ts: nowIso,
          booking_id: id,
          event_name: 'Lead',
          event_id: eventId,
          source: 'simulated',
          status: 'simulated',
          response: { events_received: 1, fbtrace_id: 'preview' },
          error: null
        };
        if (store && typeof store.facebookAppendEvent === 'function') {
          store.facebookAppendEvent(row);
        }
        results.push({ booking_id: id, status: 'sent' });
      });
      if (store && typeof store.facebookMarkSent === 'function') {
        store.facebookMarkSent(ids);
      }
      return Promise.resolve(previewResult({ ok: true, results: results }));
    },
    fbTest: function () {
      var nowIso = new Date().toISOString();
      var eventId = 'preview-test-' + Date.now().toString(36);
      var row = {
        id: 'fb-ev-test-' + Date.now().toString(36),
        ts: nowIso,
        booking_id: null,
        event_name: 'TestEvent',
        event_id: eventId,
        source: 'simulated',
        status: 'simulated',
        response: { events_received: 1, fbtrace_id: 'preview' },
        error: null
      };
      if (store && typeof store.facebookAppendEvent === 'function') {
        store.facebookAppendEvent(row);
      }
      return Promise.resolve(previewResult({ ok: true, events_received: 1, fbtrace_id: 'preview' }));
    },
    fbSettings: function () {
      var settings = fbPreviewSettings();
      return Promise.resolve(previewResult({
        ok: true,
        pixel_id: settings.pixel_id || '',
        mode: settings.mode || 'manual',
        test_event_code: settings.test_event_code || '',
        token_set: true /* preview: fixed sample boolean (no real token stored) */
      }));
    },
    fbSaveSettings: function (payload) {
      var body = payload || {};
      var saved = (store && typeof store.facebookSaveSettings === 'function')
        ? store.facebookSaveSettings({
            pixel_id: body.pixel_id || '',
            mode: body.mode || 'manual',
            test_event_code: body.test_event_code || ''
          })
        : { pixel_id: body.pixel_id || '', mode: body.mode || 'manual', test_event_code: body.test_event_code || '' };
      return Promise.resolve(previewResult({
        ok: true,
        pixel_id: saved.pixel_id || '',
        mode: saved.mode || 'manual',
        test_event_code: saved.test_event_code || '',
        token_set: true /* preview: fixed sample boolean (no real token stored) */
      }));
    },
    fbChecklist: function () {
      return Promise.resolve(previewResult({
        ok: true,
        steps: [
          { id: 'pixel_created', done: true, note: 'Sample pixel created in preview.' },
          { id: 'pixel_id_copied', done: true, note: 'Using sample pixel ID 123456789012345.' },
          { id: 'token_added', done: true, note: 'Preview uses a fixed sample token_set flag.' },
          { id: 'test_code', done: false, note: 'Add a test event code to verify live delivery.' },
          { id: 'test_event_sent', done: true, note: 'Simulated test event available in preview.' },
          { id: 'domain_verified', done: false, note: 'Verify your domain in Meta Business settings.' },
          { id: 'consent_banner_live', done: true, note: 'Consent banner is shown on the public site.' }
        ]
      }));
    },
    fbDeleteMatchData: function (bookingId) {
      var result = (store && typeof store.facebookClearMatchData === 'function')
        ? store.facebookClearMatchData(bookingId)
        : { ok: false, error: 'not_found', status: 404 };
      return Promise.resolve(previewResult(result));
    },
    gtmSettings: function () {
      var settings = gtmPreviewSettings();
      return Promise.resolve(previewResult({
        ok: true,
        container_id: settings.container_id || '',
        server_url: settings.server_url || '',
        measurement_id: settings.measurement_id || '',
        api_secret_set: settings.api_secret_set !== false
      }));
    },
    gtmSaveSettings: function (payload) {
      var body = payload || {};
      var saved = (store && typeof store.gtmSaveSettings === 'function')
        ? store.gtmSaveSettings({
            container_id: body.container_id || '',
            server_url: body.server_url || '',
            measurement_id: body.measurement_id || ''
          })
        : {
            container_id: body.container_id || '',
            server_url: body.server_url || '',
            measurement_id: body.measurement_id || '',
            api_secret_set: true
          };
      return Promise.resolve(previewResult({
        ok: true,
        container_id: saved.container_id || '',
        server_url: saved.server_url || '',
        measurement_id: saved.measurement_id || '',
        api_secret_set: saved.api_secret_set !== false
      }));
    },
    gtmTest: function () {
      var result = { ok: true, transport: 'server', status: 204 };
      if (store && typeof store.gtmRecordTest === 'function') {
        store.gtmRecordTest({ transport: 'server', status: 204, ts: new Date().toISOString() });
      }
      return Promise.resolve(previewResult(result));
    },
    messagesList: function (filters) {
      if (!store || typeof store.messagesList !== 'function') {
        return Promise.resolve(previewResult({ ok: false, error: 'unavailable', status: 503 }));
      }
      return Promise.resolve(previewResult(store.messagesList(filters || {})));
    },
    messageDetail: function (id) {
      if (!store || typeof store.messagesDetail !== 'function') {
        return Promise.resolve(previewResult({ ok: false, error: 'unavailable', status: 503 }));
      }
      return Promise.resolve(previewResult(store.messagesDetail(id)));
    },
    messageUpdate: function (id, payload) {
      if (!store || typeof store.messagesUpdate !== 'function') {
        return Promise.resolve(previewResult({ ok: false, error: 'unavailable', status: 503 }));
      }
      return Promise.resolve(previewResult(store.messagesUpdate(id, payload || {})));
    }
  };

  function call(name, args) {
    var source = isPreview() ? preview : live;
    return source[name].apply(source, args || []);
  }

  window.AdminData = {
    previewEnabled: enabled,
    isPreview: isPreview,
    enterPreview: enterPreview,
    exitPreview: exitPreview,
    resetPreview: function () {
      if (!enabled || !store) return null;
      return store.reset();
    },
    listBookings: function (filters) { return call('listBookings', [filters]); },
    getBooking: function (id) { return call('getBooking', [id]); },
    updateBooking: function (id, payload) { return call('updateBooking', [id, payload]); },
    summary: function () { return call('summary'); },
    analyticsSummary: function (filters) { return call('analyticsSummary', [filters]); },
    analyticsTimeseries: function (filters) { return call('analyticsTimeseries', [filters]); },
    analyticsGeo: function (filters) { return call('analyticsGeo', [filters]); },
    analyticsSources: function (filters) { return call('analyticsSources', [filters]); },
    analyticsPages: function (filters) { return call('analyticsPages', [filters]); },
    analyticsDevices: function (filters) { return call('analyticsDevices', [filters]); },
    analyticsFunnel: function (filters) { return call('analyticsFunnel', [filters]); },
    analyticsHeatmap: function (filters) { return call('analyticsHeatmap', [filters]); },
    analyticsVisitors: function (filters) { return call('analyticsVisitors', [filters]); },
    analyticsVisitor: function (id, filters) { return call('analyticsVisitor', [id, filters]); },
    fbOverview: function () { return call('fbOverview'); },
    fbCustomers: function (filters) { return call('fbCustomers', [filters]); },
    fbEvents: function (filters) { return call('fbEvents', [filters]); },
    fbSend: function (bookingIds, options) { return call('fbSend', [bookingIds, options]); },
    fbTest: function () { return call('fbTest'); },
    fbSettings: function () { return call('fbSettings'); },
    fbSaveSettings: function (payload) { return call('fbSaveSettings', [payload]); },
    fbChecklist: function () { return call('fbChecklist'); },
    fbDeleteMatchData: function (bookingId) { return call('fbDeleteMatchData', [bookingId]); },
    gtmSettings: function () { return call('gtmSettings'); },
    gtmSaveSettings: function (payload) { return call('gtmSaveSettings', [payload]); },
    gtmTest: function () { return call('gtmTest'); },
    messagesList: function (filters) { return call('messagesList', [filters]); },
    messageDetail: function (id) { return call('messageDetail', [id]); },
    messageUpdate: function (id, payload) { return call('messageUpdate', [id, payload]); }
  };
})();