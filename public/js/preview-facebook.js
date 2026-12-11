/*
 * Gulf Standard preview Facebook data adapter.
 *
 * Deterministic sample data for the admin Facebook page.
 * Exposes window.GulfPreviewFacebook.seed(now) -> { settings, customers, events }.
 *
 * IIFE, var, no modules — matches preview-store.js and admin-data.js style.
 */
(function () {
  'use strict';

  function mulberry32(a) {
    return function () {
      var t = (a += 0x6d2b79f5);
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function pick(rng, arr) {
    return arr[Math.floor(rng() * arr.length)];
  }

  function randInt(rng, min, max) {
    return min + Math.floor(rng() * (max - min + 1));
  }

  function pad(n) {
    return n < 10 ? '0' + n : String(n);
  }

  function isoDateDaysAgo(now, days, hour, minute) {
    var d = new Date(now.getTime());
    d.setUTCDate(d.getUTCDate() - days);
    d.setUTCHours(hour == null ? 14 : hour, minute == null ? 30 : minute, 0, 0);
    return d.toISOString();
  }

  function uuidLike(rng) {
    function hex(n) {
      var s = '';
      for (var i = 0; i < n; i++) s += Math.floor(rng() * 16).toString(16);
      return s;
    }
    return hex(8) + '-' + hex(4) + '-4' + hex(3) + '-' + hex(4) + '-' + hex(12);
  }

  var NAMES = [
    { name: 'Maria Gonzalez', email: 'maria.gonzalez@example.com', phone: '+1 (813) 555-0142', city: 'Tampa', state: 'FL', zip: '33602' },
    { name: 'James Whitaker', email: 'james.whitaker@example.com', phone: '+1 (813) 555-0178', city: 'Tampa', state: 'FL', zip: '33606' },
    { name: 'Aisha Rahman', email: 'aisha.rahman@example.com', phone: '+1 (727) 555-0133', city: 'St. Petersburg', state: 'FL', zip: '33701' },
    { name: 'Carlos Mendez', email: 'carlos.mendez@example.com', phone: '+1 (813) 555-0191', city: 'Brandon', state: 'FL', zip: '33511' },
    { name: 'Brittany Cole', email: 'brittany.cole@example.com', phone: '+1 (813) 555-0164', city: 'Riverview', state: 'FL', zip: '33578' },
    { name: 'Darnell Brooks', email: 'darnell.brooks@example.com', phone: '+1 (813) 555-0127', city: 'Tampa', state: 'FL', zip: '33612' },
    { name: 'Sofia Petrov', email: 'sofia.petrov@example.com', phone: '+1 (727) 555-0189', city: 'Clearwater', state: 'FL', zip: '33755' },
    { name: 'Tyler Nguyen', email: 'tyler.nguyen@example.com', phone: '+1 (813) 555-0155', city: 'Tampa', state: 'FL', zip: '33647' },
    { name: 'Rachel Kim', email: 'rachel.kim@example.com', phone: '+1 (813) 555-0119', city: 'Wesley Chapel', state: 'FL', zip: '33544' },
    { name: 'Marcus Johnson', email: 'marcus.johnson@example.com', phone: '+1 (813) 555-0183', city: 'Tampa', state: 'FL', zip: '33604' },
    { name: 'Elena Vasquez', email: 'elena.vasquez@example.com', phone: '+1 (727) 555-0147', city: 'Largo', state: 'FL', zip: '33770' },
    { name: 'Noah Patel', email: 'noah.patel@example.com', phone: '+1 (813) 555-0168', city: 'Carrollwood', state: 'FL', zip: '33618' },
    { name: 'Hannah Rivera', email: 'hannah.rivera@example.com', phone: '+1 (813) 555-0136', city: 'Temple Terrace', state: 'FL', zip: '33617' },
    { name: 'Omar Hassan', email: 'omar.hassan@example.com', phone: '+1 (813) 555-0194', city: 'Tampa', state: 'FL', zip: '33609' }
  ];

  function readPreviewOrders() {
    try {
      var store = window.GulfPreviewStore;
      if (store && typeof store.listOrders === 'function') {
        var res = store.listOrders({ page: 1, perPage: 50 });
        if (res && res.ok && Array.isArray(res.items)) return res.items;
      }
    } catch (e) {
      /* ignore */
    }
    return [];
  }

  function seed(now) {
    var base = now instanceof Date ? new Date(now.getTime()) : new Date();
    var rng = mulberry32(20260411);
    var orders = readPreviewOrders();

    /* Settings */
    var settings = {
      pixel_id: '123456789012345',
      mode: 'manual',
      test_event_code: ''
    };

    /* Customers: 14 rows, mixed statuses. Some too_old (>7 days), some not. */
    var statusPlan = [
      'sent', 'sent', 'failed', 'not_sent', 'sent', 'skipped', 'not_sent',
      'sent', 'failed', 'not_sent', 'sent', 'skipped', 'not_sent', 'sent'
    ];
    var consentPlan = [true, true, true, false, true, false, true, true, true, false, true, true, true, false];
    /* days ago: mix of recent (<=7) and old (>7) so too_old shows */
    var daysAgoPlan = [1, 2, 3, 5, 6, 8, 10, 12, 0, 4, 15, 20, 2, 9];

    var customers = [];
    for (var i = 0; i < 14; i++) {
      var person = NAMES[i];
      var order = orders[i] || null;
      var bookingId = order ? order.id : (1001 + i);
      var trackingCode = order ? order.tracking_code : ('GS-DEMO-' + (1001 + i));
      var daysAgo = daysAgoPlan[i];
      var createdAt = isoDateDaysAgo(base, daysAgo, 9 + (i % 8), 10 + (i * 3) % 50);
      var consent = consentPlan[i];
      var fbStatus = statusPlan[i];
      var tooOld = daysAgo > 7;
      var sentAt = null;
      var lastError = null;
      if (fbStatus === 'sent') {
        sentAt = isoDateDaysAgo(base, Math.max(0, daysAgo - 1), 10 + (i % 6), 20 + i);
        lastError = null;
      } else if (fbStatus === 'failed') {
        lastError = i % 2 === 0 ? 'Invalid email hash format' : 'Meta API timeout (simulated)';
      } else if (fbStatus === 'skipped') {
        lastError = consent ? 'Missing required match key' : 'No marketing consent';
      }

      /* data quality: higher when consented and has contact info */
      var quality = 40;
      if (person.email) quality += 20;
      if (person.phone) quality += 15;
      if (consent) quality += 15;
      if (person.city) quality += 5;
      if (person.zip) quality += 5;
      quality = Math.min(100, quality - (i % 3) * 5);

      customers.push({
        booking_id: bookingId,
        tracking_code: trackingCode,
        name: person.name,
        email: person.email,
        phone: person.phone,
        city: person.city,
        state: person.state,
        zip: person.zip,
        country: 'US',
        created_at: createdAt,
        marketing_consent: consent,
        consent_at: consent ? isoDateDaysAgo(base, daysAgo, 9 + (i % 8), 5 + (i * 2) % 50) : null,
        fb_status: fbStatus,
        fb_sent_at: sentAt,
        fb_last_error: lastError,
        data_quality: quality,
        has_event_id: fbStatus === 'sent' || fbStatus === 'failed' || i % 4 === 0,
        too_old: tooOld
      });
    }

    /* Events: ~10 rows */
    var eventPlan = [
      { event_name: 'Lead', source: 'server', status: 'sent', bookingIdx: 0, daysAgo: 1 },
      { event_name: 'Lead', source: 'server', status: 'sent', bookingIdx: 1, daysAgo: 2 },
      { event_name: 'PageView', source: 'browser', status: 'sent', bookingIdx: 2, daysAgo: 3 },
      { event_name: 'Lead', source: 'server', status: 'failed', bookingIdx: 2, daysAgo: 3 },
      { event_name: 'Contact', source: 'server', status: 'sent', bookingIdx: 4, daysAgo: 6 },
      { event_name: 'ViewContent', source: 'browser', status: 'sent', bookingIdx: 7, daysAgo: 12 },
      { event_name: 'Lead', source: 'server', status: 'skipped', bookingIdx: 5, daysAgo: 8 },
      { event_name: 'TestEvent', source: 'simulated', status: 'simulated', bookingIdx: 8, daysAgo: 0 },
      { event_name: 'Lead', source: 'server', status: 'sent', bookingIdx: 10, daysAgo: 15 },
      { event_name: 'Lead', source: 'server', status: 'failed', bookingIdx: 8, daysAgo: 0 }
    ];

    var events = [];
    for (var j = 0; j < eventPlan.length; j++) {
      var plan = eventPlan[j];
      var cust = customers[plan.bookingIdx];
      var evId = uuidLike(rng);
      var ts = isoDateDaysAgo(base, plan.daysAgo, 10 + (j % 7), 15 + (j * 7) % 45);
      var fbtrace = 'preview-trace-' + (100000 + j);
      var err = null;
      var response = { events_received: 0, fbtrace_id: null };

      if (plan.status === 'sent') {
        response = { events_received: 1, fbtrace_id: fbtrace };
      } else if (plan.status === 'simulated') {
        response = { events_received: 1, fbtrace_id: 'preview' };
      } else if (plan.status === 'failed') {
        err = plan.bookingIdx === 8 ? 'Invalid access token (simulated)' : 'Temporary send failure (simulated)';
        response = { events_received: 0, fbtrace_id: fbtrace };
      } else if (plan.status === 'skipped') {
        err = 'No marketing consent';
        response = { events_received: 0, fbtrace_id: null };
      }

      events.push({
        id: 'fb-ev-' + (j + 1) + '-' + evId.slice(0, 8),
        ts: ts,
        booking_id: cust ? cust.booking_id : null,
        event_name: plan.event_name,
        event_id: evId,
        source: plan.source,
        status: plan.status,
        response: response,
        error: err
      });
    }

    /* Sort events newest first for convenience */
    events.sort(function (a, b) {
      return String(b.ts).localeCompare(String(a.ts));
    });

    return {
      settings: settings,
      customers: customers,
      events: events
    };
  }

  window.GulfPreviewFacebook = {
    seed: seed
  };
})();
