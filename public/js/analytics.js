(function () {
  'use strict';

  var CONSENT_KEY = 'gs_consent';
  var VID_KEY = 'gs_analytics_vid';
  var SESSION_KEY = 'gs_analytics_session';
  var SESSION_IDLE_MS = 30 * 60 * 1000;
  var ENDPOINT = '/api/t';

  var state = {
    consent: '',
    gpc: false,
    banner: null,
    acceptBtn: null,
    declineBtn: null,
    gpcNote: null,
    vid: '',
    session: null
  };

  function isAdminPath() {
    var path = (window.location.pathname || '').toLowerCase();
    return path === '/admin' || path.indexOf('/admin/') === 0;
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
    } catch (e) {
      /* Storage may be blocked; consent is kept in memory for this page. */
    }
  }

  function removeStorage(key) {
    try {
      window.localStorage.removeItem(key);
    } catch (e) {}
  }

  function hasPrivacySignal() {
    // GPC is an explicit browser-level opt-out signal. DNT is honored too.
    // If either is present we treat it as an effective Decline and never track.
    var gpc = navigator.globalPrivacyControl === true;
    var dnt = navigator.doNotTrack === '1' || navigator.doNotTrack === 'yes' ||
      window.doNotTrack === '1';
    return gpc || dnt;
  }

  function readConsent() {
    var value = readStorage(CONSENT_KEY);
    return value === 'granted' || value === 'denied' ? value : '';
  }

  function makeId() {
    if (window.crypto && typeof window.crypto.randomUUID === 'function') {
      return window.crypto.randomUUID();
    }
    return 'gs-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10) +
      '-' + Math.random().toString(36).slice(2, 10);
  }

  function getVisitorId() {
    if (state.consent !== 'granted' || state.gpc) return '';
    if (state.vid) return state.vid;
    var id = readStorage(VID_KEY);
    if (!id) {
      id = makeId();
      writeStorage(VID_KEY, id);
    }
    state.vid = id;
    return id;
  }

  function getSession() {
    if (state.consent !== 'granted' || state.gpc) return '';
    var now = Date.now();
    var session = state.session;
    if (!session) {
      var raw = readStorage(SESSION_KEY);
      if (raw) {
        try {
          session = JSON.parse(raw);
        } catch (e) {
          session = null;
        }
      }
    }
    if (!session || !session.id || !session.last || (now - Number(session.last)) > SESSION_IDLE_MS) {
      session = { id: makeId(), last: now };
    } else {
      session.last = now;
    }
    state.session = session;
    writeStorage(SESSION_KEY, JSON.stringify(session));
    return session.id;
  }

  function clearAnalyticsIds() {
    state.vid = '';
    state.session = null;
    removeStorage(VID_KEY);
    removeStorage(SESSION_KEY);
  }

  function parseUtm() {
    var utm = {};
    try {
      var params = new URLSearchParams(window.location.search);
      ['utm_source', 'utm_medium', 'utm_campaign', 'utm_term', 'utm_content'].forEach(function (key) {
        var value = params.get(key);
        if (value) utm[key] = value.slice(0, 120);
      });
    } catch (e) {}
    return utm;
  }

  var utmCache = parseUtm();

  function canTrack() {
    return state.consent === 'granted' && !state.gpc && !isAdminPath();
  }

  function sendEvent(eventName, extra) {
    if (!canTrack()) return false;
    var visitorId = getVisitorId();
    var sessionId = getSession();
    if (!visitorId || !sessionId) return false;

    var payload = {
      event: String(eventName || ''),
      visitor_id: visitorId,
      session_id: sessionId,
      path: window.location.pathname || '/',
      lang: (document.documentElement.lang || 'en').toLowerCase() === 'es' ? 'es' : 'en',
      referrer: document.referrer || '',
      consent: 'granted',
      utm: utmCache,
      extra: extra && typeof extra === 'object' ? extra : {}
    };

    var body = JSON.stringify(payload);
    if (navigator.sendBeacon) {
      try {
        var blob = new Blob([body], { type: 'application/json' });
        if (navigator.sendBeacon(ENDPOINT, blob)) return true;
      } catch (e) {
        /* Fall through to fetch. */
      }
    }

    try {
      fetch(ENDPOINT, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: body,
        keepalive: true,
        credentials: 'same-origin'
      }).catch(function () {});
      return true;
    } catch (e) {
      return false;
    }
  }

  function visitorIdPublic() {
    if (!canTrack()) return '';
    return getVisitorId();
  }

  window.GSAnalytics = {
    track: function (name, extra) {
      return sendEvent(name, extra);
    },
    visitorId: visitorIdPublic
  };

  function q(sel) {
    return document.querySelector(sel);
  }

  function showBanner() {
    if (!state.banner) return;
    state.banner.hidden = false;
    state.banner.removeAttribute('aria-hidden');
    if (state.gpc) {
      if (state.gpcNote) state.gpcNote.hidden = false;
      if (state.acceptBtn) {
        state.acceptBtn.style.display = 'none';
        state.acceptBtn.setAttribute('aria-hidden', 'true');
        state.acceptBtn.disabled = true;
      }
    } else {
      if (state.gpcNote) state.gpcNote.hidden = true;
      if (state.acceptBtn) {
        state.acceptBtn.style.display = '';
        state.acceptBtn.removeAttribute('aria-hidden');
        state.acceptBtn.disabled = false;
      }
    }
  }

  function hideBanner() {
    if (!state.banner) return;
    state.banner.hidden = true;
    state.banner.setAttribute('aria-hidden', 'true');
  }

  function dispatchConsent(choice) {
    document.dispatchEvent(new CustomEvent('gs:consent', { detail: { choice: choice } }));
  }

  function grantConsent() {
    if (state.gpc) return; // GPC/DNT means effective Decline; Accept is not offered.
    state.consent = 'granted';
    writeStorage(CONSENT_KEY, 'granted');
    hideBanner();
    dispatchConsent('granted');
    sendEvent('pageview');
  }

  function declineConsent() {
    state.consent = 'denied';
    writeStorage(CONSENT_KEY, 'denied');
    clearAnalyticsIds();
    hideBanner();
    dispatchConsent('denied');
  }

  function bindBanner() {
    state.banner = q('[data-consent-banner]');
    state.acceptBtn = q('[data-consent-accept]');
    state.declineBtn = q('[data-consent-decline]');
    state.gpcNote = q('[data-consent-gpc-note]');

    if (state.acceptBtn) {
      state.acceptBtn.addEventListener('click', function (e) {
        e.preventDefault();
        grantConsent();
      });
    }
    if (state.declineBtn) {
      state.declineBtn.addEventListener('click', function (e) {
        e.preventDefault();
        declineConsent();
      });
    }

    document.addEventListener('click', function (e) {
      var choices = e.target && e.target.closest ? e.target.closest('[data-privacy-choices]') : null;
      if (!choices) return;
      e.preventDefault();
      showBanner();
      if (state.declineBtn && typeof state.declineBtn.focus === 'function') {
        state.declineBtn.focus();
      } else if (state.acceptBtn && !state.acceptBtn.hidden && typeof state.acceptBtn.focus === 'function') {
        state.acceptBtn.focus();
      }
    });
  }

  function normalizeHref(href) {
    return (href || '').trim();
  }

  function isCallLink(href) {
    return href.toLowerCase().indexOf('tel:') === 0;
  }

  function isWhatsAppLink(href) {
    var lower = href.toLowerCase();
    return lower.indexOf('https://wa.me/') === 0 || lower.indexOf('https://api.whatsapp.com/') === 0 ||
      lower.indexOf('http://wa.me/') === 0;
  }

  function isBookingLink(anchor) {
    var href = normalizeHref(anchor.getAttribute('href'));
    if (!href) return false;
    // Match booking.html links, including relative/absolute paths and query strings.
    try {
      var url = new URL(href, window.location.origin);
      var path = (url.pathname || '').toLowerCase();
      return path === '/booking.html' || path === '/booking' ||
        path.slice(-13) === '/booking.html';
    } catch (e) {
      var lower = href.toLowerCase();
      return lower.indexOf('booking.html') !== -1;
    }
  }

  function bindClickTracking() {
    document.addEventListener('click', function (e) {
      var anchor = e.target && e.target.closest ? e.target.closest('a[href]') : null;
      if (!anchor) return;
      var href = normalizeHref(anchor.getAttribute('href'));
      if (!href) return;

      if (isCallLink(href)) {
        sendEvent('click_call', { target: 'call' });
        return;
      }
      if (isWhatsAppLink(href)) {
        sendEvent('click_whatsapp', { target: 'whatsapp' });
        return;
      }
      if (isBookingLink(anchor)) {
        sendEvent('booking_open', { target: 'booking' });
      }
    }, true);
  }

  function bindCustomEvents() {
    document.addEventListener('site:quote-start', function () {
      sendEvent('quote_start');
    });
    document.addEventListener('site:quote-result', function (e) {
      var detail = e && e.detail ? e.detail : {};
      sendEvent('quote_result', {
        vehicle: detail.vehicle || '',
        service: detail.service || ''
      });
    });
    document.addEventListener('site:booking-submit', function (e) {
      var detail = e && e.detail ? e.detail : {};
      sendEvent('booking_submit', {
        tracking_code_present: !!detail.trackingCode,
        demo: !!detail.demo
      });
    });
    document.addEventListener('site:track-lookup', function (e) {
      var detail = e && e.detail ? e.detail : {};
      // Do not send the raw tracking code; just that a lookup happened.
      sendEvent('track_lookup', { has_code: !!detail.code });
    });
  }

  function init() {
    if (isAdminPath()) return;

    state.gpc = hasPrivacySignal();
    state.consent = readConsent();

    if (state.gpc) {
      // GPC/DNT is an explicit opt-out: record denied if nothing is stored,
      // never create ids, never send requests. Banner stays hidden unless the
      // visitor opens "Privacy choices", where we show the GPC note and only
      // offer Decline/Close (no Accept).
      if (!state.consent) {
        writeStorage(CONSENT_KEY, 'denied');
      }
      state.consent = 'denied';
      clearAnalyticsIds();
      dispatchConsent('denied');
    }

    bindBanner();
    bindClickTracking();
    bindCustomEvents();

    if (!state.gpc && !state.consent) {
      showBanner();
      return;
    }

    if (state.consent === 'granted' && !state.gpc) {
      hideBanner();
      sendEvent('pageview');
      return;
    }

    // denied (or GPC): keep banner hidden, no tracking.
    hideBanner();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
