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
    }
  };

  function previewResult(data) {
    var ok = !!(data && data.ok);
    return {
      ok: ok,
      status: ok ? 200 : Number((data && data.status) || 400),
      data: data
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
    summary: function () { return call('summary'); }
  };
})();
