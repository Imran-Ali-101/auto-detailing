/*
 * Gulf Standard preview analytics seed.
 *
 * Deterministic synthetic events for ~6 months ending today.
 * Exposes window.GulfPreviewAnalytics.seed(now) -> array of events.
 */
(function () {
  'use strict';

  /* Mulberry32 PRNG - deterministic, fast, good enough for our use */
  function mulberry32(a) {
    return function () {
      var t = (a += 0x6d2b79f5);
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function pickWeighted(rng, items, weights) {
    var total = 0;
    for (var i = 0; i < weights.length; i++) total += weights[i];
    var r = rng() * total;
    var acc = 0;
    for (var i = 0; i < items.length; i++) {
      acc += weights[i];
      if (r <= acc) return items[i];
    }
    return items[items.length - 1];
  }

  function pick(rng, arr) {
    return arr[Math.floor(rng() * arr.length)];
  }

  function randInt(rng, min, max) {
    return min + Math.floor(rng() * (max - min + 1));
  }

  function round2(n) {
    return Math.round(n * 100) / 100;
  }

  /* Geographic data */
  var CITIES = [
    { city: 'Tampa', region: 'FL', country: 'US', lat: 27.95, lng: -82.46, weight: 80, tz: 'America/New_York' },
    { city: 'Orlando', region: 'FL', country: 'US', lat: 28.54, lng: -81.38, weight: 8, tz: 'America/New_York' },
    { city: 'Miami', region: 'FL', country: 'US', lat: 25.76, lng: -80.19, weight: 7, tz: 'America/New_York' },
    { city: 'Atlanta', region: 'GA', country: 'US', lat: 33.75, lng: -84.39, weight: 3, tz: 'America/New_York' },
    { city: 'New York', region: 'NY', country: 'US', lat: 40.71, lng: -74.01, weight: 2, tz: 'America/New_York' }
  ];
  var CITY_WEIGHTS = CITIES.map(function (c) { return c.weight; });

  /* UTM distributions */
  var UTM_SOURCES = [
    { source: 'google', medium: 'organic', campaign: '(not set)', weight: 35 },
    { source: 'instagram', medium: 'social', campaign: 'summer_shine', weight: 15 },
    { source: 'facebook', medium: 'social', campaign: 'local_ads', weight: 12 },
    { source: 'direct', medium: '(none)', campaign: '(not set)', weight: 25 },
    { source: 'referral', medium: 'referral', campaign: '(not set)', weight: 8 },
    { source: 'google', medium: 'cpc', campaign: 'fl_detailers', weight: 5 }
  ];
  var UTM_WEIGHTS = UTM_SOURCES.map(function (u) { return u.weight; });

  /* Device / Browser / OS / Language */
  var DEVICES = [
    { device: 'mobile', weight: 65 },
    { device: 'desktop', weight: 30 },
    { device: 'tablet', weight: 5 }
  ];
  var DEVICE_WEIGHTS = DEVICES.map(function (d) { return d.weight; });

  var BROWSERS = [
    { browser: 'Chrome', version: '120.0.0', os: 'Windows', weight: 30 },
    { browser: 'Chrome', version: '120.0.0', os: 'Android', weight: 25 },
    { browser: 'Safari', version: '17.2', os: 'iOS', weight: 20 },
    { browser: 'Safari', version: '17.2', os: 'macOS', weight: 10 },
    { browser: 'Firefox', version: '121.0', os: 'Windows', weight: 5 },
    { browser: 'Edge', version: '120.0.0', os: 'Windows', weight: 5 },
    { browser: 'Chrome', version: '120.0.0', os: 'macOS', weight: 3 },
    { browser: 'Firefox', version: '121.0', os: 'macOS', weight: 2 }
  ];
  var BROWSER_WEIGHTS = BROWSERS.map(function (b) { return b.weight; });

  var LANGUAGES = [
    { lang: 'en-US', weight: 85 },
    { lang: 'es-US', weight: 12 },
    { lang: 'en-GB', weight: 3 }
  ];
  var LANG_WEIGHTS = LANGUAGES.map(function (l) { return l.weight; });

  /* Paths on the site */
  var PATHS = [
    '/', '/services', '/ceramic-coating', '/interior-detailing', '/pricing',
    '/booking', '/quote', '/gallery', '/about', '/contact', '/tracking'
  ];

  var REFERRER_HOSTS = [
    '', 'google.com', 'instagram.com', 'facebook.com', 'maps.google.com',
    'yelp.com', 'angie.com', 'nextdoor.com', 'tampabay.com'
  ];

  /* IP ranges from documentation (RFC 5737) */
  var IP_RANGES = [
    '203.0.113.',
    '198.51.100.',
    '192.0.2.'
  ];

  /* Event types and their probabilities */
  var EVENT_TYPES = [
    { event: 'pageview', weight: 100 },           // every visit starts with this
    { event: 'quote_start', weight: 35 },
    { event: 'quote_result', weight: 28 },
    { event: 'booking_open', weight: 22 },
    { event: 'booking_submit', weight: 12 },
    { event: 'track_lookup', weight: 8 },
    { event: 'click_call', weight: 18 },
    { event: 'click_whatsapp', weight: 10 }
  ];
  var EVENT_WEIGHTS = EVENT_TYPES.map(function (e) { return e.weight; });

  /* Vehicle and service for quote_result extra */
  var VEHICLES = ['sedan', 'suv', 'truck'];
  var SERVICES = ['wash', 'polish', 'ceramic', 'interior'];
  var PACKAGES = ['essential', 'signature', 'ultimate'];

  function generateIp(rng) {
    var prefix = pick(rng, IP_RANGES);
    var suffix = randInt(rng, 1, 254);
    return prefix + suffix;
  }

  function generateVisitorId(rng, base) {
    return 'vis-' + base.toString(36) + '-' + Math.floor(rng() * 1e9).toString(36);
  }

  function generateSessionId(rng, base) {
    return 'sess-' + base.toString(36) + '-' + Math.floor(rng() * 1e9).toString(36);
  }

  function dayStart(ts) {
    var d = new Date(ts);
    d.setUTCHours(0, 0, 0, 0);
    return d.getTime();
  }

  function addDays(ts, days) {
    return ts + days * 86400000;
  }

  function addHours(ts, hours) {
    return ts + hours * 3600000;
  }

  function addMinutes(ts, minutes) {
    return ts + minutes * 60000;
  }

  function seed(now) {
    var end = new Date(now);
    end.setUTCHours(23, 59, 59, 999);
    var endMs = end.getTime();

    var start = new Date(endMs);
    start.setUTCDate(start.getUTCDate() - 182); // ~6 months (183 days inclusive)
    var startMs = start.getTime();

    var totalDays = Math.floor((endMs - startMs) / 86400000) + 1;

    /* Fixed seed for deterministic generation */
    var masterRng = mulberry32(0x47756c66); // 'Gulf' as hex-ish

    /* Pre-generate visitor pool sized to yield ~2,000-4,000 total events over 6 months */
    var visitorCount = 320 + Math.floor(masterRng() * 60); // ~320-380 visitors
    var visitors = [];
    var bookedVisitorIds = new Set();

    /* Some visitors will be "booked" - tie to preview orders */
    var bookedCount = 24 + Math.floor(masterRng() * 10); // 24-34 booked visitors

    for (var v = 0; v < visitorCount; v++) {
      var vrng = mulberry32(masterRng() * 0x100000000 >>> 0);
      var cityInfo = pickWeighted(vrng, CITIES, CITY_WEIGHTS);
      var utm = pickWeighted(vrng, UTM_SOURCES, UTM_WEIGHTS);
      var deviceInfo = pickWeighted(vrng, DEVICES, DEVICE_WEIGHTS);
      var browserInfo = pickWeighted(vrng, BROWSERS, BROWSER_WEIGHTS);
      var langInfo = pickWeighted(vrng, LANGUAGES, LANG_WEIGHTS);
      var ip = generateIp(vrng);
      var visitorId = generateVisitorId(vrng, v);
      var firstVisitDay = randInt(vrng, 0, totalDays - 1);
      var firstVisitMs = addDays(startMs, firstVisitDay);
      var sessionCount = 1 + (vrng() < 0.28 ? 1 : 0) + (vrng() < 0.08 ? 1 : 0); // mostly 1, some 2-3

      var isBooked = v < bookedCount;
      if (isBooked) bookedVisitorIds.add(visitorId);

      visitors.push({
        visitorId: visitorId,
        cityInfo: cityInfo,
        utm: utm,
        deviceInfo: deviceInfo,
        browserInfo: browserInfo,
        langInfo: langInfo,
        ip: ip,
        firstVisitMs: firstVisitMs,
        sessionCount: sessionCount,
        isBooked: isBooked
      });
    }

    var events = [];
    var eventCounter = 0;

    /* Generate sessions and events for each visitor */
    visitors.forEach(function (visitor) {
      var vrng = mulberry32((visitor.visitorId.split('-')[1] || '0') * 1 >>> 0);

      for (var s = 0; s < visitor.sessionCount; s++) {
        var sessionRng = mulberry32(vrng() * 0x100000000 >>> 0);
        var sessionId = generateSessionId(sessionRng, eventCounter++);
        var sessionDayOffset = randInt(sessionRng, 0, totalDays - 1);
        var sessionBaseMs = addDays(startMs, sessionDayOffset);

        /* Hour of day - weighted toward business hours 8-18, some evening */
        var hourWeights = [
          1, 1, 1, 1, 1, 2, 3, 5, 8, 12, 15, 18, 20, 22, 24, 25, 24, 22, 18, 12, 8, 4, 2, 1
        ];
        var hourTotal = hourWeights.reduce(function (a, b) { return a + b; }, 0);
        var hourRand = sessionRng() * hourTotal;
        var hour = 0;
        var acc = 0;
        for (var h = 0; h < 24; h++) {
          acc += hourWeights[h];
          if (hourRand <= acc) { hour = h; break; }
        }
        var sessionStartMs = addHours(sessionBaseMs, hour);
        var sessionStartMsAdjusted = addMinutes(sessionStartMs, randInt(sessionRng, 0, 59));

        /* Day of week pattern - slightly more on weekends */
        var dow = new Date(sessionStartMsAdjusted).getUTCDay();
        var dowBoost = (dow === 0 || dow === 6) ? 1.3 : 1.0;

        /* Number of pageviews in this session: 1-3 */
        var pageviewCount = 1 + randInt(sessionRng, 0, 2);
        var currentMs = sessionStartMsAdjusted;

        for (var p = 0; p < pageviewCount; p++) {
          var pageRng = mulberry32(sessionRng() * 0x100000000 >>> 0);
          var path = pick(pageRng, PATHS);
          var referrer = p === 0 ? pick(pageRng, REFERRER_HOSTS) : '';

          var event = {
            ts: new Date(currentMs).toISOString(),
            visitor_id: visitor.visitorId,
            session_id: sessionId,
            event: 'pageview',
            path: path,
            referrer_host: referrer,
            utm_source: visitor.utm.source,
            utm_medium: visitor.utm.medium,
            utm_campaign: visitor.utm.campaign,
            country: visitor.cityInfo.country,
            region: visitor.cityInfo.region,
            city: visitor.cityInfo.city,
            lat: round2(visitor.cityInfo.lat + (pageRng() - 0.5) * 0.02),
            lng: round2(visitor.cityInfo.lng + (pageRng() - 0.5) * 0.02),
            tz: visitor.cityInfo.tz,
            browser: visitor.browserInfo.browser,
            browser_version: visitor.browserInfo.version,
            os: visitor.browserInfo.os,
            device: visitor.deviceInfo.device,
            lang: visitor.langInfo.lang,
            ip_masked: visitor.ip,
            extra: {}
          };
          events.push(event);

          /* Possibly generate additional events in this session */
          var extraEvents = [];
          var eventRolls = ['quote_start', 'quote_result', 'booking_open', 'booking_submit', 'track_lookup', 'click_call', 'click_whatsapp'];
          eventRolls.forEach(function (evType) {
            var evDef = EVENT_TYPES.find(function (e) { return e.event === evType; });
            var baseProb = evDef.weight / 100;
            /* Adjust probabilities based on funnel position */
            var prob = baseProb;
            if (evType === 'quote_result' && !extraEvents.some(function (e) { return e.event === 'quote_start'; })) prob *= 0.3;
            if (evType === 'booking_open' && !extraEvents.some(function (e) { return e.event === 'quote_result'; })) prob *= 0.4;
            if (evType === 'booking_submit' && !extraEvents.some(function (e) { return e.event === 'booking_open'; })) prob *= 0.5;
            if (evType === 'track_lookup') prob *= 0.15; // rarer
            if (pageRng() < prob * dowBoost) {
              var extraEvent = {
                ts: new Date(addMinutes(currentMs, randInt(pageRng, 1, 15))).toISOString(),
                visitor_id: visitor.visitorId,
                session_id: sessionId,
                event: evType,
                path: path,
                referrer_host: referrer,
                utm_source: visitor.utm.source,
                utm_medium: visitor.utm.medium,
                utm_campaign: visitor.utm.campaign,
                country: visitor.cityInfo.country,
                region: visitor.cityInfo.region,
                city: visitor.cityInfo.city,
                lat: round2(visitor.cityInfo.lat + (pageRng() - 0.5) * 0.02),
                lng: round2(visitor.cityInfo.lng + (pageRng() - 0.5) * 0.02),
                tz: visitor.cityInfo.tz,
                browser: visitor.browserInfo.browser,
                browser_version: visitor.browserInfo.version,
                os: visitor.browserInfo.os,
                device: visitor.deviceInfo.device,
                lang: visitor.langInfo.lang,
                ip_masked: visitor.ip,
                extra: {}
              };
              if (evType === 'quote_result') {
                extraEvent.extra.vehicle = pick(pageRng, VEHICLES);
                extraEvent.extra.service = pick(pageRng, SERVICES);
                extraEvent.extra.package = pick(pageRng, PACKAGES);
              } else if (evType === 'booking_submit') {
                extraEvent.extra.vehicle = pick(pageRng, VEHICLES);
                extraEvent.extra.service = pick(pageRng, SERVICES);
                extraEvent.extra.package = pick(pageRng, PACKAGES);
                extraEvent.extra.location_type = pick(pageRng, ['mobile', 'studio']);
              } else if (evType === 'track_lookup') {
                extraEvent.extra.tracking_code = 'GS-DEMO-' + Math.floor(pageRng() * 1679616).toString(36).toUpperCase().slice(0, 4).padStart(4, '0');
              }
              extraEvents.push(extraEvent);
            }
          });

          /* If visitor is booked, ensure at least one booking_submit exists across sessions */
          if (visitor.isBooked && s === visitor.sessionCount - 1 && p === pageviewCount - 1) {
            var hasBookingSubmit = extraEvents.some(function (e) { return e.event === 'booking_submit'; });
            if (!hasBookingSubmit) {
              var pageRng2 = mulberry32(sessionRng() * 0x100000000 >>> 0);
              extraEvents.push({
                ts: new Date(addMinutes(currentMs, randInt(pageRng2, 1, 10))).toISOString(),
                visitor_id: visitor.visitorId,
                session_id: sessionId,
                event: 'booking_submit',
                path: '/booking',
                referrer_host: referrer,
                utm_source: visitor.utm.source,
                utm_medium: visitor.utm.medium,
                utm_campaign: visitor.utm.campaign,
                country: visitor.cityInfo.country,
                region: visitor.cityInfo.region,
                city: visitor.cityInfo.city,
                lat: round2(visitor.cityInfo.lat + (pageRng2() - 0.5) * 0.02),
                lng: round2(visitor.cityInfo.lng + (pageRng2() - 0.5) * 0.02),
                tz: visitor.cityInfo.tz,
                browser: visitor.browserInfo.browser,
                browser_version: visitor.browserInfo.version,
                os: visitor.browserInfo.os,
                device: visitor.deviceInfo.device,
                lang: visitor.langInfo.lang,
                ip_masked: visitor.ip,
                extra: {
                  vehicle: pick(pageRng2, VEHICLES),
                  service: pick(pageRng2, SERVICES),
                  package: pick(pageRng2, PACKAGES),
                  location_type: pick(pageRng2, ['mobile', 'studio'])
                }
              });
            }
          }

          events.push.apply(events, extraEvents);
          currentMs = addMinutes(currentMs, randInt(pageRng, 1, 8));
        }
      }
    });

    /* Sort events by timestamp */
    events.sort(function (a, b) {
      return new Date(a.ts).getTime() - new Date(b.ts).getTime();
    });

    /* Expose booked visitor IDs so the store can tie them to preview orders */
    window.GulfPreviewAnalytics._bookedVisitorIds = Array.from(bookedVisitorIds);

    return events;
  }

  window.GulfPreviewAnalytics = {
    seed: seed,
    bookedVisitorIds: function () { return (window.GulfPreviewAnalytics._bookedVisitorIds || []).slice(); }
  };
})();