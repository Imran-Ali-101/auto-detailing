(function () {
  'use strict';

  var CONSENT_KEY = 'gs_consent';
  var CONFIG_ENDPOINT = '/api/gtm/config';
  var GTM_SRC = 'https://www.googletagmanager.com/gtm.js?id=';
  var CONTAINER_RE = /^GTM-[A-Z0-9]{4,12}$/;

  var state = {
    consent: false,
    containerId: '',
    ready: false,
    initializing: false,
    pageViewSent: false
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

  function readConsentGranted() {
    return readStorage(CONSENT_KEY) === 'granted' && !hasPrivacySignal();
  }

  function deleteCookie(name) {
    try {
      document.cookie = name + '=; Max-Age=0; path=/; SameSite=Lax';
    } catch (e) {}
  }

  function deleteGaCookies() {
    deleteCookie('_ga');
    try {
      var parts = String(document.cookie || '').split(';');
      for (var i = 0; i < parts.length; i += 1) {
        var name = parts[i].split('=')[0].trim();
        if (name.indexOf('_ga_') === 0) {
          deleteCookie(name);
        }
      }
    } catch (e) {}
  }

  function ensureDataLayer() {
    window.dataLayer = window.dataLayer || [];
    return window.dataLayer;
  }

  function pushEvent(obj) {
    if (!state.ready) return;
    try {
      ensureDataLayer().push(obj);
    } catch (e) {}
  }

  function pagePath() {
    return window.location.pathname || '/';
  }

  function pageLocation() {
    return window.location.origin + pagePath();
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

  function injectGtm(containerId) {
    try {
      window.dataLayer = window.dataLayer || [];
      window.dataLayer.push({ 'gtm.start': Date.now(), event: 'gtm.js' });
      var j = document.createElement('script');
      j.async = true;
      j.src = GTM_SRC + encodeURIComponent(containerId);
      j.id = 'gs-gtm';
      j.setAttribute('data-gs-gtm', 'true');
      var f = document.getElementsByTagName('script')[0];
      if (f && f.parentNode) {
        f.parentNode.insertBefore(j, f);
      } else {
        (document.head || document.body || document.documentElement).appendChild(j);
      }
    } catch (e) {}
  }

  function sendPageView() {
    if (!state.ready || state.pageViewSent) return;
    state.pageViewSent = true;
    pushEvent({
      event: 'pageview',
      page_path: pagePath(),
      page_location: pageLocation()
    });
  }

  function bindClickTracking() {
    document.addEventListener('click', function (e) {
      if (!state.ready) return;
      var anchor = e.target && e.target.closest ? e.target.closest('a[href]') : null;
      if (!anchor) return;
      var href = normalizeHref(anchor.getAttribute('href'));
      if (!href) return;

      if (isCallLink(href)) {
        pushEvent({ event: 'click_call' });
        return;
      }
      if (isWhatsAppLink(href)) {
        pushEvent({ event: 'click_whatsapp' });
        return;
      }
      if (isBookingLink(anchor)) {
        pushEvent({ event: 'booking_open' });
      }
    }, true);
  }

  function bindCustomEvents() {
    document.addEventListener('site:quote-start', function () {
      pushEvent({ event: 'quote_start' });
    });

    document.addEventListener('site:quote-result', function (e) {
      if (!state.ready) return;
      var detail = e && e.detail ? e.detail : {};
      pushEvent({
        event: 'quote_result',
        vehicle: String(detail.vehicle || '').trim().slice(0, 100),
        service: String(detail.service || '').trim().slice(0, 100)
      });
    });

    document.addEventListener('site:booking-submit', function (e) {
      if (!state.ready) return;
      var detail = e && e.detail ? e.detail : {};
      var eventId = String(detail.eventId || '').trim();
      var payload = { event: 'booking_submit' };
      if (eventId) payload.event_id = eventId;
      pushEvent(payload);
    });

    document.addEventListener('site:track-lookup', function (e) {
      if (!state.ready) return;
      var detail = e && e.detail ? e.detail : {};
      pushEvent({ event: 'track_lookup', has_code: !!detail.code });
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
        var containerId = String(data.container_id || '').trim();
        if (!containerId) return;
        if (!CONTAINER_RE.test(containerId)) return;
        state.containerId = containerId;
        injectGtm(containerId);
        state.ready = true;
        try {
          ensureDataLayer().push({
            event: 'consent_update',
            analytics_consent: 'granted',
            marketing_consent: 'granted'
          });
        } catch (e) {}
        sendPageView();
      })
      .catch(function () {
        state.initializing = false;
      });
  }

  function initIfConsented() {
    if (!readConsentGranted()) return;
    if (isAdminPath()) return;
    state.consent = true;
    fetchConfigAndInit();
  }

  function onConsentGranted() {
    if (hasPrivacySignal()) return;
    if (isAdminPath()) return;
    state.consent = true;
    if (state.ready) {
      sendPageView();
      return;
    }
    fetchConfigAndInit();
  }

  function onConsentDenied() {
    // Push denial before clearing, then remove GTM artifacts/cookies.
    var wasGranted = state.consent || state.ready;
    state.consent = false;
    state.ready = false;
    state.initializing = false;
    state.pageViewSent = false;
    state.containerId = '';
    if (wasGranted) {
      try {
        window.dataLayer = window.dataLayer || [];
        window.dataLayer.push({
          event: 'consent_update',
          analytics_consent: 'denied',
          marketing_consent: 'denied'
        });
      } catch (e) {}
    }
    try {
      var script = document.getElementById('gs-gtm');
      if (script && script.parentNode) script.parentNode.removeChild(script);
    } catch (e) {}
    deleteGaCookies();
    try {
      window.dataLayer = [];
    } catch (e) {}
  }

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
