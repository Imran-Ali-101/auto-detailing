(function () {
  'use strict';

  var CONSENT_KEY = 'gs_consent';
  var FBCLID_KEY = 'gs_fbclid';
  var FBCLID_TS_KEY = 'gs_fbclid_ts';
  var CONFIG_ENDPOINT = '/api/facebook/config';
  var PIXEL_SRC = 'https://connect.facebook.net/en_US/fbevents.js';

  var state = {
    consent: false,
    pixelId: '',
    ready: false,
    initializing: false,
    pageViewSent: false,
    lastBookingEventId: ''
  };

  function isAdminPath() {
    var path = (window.location.pathname || '').toLowerCase();
    return path === '/admin' || path.indexOf('/admin/') === 0;
  }

  function hasPrivacySignal() {
    var gpc = navigator.globalPrivacyControl === true;
    var dnt = navigator.doNotTrack === '1' || navigator.doNotTrack === 'yes' ||
      window.doNotTrack === '1';
    return gpc || dnt;
  }

  function readStorage(key) {
    try {
      return window.localStorage.getItem(key);
    } catch (e) {
      return null;
    }
  }

  function writeStorage(key, value) {
    try {
      window.localStorage.setItem(key, value);
    } catch (e) {}
  }

  function readConsentGranted() {
    return readStorage(CONSENT_KEY) === 'granted' && !hasPrivacySignal();
  }

  function makeId() {
    if (window.crypto && typeof window.crypto.randomUUID === 'function') {
      return window.crypto.randomUUID();
    }
    return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function (c) {
      var r = Math.random() * 16 | 0;
      var v = c === 'x' ? r : (r & 0x3 | 0x8);
      return v.toString(16);
    });
  }

  function readCookie(name) {
    try {
      var parts = String(document.cookie || '').split(';');
      for (var i = 0; i < parts.length; i += 1) {
        var part = parts[i].trim();
        if (part.indexOf(name + '=') === 0) {
          return decodeURIComponent(part.slice(name.length + 1));
        }
      }
    } catch (e) {}
    return '';
  }

  function captureFbclid() {
    try {
      var params = new URLSearchParams(window.location.search);
      var fbclid = params.get('fbclid');
      if (fbclid) {
        fbclid = String(fbclid).slice(0, 500);
        if (!readStorage(FBCLID_KEY)) {
          writeStorage(FBCLID_KEY, fbclid);
          writeStorage(FBCLID_TS_KEY, String(Date.now()));
        } else {
          // Keep the stored click id; refresh only if missing timestamp.
          if (!readStorage(FBCLID_TS_KEY)) {
            writeStorage(FBCLID_TS_KEY, String(Date.now()));
          }
        }
      }
    } catch (e) {}
  }

  function getFbp() {
    if (!state.consent) return '';
    return readCookie('_fbp') || '';
  }

  function getFbc() {
    if (!state.consent) return '';
    var fbclid = readStorage(FBCLID_KEY);
    if (!fbclid) return '';
    var ts = readStorage(FBCLID_TS_KEY);
    if (!ts) {
      ts = String(Date.now());
      writeStorage(FBCLID_TS_KEY, ts);
    }
    return 'fb.1.' + ts + '.' + fbclid;
  }

  function h1Text() {
    var h1 = document.querySelector('h1');
    if (!h1) return '';
    var text = (h1.textContent || '').replace(/\s+/g, ' ').trim();
    return text.slice(0, 100);
  }

  function hasPackageCards() {
    return !!(
      document.querySelector('[data-package]') ||
      document.querySelector('.package-card') ||
      document.querySelector('.packages-grid') ||
      document.querySelector('[data-service-card]') ||
      document.querySelector('.service-card')
    );
  }

  function isServicesPage() {
    var path = (window.location.pathname || '').toLowerCase();
    return path.indexOf('service') !== -1 || path.indexOf('package') !== -1;
  }

  function contentNameFromPage() {
    var text = h1Text();
    if (text) return text;
    if (isServicesPage()) return 'services';
    if (hasPackageCards()) return 'packages';
    return '';
  }

  function ensurePixelStub() {
    if (window.fbq) return;
    /* Standard Meta Pixel stub (queue) before the library loads. */
    var n;
    n = function () {
      if (n.callMethod) {
        n.callMethod.apply(n, arguments);
      } else {
        n.queue.push(arguments);
      }
    };
    if (!window._fbq) window._fbq = n;
    n.push = n;
    n.loaded = true;
    n.version = '2.0';
    n.queue = [];
    window.fbq = n;
    var t = document.createElement('script');
    t.async = true;
    t.src = PIXEL_SRC;
    t.id = 'gs-fb-pixel';
    t.setAttribute('data-gs-fb-pixel', 'true');
    var s = document.getElementsByTagName('script')[0];
    if (s && s.parentNode) {
      s.parentNode.insertBefore(t, s);
    } else {
      (document.head || document.body || document.documentElement).appendChild(t);
    }
  }

  function trackPixel(name, data, eventId) {
    if (!state.ready || !window.fbq) return;
    var opts = {};
    if (eventId) opts.eventID = eventId;
    try {
      if (data && typeof data === 'object') {
        window.fbq('track', name, data, opts);
      } else {
        window.fbq('track', name, {}, opts);
      }
    } catch (e) {}
  }

  function sendPageView() {
    if (!state.ready || state.pageViewSent) return;
    state.pageViewSent = true;
    trackPixel('PageView', {}, makeId());
  }

  function maybeTrackViewContent() {
    if (!state.ready) return;
    if (!isServicesPage() && !hasPackageCards()) return;
    var name = contentNameFromPage();
    if (!name) return;
    trackPixel('ViewContent', { content_name: name }, makeId());
  }

  function bindClickTracking() {
    document.addEventListener('click', function (e) {
      if (!state.ready) return;
      var anchor = e.target && e.target.closest ? e.target.closest('a[href]') : null;
      if (!anchor) return;
      var href = (anchor.getAttribute('href') || '').trim().toLowerCase();
      if (!href) return;
      if (href.indexOf('tel:') === 0) {
        trackPixel('Contact', { content_name: 'phone' }, makeId());
        return;
      }
      if (href.indexOf('https://wa.me/') === 0 || href.indexOf('http://wa.me/') === 0 ||
          href.indexOf('https://api.whatsapp.com/') === 0) {
        trackPixel('Contact', { content_name: 'whatsapp' }, makeId());
      }
    }, true);
  }

  function bindCustomEvents() {
    document.addEventListener('site:quote-result', function (e) {
      if (!state.ready) return;
      var detail = e && e.detail ? e.detail : {};
      var vehicle = String(detail.vehicle || '').trim();
      var service = String(detail.service || '').trim();
      var name = (vehicle + ' ' + service).replace(/\s+/g, ' ').trim().slice(0, 100);
      if (!name) name = 'quote';
      trackPixel('ViewContent', { content_name: name }, makeId());
    });

    document.addEventListener('site:booking-submit', function (e) {
      if (!state.ready) return;
      var detail = e && e.detail ? e.detail : {};
      var eventId = String(detail.eventId || state.lastBookingEventId || '').trim();
      if (!eventId) eventId = makeId();
      trackPixel('Lead', { content_name: 'booking' }, eventId);
    });
  }

  function fetchConfigAndInit() {
    if (state.initializing || state.ready) return;
    state.initializing = true;
    fetch(CONFIG_ENDPOINT, { credentials: 'same-origin', cache: 'no-store' })
      .then(function (response) {
        if (!response || !response.ok) return null;
        return response.json();
      })
      .then(function (data) {
        state.initializing = false;
        if (!state.consent || state.ready) return;
        if (!data || data.ok !== true) return;
        var pixelId = String(data.pixel_id || '').trim();
        if (!pixelId) return;
        // Basic safety: pixel IDs are numeric strings.
        if (!/^\d{1,32}$/.test(pixelId)) return;
        state.pixelId = pixelId;
        ensurePixelStub();
        try {
          window.fbq('init', pixelId);
        } catch (e) {
          return;
        }
        state.ready = true;
        sendPageView();
        maybeTrackViewContent();
      })
      .catch(function () {
        state.initializing = false;
      });
  }

  function initIfConsented() {
    if (!readConsentGranted()) return;
    if (isAdminPath()) return;
    state.consent = true;
    captureFbclid();
    fetchConfigAndInit();
  }

  function onConsentGranted() {
    if (hasPrivacySignal()) return;
    if (isAdminPath()) return;
    state.consent = true;
    captureFbclid();
    if (state.ready) {
      // Already initialized (should not normally happen), just ensure pageview once.
      sendPageView();
      return;
    }
    fetchConfigAndInit();
  }

  function deleteCookie(name) {
    try {
      document.cookie = name + '=; Max-Age=0; path=/; SameSite=Lax';
    } catch (e) {}
  }

  function onConsentDenied() {
    // Revoke explicitly: stop tracking, revoke pixel consent, remove injected
    // script/cookies/globals so a later grant can re-initialize cleanly.
    state.consent = false;
    state.ready = false;
    state.initializing = false;
    state.pageViewSent = false;
    state.pixelId = '';
    state.lastBookingEventId = '';
    try {
      if (window.fbq) window.fbq('consent', 'revoke');
    } catch (e) {}
    try {
      var script = document.getElementById('gs-fb-pixel');
      if (script && script.parentNode) script.parentNode.removeChild(script);
    } catch (e) {}
    deleteCookie('_fbp');
    deleteCookie('_fbc');
    try {
      delete window.fbq;
      delete window._fbq;
    } catch (e) {
      window.fbq = undefined;
      window._fbq = undefined;
    }
  }

  window.GSPixel = {
    eventId: function () {
      if (!state.consent || !state.pixelId) return '';
      state.lastBookingEventId = makeId();
      return state.lastBookingEventId;
    },
    fbp: function () {
      if (!state.consent || !state.pixelId) return '';
      return getFbp();
    },
    fbc: function () {
      if (!state.consent || !state.pixelId) return '';
      return getFbc();
    },
    track: function (name, data, eventId) {
      if (!state.consent || !state.pixelId || !state.ready) return undefined;
      trackPixel(String(name || ''), data && typeof data === 'object' ? data : {}, eventId || makeId());
      return undefined;
    }
  };

  document.addEventListener('gs:consent', function (e) {
    var detail = e && e.detail ? e.detail : {};
    if (detail.choice === 'granted') {
      onConsentGranted();
    } else if (detail.choice === 'denied') {
      onConsentDenied();
    }
  });

  // Bind listeners early (they no-op until ready). This keeps ordering simple.
  bindClickTracking();
  bindCustomEvents();

  if (readConsentGranted()) {
    initIfConsented();
  }
})();
