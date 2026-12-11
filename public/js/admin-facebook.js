/* Admin Facebook page.
 *
 * All data flows through window.AdminData (preview store in preview mode,
 * /api/admin/facebook/* in live mode). This file never calls /api/admin/*
 * directly. Labels come from hidden spans rendered from data/site.js
 * (pages.admin.facebook), so there is no second copy of the copy here.
 */
(function () {
  'use strict';

  var overviewSeq = 0;
  var customersSeq = 0;
  var eventsSeq = 0;
  var settingsSeq = 0;
  var checklistSeq = 0;
  var langObserver = null;

  var PARAM_DEFS = [
    'em', 'ph', 'fn', 'ln', 'ct', 'st', 'zp', 'country', 'external_id',
    'client_ip_address', 'client_user_agent', 'fbp', 'fbc'
  ];
  var CHECKLIST_ORDER = [
    'pixel_created', 'pixel_id_copied', 'token_added', 'test_code',
    'test_event_sent', 'domain_verified', 'consent_banner_live'
  ];
  /* Fallbacks matching pages.admin.facebook in data/site.js, used only when
     no hidden span carries the label yet; rendered spans win when present. */
  var FALLBACK_LABELS = {
    serverSide: { en: 'Stored server-side', es: 'Guardado en el servidor' },
    reasonNoPixel: { en: 'No Pixel ID configured', es: 'Sin Pixel ID configurado' }
  };
  var SERVER_SIDE_PARAMS = {
    client_ip_address: true,
    client_user_agent: true,
    fbp: true,
    fbc: true
  };

  function safeText(value) {
    return typeof value === 'string' ? value : (value == null ? '' : String(value));
  }

  function num(value) {
    var n = Number(value);
    return isFinite(n) ? n : 0;
  }

  function locale(lang) {
    return lang === 'es' ? 'es-US' : 'en-US';
  }

  function fmtInt(value, lang) {
    try {
      return new Intl.NumberFormat(locale(lang)).format(num(value));
    } catch (e) {
      return String(Math.round(num(value)));
    }
  }

  function fmtPct(value, lang) {
    try {
      return new Intl.NumberFormat(locale(lang), {
        style: 'percent',
        maximumFractionDigits: 1
      }).format(num(value));
    } catch (e) {
      return String(Math.round(num(value) * 100)) + '%';
    }
  }

  function fmtDateTime(value, lang) {
    if (!value) return '—';
    var date = new Date(value);
    if (isNaN(date.getTime())) return safeText(value);
    try {
      return new Intl.DateTimeFormat(locale(lang), {
        month: 'short',
        day: 'numeric',
        hour: 'numeric',
        minute: '2-digit'
      }).format(date);
    } catch (e) {
      return safeText(value);
    }
  }

  function fmtDate(value, lang) {
    if (!value) return '—';
    var date = new Date(value);
    if (isNaN(date.getTime())) return safeText(value);
    try {
      return new Intl.DateTimeFormat(locale(lang), {
        month: 'short',
        day: 'numeric',
        year: 'numeric'
      }).format(date);
    } catch (e) {
      return safeText(value);
    }
  }

  function currentLang() {
    var value = ((document.documentElement && document.documentElement.lang) || '').toLowerCase();
    return value === 'es' ? 'es' : 'en';
  }

  function pick(entry, lang) {
    if (!entry) return '';
    return lang === 'es' ? (entry.es || entry.en || '') : (entry.en || entry.es || '');
  }

  function hasValue(value) {
    return value != null && String(value).trim() !== '';
  }

  function firstName(name) {
    var text = safeText(name).trim();
    if (!text) return '';
    return text.split(/\s+/)[0] || '';
  }

  function lastName(name) {
    var text = safeText(name).trim();
    if (!text) return '';
    var parts = text.split(/\s+/);
    return parts.length > 1 ? parts[parts.length - 1] : '';
  }

  function cleanEmail(value) {
    return safeText(value).trim().toLowerCase();
  }

  function cleanPhone(value) {
    var digits = safeText(value).replace(/\D/g, '');
    if (digits.length === 11 && digits.charAt(0) === '1') return digits.slice(1);
    return digits;
  }

  function cleanName(value) {
    return safeText(value).trim().toLowerCase().replace(/\s+/g, ' ');
  }

  function cleanCity(value) {
    return safeText(value).trim().toLowerCase().replace(/[.,]/g, '');
  }

  function cleanState(value) {
    return safeText(value).trim().toLowerCase();
  }

  function cleanZip(value) {
    return safeText(value).replace(/\D/g, '');
  }

  function cleanCountry(value) {
    return safeText(value).trim().toLowerCase();
  }

  function fnvHash(text, seed) {
    var h = seed >>> 0;
    for (var i = 0; i < text.length; i++) {
      h ^= text.charCodeAt(i);
      h = Math.imul(h, 0x01000193);
    }
    return h >>> 0;
  }

  function pad8(n) {
    var text = (n >>> 0).toString(16);
    while (text.length < 8) text = '0' + text;
    return text;
  }

  /* Illustrative truncated hash for the cleaning-pipeline sample only.
     The real hash is made on the server; the browser never gets it in full. */
  function hash16(text) {
    var a = fnvHash(text, 2166136261);
    var b = fnvHash(text + '#' + a, 2246822519);
    return (pad8(a) + pad8(b)).slice(0, 16);
  }

  function readLabelMaps() {
    var labels = {};
    var params = {};
    var steps = {};
    var pipelineFields = {};
    document.querySelectorAll('[data-fb-label]').forEach(function (el) {
      var key = el.getAttribute('data-fb-label') || '';
      if (!key) return;
      labels[key] = {
        en: el.getAttribute('data-en') || '',
        es: el.getAttribute('data-es') || el.getAttribute('data-en') || ''
      };
    });
    document.querySelectorAll('[data-fb-param]').forEach(function (el) {
      var id = el.getAttribute('data-fb-param') || '';
      if (!id) return;
      params[id] = {
        en: el.getAttribute('data-en') || id,
        es: el.getAttribute('data-es') || el.getAttribute('data-en') || id
      };
    });
    document.querySelectorAll('[data-fb-step]').forEach(function (el) {
      var id = el.getAttribute('data-fb-step') || '';
      if (!id) return;
      steps[id] = {
        en: el.getAttribute('data-en') || id,
        es: el.getAttribute('data-es') || el.getAttribute('data-en') || id
      };
    });
    document.querySelectorAll('[data-fb-pipeline-field]').forEach(function (el) {
      var id = el.getAttribute('data-fb-pipeline-field') || '';
      if (!id) return;
      pipelineFields[id] = {
        en: el.getAttribute('data-en') || id,
        es: el.getAttribute('data-es') || el.getAttribute('data-en') || id
      };
    });
    return { labels: labels, params: params, steps: steps, pipelineFields: pipelineFields };
  }

  document.addEventListener('alpine:init', function () {
    if (!window.Alpine || typeof window.Alpine.data !== 'function') return;

    window.Alpine.data('facebookPage', function () {
      return {
        uiLang: 'en',
        isPreview: false,
        loading: true,
        error: false,
        activeTab: 'overview',

        overview: null,
        overviewLoading: true,

        settings: { pixel_id: '', mode: 'off', test_event_code: '', token_set: false },
        form: { pixel_id: '', test_event_code: '', mode: 'off' },
        savingSettings: false,
        settingsMessage: '',
        settingsMessageError: false,
        modeSaving: false,

        customers: [],
        customersPage: 1,
        customersPerPage: 20,
        customersHasMore: false,
        customersLoading: true,

        selectedIds: [],
        sendingIds: [],
        sendNotice: '',
        sendNoticeError: false,

        events: [],
        eventsPage: 1,
        eventsPerPage: 20,
        eventsHasMore: false,
        eventsLoading: true,

        checklist: [],
        checklistLoading: true,

        paramRows: [],
        pipelineRows: [],
        pipelineCustomer: null,

        testSending: false,
        testResult: '',
        testResultError: false,

        payloadCustomer: null,
        payloadText: '',
        payloadLoading: false,
        payloadError: false,
        payloadFallback: false,

        _labels: {},
        _paramLabels: {},
        _stepLabels: {},
        _pipelineLabels: {},

        init: function () {
          var self = this;
          var maps = readLabelMaps();
          this._labels = maps.labels;
          this._paramLabels = maps.params;
          this._stepLabels = maps.steps;
          this._pipelineLabels = maps.pipelineFields;
          this.uiLang = currentLang();
          this.isPreview = !!(
            window.AdminData &&
            typeof window.AdminData.isPreview === 'function' &&
            window.AdminData.isPreview()
          );
          this.loadAll();
          if (window.MutationObserver && document.documentElement) {
            langObserver = new MutationObserver(function () {
              var next = currentLang();
              if (next !== self.uiLang) {
                self.uiLang = next;
                self.relabelAll();
              }
            });
            langObserver.observe(document.documentElement, {
              attributes: true,
              attributeFilter: ['lang']
            });
          }
        },

        label: function (key) {
          return pick(this._labels[key] || FALLBACK_LABELS[key], this.uiLang) || key;
        },

        fmtInt: function (value) { return fmtInt(value, this.uiLang); },
        fmtDateTime: function (value) { return fmtDateTime(value, this.uiLang); },
        fmtDate: function (value) { return fmtDate(value, this.uiLang); },

        refreshIcons: function () {
          if (window.lucide && typeof window.lucide.createIcons === 'function') {
            window.lucide.createIcons();
          }
        },

        setTab: function (tab) {
          this.activeTab = tab;
          var self = this;
          this.$nextTick(function () { self.refreshIcons(); });
        },

        callFb: function (method, args) {
          return Promise.resolve()
            .then(function () {
              var fn = window.AdminData && window.AdminData[method];
              if (typeof fn !== 'function') return { ok: false, status: 0, data: null };
              return fn.apply(window.AdminData, args || []);
            })
            .catch(function () {
              return { ok: false, status: 0, data: null };
            });
        },

        handleAuth: function (status) {
          if (this.isPreview) return false;
          if (status === 401) {
            window.location.replace('/admin/login.html');
            return true;
          }
          if (status === 403) {
            window.location.replace('/admin/settings.html?required=1');
            return true;
          }
          return false;
        },

        unwrap: function (res) {
          if (res && res.ok && res.data && res.data.ok !== false) return res.data;
          if (res) this.handleAuth(res.status);
          return null;
        },

        relabelAll: function () {
          var self = this;
          this.buildParams();
          this.buildPipeline();
          this.buildChecklist();
          this.$nextTick(function () { self.refreshIcons(); });
        },

        tokenIsSet: function () {
          if (this.overview && typeof this.overview.token_set === 'boolean') {
            return this.overview.token_set;
          }
          return !!(this.settings && this.settings.token_set);
        },

        effectiveMode: function () {
          if (this.settings && this.settings.mode) return this.settings.mode;
          if (this.overview && this.overview.mode) return this.overview.mode;
          return (this.form && this.form.mode) || 'off';
        },

        modeLabel: function (mode) {
          var key = mode === 'auto' ? 'modeAuto' : mode === 'manual' ? 'modeManual' : 'modeOff';
          return this.label(key) || safeText(mode);
        },

        isAutoMode: function () {
          return this.effectiveMode() === 'auto';
        },

        countFor: function (key) {
          var counts = (this.overview && this.overview.counts) || {};
          return fmtInt(counts[key], this.uiLang);
        },

        lastEvent: function () {
          return (this.overview && this.overview.last_event) || null;
        },

        loadOverview: function () {
          var self = this;
          var seq = ++overviewSeq;
          this.overviewLoading = true;
          return this.callFb('fbOverview', []).then(function (res) {
            if (seq !== overviewSeq) return true;
            var data = self.unwrap(res);
            if (data) {
              self.overview = data;
              return true;
            }
            self.error = true;
            return false;
          }).catch(function () {
            if (seq === overviewSeq) self.error = true;
            return false;
          }).finally(function () {
            if (seq === overviewSeq) {
              self.overviewLoading = false;
              self.$nextTick(function () { self.refreshIcons(); });
            }
          });
        },

        loadSettings: function () {
          var self = this;
          var seq = ++settingsSeq;
          return this.callFb('fbSettings', []).then(function (res) {
            if (seq !== settingsSeq) return true;
            var data = self.unwrap(res);
            if (data) {
              self.settings = {
                pixel_id: safeText(data.pixel_id),
                mode: safeText(data.mode) || 'off',
                test_event_code: safeText(data.test_event_code),
                token_set: !!data.token_set
              };
              self.form = {
                pixel_id: self.settings.pixel_id,
                test_event_code: self.settings.test_event_code,
                mode: self.settings.mode
              };
              if (seq === settingsSeq) self.buildChecklist();
              return true;
            }
            self.error = true;
            return false;
          }).catch(function () {
            if (seq === settingsSeq) self.error = true;
            return false;
          });
        },

        loadCustomers: function (page) {
          var self = this;
          var seq = ++customersSeq;
          var target = Math.max(1, num(page) || this.customersPage || 1);
          this.customersLoading = true;
          return this.callFb('fbCustomers', [{ page: target, perPage: this.customersPerPage }])
            .then(function (res) {
              if (seq !== customersSeq) return true;
              var data = self.unwrap(res);
              if (data) {
                self.customers = Array.isArray(data.items) ? data.items : [];
                self.customersHasMore = !!data.hasMore;
                if (data.page) self.customersPage = num(data.page) || target;
                else self.customersPage = target;
                if (data.perPage) self.customersPerPage = num(data.perPage) || self.customersPerPage;
                self.selectedIds = self.selectedIds.filter(function (id) {
                  return self.customers.some(function (c) { return c.booking_id === id; });
                });
                self.buildParams();
                self.buildPipeline();
                return true;
              }
              self.error = true;
              return false;
            })
            .catch(function () {
              if (seq === customersSeq) self.error = true;
              return false;
            })
            .finally(function () {
              if (seq === customersSeq) {
                self.customersLoading = false;
                self.$nextTick(function () { self.refreshIcons(); });
              }
            });
        },

        loadEvents: function (page) {
          var self = this;
          var seq = ++eventsSeq;
          var target = Math.max(1, num(page) || this.eventsPage || 1);
          this.eventsLoading = true;
          return this.callFb('fbEvents', [{ page: target, perPage: this.eventsPerPage }])
            .then(function (res) {
              if (seq !== eventsSeq) return true;
              var data = self.unwrap(res);
              if (data) {
                self.events = Array.isArray(data.items) ? data.items : [];
                self.eventsHasMore = !!data.hasMore;
                if (data.page) self.eventsPage = num(data.page) || target;
                else self.eventsPage = target;
                if (data.perPage) self.eventsPerPage = num(data.perPage) || self.eventsPerPage;
                return true;
              }
              self.error = true;
              return false;
            })
            .catch(function () {
              if (seq === eventsSeq) self.error = true;
              return false;
            })
            .finally(function () {
              if (seq === eventsSeq) {
                self.eventsLoading = false;
                self.$nextTick(function () { self.refreshIcons(); });
              }
            });
        },

        loadChecklist: function () {
          var self = this;
          var seq = ++checklistSeq;
          this.checklistLoading = true;
          return this.callFb('fbChecklist', []).then(function (res) {
            if (seq !== checklistSeq) return true;
            var data = self.unwrap(res);
            if (data) {
              self._checklistData = Array.isArray(data.steps) ? data.steps : [];
              self.buildChecklist();
              return true;
            }
            self.error = true;
            return false;
          }).catch(function () {
            if (seq === checklistSeq) self.error = true;
            return false;
          }).finally(function () {
            if (seq === checklistSeq) {
              self.checklistLoading = false;
              self.$nextTick(function () { self.refreshIcons(); });
            }
          });
        },

        buildChecklist: function () {
          var raw = Array.isArray(this._checklistData) ? this._checklistData : [];
          var byId = {};
          raw.forEach(function (step) {
            if (step && step.id) byId[step.id] = step;
          });
          var self = this;
          this.checklist = CHECKLIST_ORDER.map(function (id) {
            var step = byId[id] || {};
            return {
              id: id,
              done: !!step.done,
              note: safeText(step.note),
              title: pick(self._stepLabels[id], self.uiLang) || id
            };
          });
        },

        buildParams: function () {
          var consented = (this.customers || []).filter(function (c) {
            return !!(c && c.marketing_consent);
          });
          var total = consented.length;
          function valueFor(id, c) {
            switch (id) {
              case 'em': return c.email;
              case 'ph': return c.phone;
              case 'fn': return firstName(c.name);
              case 'ln': return lastName(c.name);
              case 'ct': return c.city;
              case 'st': return c.state;
              case 'zp': return c.zip;
              case 'country': return c.country;
              case 'external_id': return c.tracking_code || c.booking_id;
              default: return null;
            }
          }
          var self = this;
          this.paramRows = PARAM_DEFS.map(function (id) {
            var count = 0;
            consented.forEach(function (c) {
              if (hasValue(valueFor(id, c))) count++;
            });
            var serverSide = !!SERVER_SIDE_PARAMS[id];
            var pct = serverSide || total === 0 ? 0 : count / total;
            return {
              id: id,
              description: pick(self._paramLabels[id], self.uiLang) || id,
              collected: serverSide ? true : count > 0,
              serverSide: serverSide,
              pct: pct,
              pct100: Math.round(pct * 100),
              pctText: serverSide ? self.label('serverSide') : fmtPct(pct, self.uiLang)
            };
          });
        },

        pickSampleCustomer: function () {
          var rows = this.customers || [];
          if (!rows.length) return null;
          function score(c) {
            var fields = [c.email, c.phone, c.name, c.city, c.state, c.zip, c.country];
            var n = 0;
            fields.forEach(function (f) { if (hasValue(f)) n++; });
            if (c.marketing_consent) n += 10;
            return n;
          }
          var best = null;
          var bestScore = -1;
          rows.forEach(function (c) {
            var s = score(c);
            if (s > bestScore) { bestScore = s; best = c; }
          });
          return best;
        },

        buildPipeline: function () {
          var sample = this.pickSampleCustomer();
          this.pipelineCustomer = sample;
          if (!sample) {
            this.pipelineRows = [];
            return;
          }
          var defs = [
            {
              id: 'email',
              raw: sample.email,
              cleaned: cleanEmail(sample.email)
            },
            {
              id: 'phone',
              raw: sample.phone,
              cleaned: cleanPhone(sample.phone)
            },
            {
              id: 'name',
              raw: sample.name,
              cleaned: cleanName(sample.name)
            },
            {
              id: 'city',
              raw: sample.city,
              cleaned: cleanCity(sample.city)
            },
            {
              id: 'state',
              raw: sample.state,
              cleaned: cleanState(sample.state)
            },
            {
              id: 'zip',
              raw: sample.zip,
              cleaned: cleanZip(sample.zip)
            },
            {
              id: 'country',
              raw: sample.country,
              cleaned: cleanCountry(sample.country)
            }
          ];
          var self = this;
          this.pipelineRows = defs.map(function (def) {
            return {
              id: def.id,
              label: pick(self._pipelineLabels[def.id], self.uiLang) || def.id,
              raw: hasValue(def.raw) ? safeText(def.raw) : '—',
              cleaned: def.cleaned ? def.cleaned : '—',
              hashed: def.cleaned ? hash16(def.cleaned) + '...' : '—'
            };
          });
        },

        loadAll: function () {
          var self = this;
          this.loading = true;
          this.error = false;
          this.customersPage = 1;
          this.eventsPage = 1;
          this.selectedIds = [];
          return Promise.all([
            this.loadOverview(),
            this.loadSettings(),
            this.loadCustomers(1),
            this.loadEvents(1),
            this.loadChecklist()
          ]).then(function (results) {
            var failed = results.some(function (r) { return r === false; });
            self.error = failed;
            self.loading = false;
            self.$nextTick(function () { self.refreshIcons(); });
          }).catch(function () {
            self.error = true;
            self.loading = false;
          });
        },

        refreshAfterSend: function () {
          var self = this;
          return Promise.all([
            this.loadOverview(),
            this.loadChecklist(),
            this.loadCustomers(this.customersPage),
            this.loadEvents(this.eventsPage)
          ]).then(function () {
            self.$nextTick(function () { self.refreshIcons(); });
          });
        },

        changeCustomersPage: function (delta) {
          var next = this.customersPage + delta;
          if (next < 1) return;
          if (delta > 0 && !this.customersHasMore) return;
          this.loadCustomers(next);
        },

        changeEventsPage: function (delta) {
          var next = this.eventsPage + delta;
          if (next < 1) return;
          if (delta > 0 && !this.eventsHasMore) return;
          this.loadEvents(next);
        },

        blockedReasonKey: function (customer) {
          if (!customer || !customer.marketing_consent) return 'reasonNoConsent';
          if (this.overview && !safeText(this.overview.pixel_id).trim()) return 'reasonNoPixel';
          if (this.overview && this.overview.token_set === false) return 'reasonNoToken';
          if (customer.too_old) return 'reasonTooOld';
          if (customer.fb_status === 'sent') return 'reasonSent';
          return '';
        },

        blockedReason: function (customer) {
          var key = this.blockedReasonKey(customer);
          return key ? this.label(key) : '';
        },

        canSend: function (customer) {
          return this.blockedReasonKey(customer) === '';
        },

        canPreview: function (customer) {
          return !!(customer && customer.marketing_consent);
        },

        isSelected: function (id) {
          return this.selectedIds.indexOf(id) !== -1;
        },

        toggleSelect: function (id) {
          var index = this.selectedIds.indexOf(id);
          if (index === -1) this.selectedIds.push(id);
          else this.selectedIds.splice(index, 1);
        },

        selectedCount: function () {
          return this.selectedIds.length;
        },

        isSending: function (id) {
          return this.sendingIds.indexOf(id) !== -1;
        },

        contactText: function (customer) {
          if (!customer) return '—';
          var parts = [customer.email, customer.phone].filter(function (p) {
            return hasValue(p);
          });
          return parts.length ? parts.join(' · ') : '—';
        },

        addressText: function (customer) {
          if (!customer) return '—';
          var parts = [customer.city, customer.state, customer.zip, customer.country]
            .filter(function (p) { return hasValue(p); });
          return parts.length ? parts.join(', ') : '—';
        },

        qualityText: function (customer) {
          if (!customer || customer.data_quality == null || customer.data_quality === '') return '—';
          var n = num(customer.data_quality);
          if (n > 0 && n < 1) return fmtPct(n, this.uiLang);
          return fmtInt(n, this.uiLang);
        },

        qualityPct: function (customer) {
          if (!customer || customer.data_quality == null || customer.data_quality === '') return 0;
          var n = num(customer.data_quality);
          if (n > 0 && n < 1) n = n * 100;
          if (n < 0) n = 0;
          if (n > 100) n = 100;
          return Math.round(n);
        },

        fbStatusLabel: function (status) {
          var key = safeText(status);
          var map = {
            sent: 'statusSent',
            failed: 'statusFailed',
            skipped: 'statusSkipped',
            not_sent: 'statusNotSent',
            simulated: 'statusSimulated',
            preview: 'statusSimulated'
          };
          return map[key] ? this.label(map[key]) : (key || '—');
        },

        fbStatusBadge: function (status) {
          switch (safeText(status)) {
            case 'sent': return 'badge-success';
            case 'failed': return 'badge-error';
            case 'skipped': return 'badge-warning';
            case 'simulated':
            case 'preview': return 'badge-info';
            default: return 'badge-ghost';
          }
        },

        sourceLabel: function (source) {
          var key = safeText(source);
          var map = {
            server: 'sourceServer',
            browser: 'sourceBrowser',
            simulated: 'sourceSimulated'
          };
          return map[key] ? this.label(map[key]) : (key || '—');
        },

        shortId: function (id) {
          var text = safeText(id);
          if (!text) return '—';
          return text.length > 16 ? text.slice(0, 12) + '…' : text;
        },

        eventResponseText: function (event) {
          if (!event) return '—';
          var parts = [];
          var response = event.response;
          if (response && typeof response === 'object') {
            if (response.events_received != null) {
              parts.push(this.label('eventsReceived') + ': ' + response.events_received);
            }
            if (response.fbtrace_id != null && response.fbtrace_id !== '') {
              parts.push(this.label('fbtraceId') + ': ' + response.fbtrace_id);
            }
          } else if (typeof response === 'string' && response.trim()) {
            parts.push(response.trim());
          }
          if (event.error) parts.push(safeText(event.error));
          return parts.length ? parts.join(' · ') : '—';
        },

        confirmSendMessage: function (kind) {
          if (kind === 'bulk') return this.label('confirmBulk');
          if (kind === 'retry') return this.label('confirmRetry');
          return this.label('confirmSend');
        },

        doSend: function (ids, kind) {
          var self = this;
          var list = (ids || []).filter(function (id) { return id != null && id !== ''; });
          if (!list.length) return Promise.resolve();
          if (!this.isPreview) {
            var message = this.confirmSendMessage(kind);
            if (!window.confirm(message)) return Promise.resolve();
          }
          list.forEach(function (id) {
            if (self.sendingIds.indexOf(id) === -1) self.sendingIds.push(id);
          });
          this.sendNotice = '';
          return this.callFb('fbSend', [list]).then(function (res) {
            var redirected = res ? self.handleAuth(res.status) : false;
            if (redirected) return;
            var data = res && res.data ? res.data : null;
            var results = data && Array.isArray(data.results) ? data.results : null;
            if (!res || !res.ok || !data || data.ok === false) {
              var errText = data && data.error ? safeText(data.error) : '';
              self.sendNotice = errText
                ? self.label('sendFailed') + ' ' + errText
                : self.label('sendFailed');
              self.sendNoticeError = true;
              return;
            }
            if (results && results.length) {
              var bad = results.filter(function (r) {
                return r && r.status !== 'sent' && r.status !== 'simulated' && r.status !== 'preview';
              });
              var simulated = results.some(function (r) {
                return r && (r.status === 'simulated' || r.status === 'preview');
              });
              if (bad.length) {
                var detail = bad.map(function (r) {
                  return safeText(r.booking_id) + ': ' + safeText(r.error || r.status || '');
                }).join('; ');
                self.sendNotice = self.label('sendFailed') + (detail ? ' ' + detail : '');
                self.sendNoticeError = true;
              } else {
                self.sendNotice = simulated
                  ? self.label('sendSimulated')
                  : self.label('sendSuccess');
                if (list.length > 1) {
                  self.sendNotice = fmtInt(list.length, self.uiLang) + ' · ' + self.sendNotice;
                }
                self.sendNoticeError = false;
              }
            } else {
              self.sendNotice = self.label('sendSuccess');
              self.sendNoticeError = false;
            }
            self.selectedIds = self.selectedIds.filter(function (id) {
              return list.indexOf(id) === -1;
            });
            return self.refreshAfterSend();
          }).catch(function () {
            self.sendNotice = self.label('sendFailed');
            self.sendNoticeError = true;
          }).finally(function () {
            self.sendingIds = self.sendingIds.filter(function (id) {
              return list.indexOf(id) === -1;
            });
            self.$nextTick(function () { self.refreshIcons(); });
          });
        },

        sendCustomer: function (customer) {
          if (!customer || !this.canSend(customer)) return;
          return this.doSend([customer.booking_id], 'single');
        },

        sendSelected: function () {
          if (!this.selectedIds.length) return;
          return this.doSend(this.selectedIds.slice(), 'bulk');
        },

        retryEvent: function (event) {
          if (!event || event.booking_id == null || event.booking_id === '') return;
          return this.doSend([event.booking_id], 'retry');
        },

        applySettingsData: function (data, newMode) {
          var merged = {
            pixel_id: data && data.pixel_id != null ? safeText(data.pixel_id) : safeText(this.form.pixel_id),
            mode: data && data.mode ? safeText(data.mode) : (newMode || safeText(this.form.mode) || 'off'),
            test_event_code: data && data.test_event_code != null
              ? safeText(data.test_event_code)
              : safeText(this.form.test_event_code),
            token_set: data && typeof data.token_set === 'boolean'
              ? data.token_set
              : !!this.settings.token_set
          };
          this.settings = merged;
          this.form = {
            pixel_id: merged.pixel_id,
            test_event_code: merged.test_event_code,
            mode: merged.mode
          };
          if (this.overview) {
            var copy = Object.assign({}, this.overview);
            copy.mode = merged.mode;
            if (data && data.pixel_id != null) copy.pixel_id = merged.pixel_id;
            if (typeof (data && data.token_set) === 'boolean') copy.token_set = merged.token_set;
            this.overview = copy;
          }
          return merged;
        },

        onModeSwitch: function (checked) {
          this.setMode(checked ? 'auto' : 'manual');
        },

        setMode: function (newMode) {
          var self = this;
          if (this.modeSaving) return Promise.resolve();
          if (this.effectiveMode() === newMode) return Promise.resolve();
          this.modeSaving = true;
          this.sendNotice = '';
          var payload = {
            pixel_id: safeText(this.form.pixel_id || this.settings.pixel_id).trim(),
            mode: newMode,
            test_event_code: safeText(this.form.test_event_code || this.settings.test_event_code)
          };
          return this.callFb('fbSaveSettings', [payload]).then(function (res) {
            if (res && res.ok && res.data && res.data.ok !== false) {
              self.applySettingsData(res.data, newMode);
              self.sendNotice = self.label('modeSaved');
              self.sendNoticeError = false;
              self.loadOverview();
              self.loadChecklist();
              return;
            }
            if (res) self.handleAuth(res.status);
            self.sendNotice = self.label('modeError');
            self.sendNoticeError = true;
          }).catch(function () {
            self.sendNotice = self.label('modeError');
            self.sendNoticeError = true;
          }).finally(function () {
            self.modeSaving = false;
            self.$nextTick(function () { self.refreshIcons(); });
          });
        },

        saveSettings: function () {
          var self = this;
          if (this.savingSettings) return;
          this.savingSettings = true;
          this.settingsMessage = '';
          this.settingsMessageError = false;
          var payload = {
            pixel_id: safeText(this.form.pixel_id).trim(),
            mode: safeText(this.form.mode) || 'off',
            test_event_code: safeText(this.form.test_event_code).trim()
          };
          return this.callFb('fbSaveSettings', [payload]).then(function (res) {
            if (res && res.ok && res.data && res.data.ok !== false) {
              self.applySettingsData(res.data, payload.mode);
              self.settingsMessage = self.label('settingsSaved');
              self.settingsMessageError = false;
              self.loadOverview();
              self.loadChecklist();
              return;
            }
            if (res) self.handleAuth(res.status);
            self.settingsMessage = self.label('settingsError');
            self.settingsMessageError = true;
          }).catch(function () {
            self.settingsMessage = self.label('settingsError');
            self.settingsMessageError = true;
          }).finally(function () {
            self.savingSettings = false;
            self.$nextTick(function () { self.refreshIcons(); });
          });
        },

        sendTestEvent: function () {
          var self = this;
          if (this.testSending) return;
          this.testSending = true;
          this.testResult = '';
          this.testResultError = false;
          return this.callFb('fbTest', []).then(function (res) {
            var data = res && res.data ? res.data : null;
            if (res && res.ok && data && data.ok !== false) {
              var parts = [self.label('testSuccess')];
              if (data.events_received != null) {
                parts.push(self.label('eventsReceived') + ': ' + data.events_received);
              }
              if (data.fbtrace_id != null && data.fbtrace_id !== '') {
                parts.push(self.label('fbtraceId') + ': ' + data.fbtrace_id);
              }
              self.testResult = parts.join(' · ');
              self.testResultError = false;
              self.loadChecklist();
              self.loadOverview();
              return;
            }
            if (res) self.handleAuth(res.status);
            var errText = data && data.error ? safeText(data.error) : '';
            self.testResult = self.label('testError') + (errText ? ' ' + errText : '');
            self.testResultError = true;
          }).catch(function () {
            self.testResult = self.label('testError');
            self.testResultError = true;
          }).finally(function () {
            self.testSending = false;
            self.$nextTick(function () { self.refreshIcons(); });
          });
        },

        fallbackPayload: function (customer) {
          if (!customer) return {};
          return {
            event_name: 'Lead',
            booking_id: customer.booking_id,
            tracking_code: customer.tracking_code || null,
            user_data: {
              em: customer.email || null,
              ph: customer.phone || null,
              fn: firstName(customer.name) || null,
              ln: lastName(customer.name) || null,
              ct: customer.city || null,
              st: customer.state || null,
              zp: customer.zip || null,
              country: customer.country || null,
              external_id: customer.tracking_code || customer.booking_id || null
            }
          };
        },

        openPayload: function (customer) {
          var self = this;
          if (!customer) return;
          this.payloadCustomer = customer;
          this.payloadText = '';
          this.payloadLoading = true;
          this.payloadError = false;
          this.payloadFallback = false;
          this.$nextTick(function () {
            var dialog = self.$refs && self.$refs.payloadDialog;
            if (dialog && typeof dialog.showModal === 'function' && !dialog.open) {
              try { dialog.showModal(); } catch (e) { /* content still renders */ }
            }
          });
          return this.callFb('fbSend', [[customer.booking_id], { dryRun: true }])
            .then(function (res) {
              var data = res && res.data ? res.data : null;
              var results = data && Array.isArray(data.results) ? data.results : null;
              var first = results && results.length ? results[0] : null;
              var payload = first ? first.payload : null;
              if (payload != null) {
                self.payloadText = typeof payload === 'string'
                  ? payload
                  : JSON.stringify(payload, null, 2);
                self.payloadFallback = false;
                self.payloadError = false;
              } else {
                if (res) self.handleAuth(res.status);
                self.payloadText = JSON.stringify(self.fallbackPayload(customer), null, 2);
                self.payloadFallback = true;
                self.payloadError = !(res && res.ok && data && data.ok !== false);
              }
            })
            .catch(function () {
              self.payloadText = JSON.stringify(self.fallbackPayload(customer), null, 2);
              self.payloadFallback = true;
              self.payloadError = true;
            })
            .finally(function () {
              self.payloadLoading = false;
              self.$nextTick(function () { self.refreshIcons(); });
            });
        },

        closePayload: function () {
          var dialog = this.$refs && this.$refs.payloadDialog;
          if (dialog && dialog.open && typeof dialog.close === 'function') dialog.close();
        },

        resetPayload: function () {
          this.payloadCustomer = null;
          this.payloadText = '';
          this.payloadLoading = false;
          this.payloadError = false;
          this.payloadFallback = false;
        }
      };
    });
  });
})();
