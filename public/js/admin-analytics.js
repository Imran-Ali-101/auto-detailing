/* Admin analytics page (stage 2 UI).
 *
 * All data flows through window.AdminData (preview store in preview mode,
 * /api/admin/analytics/* in live mode). This file never calls /api/admin/*
 * directly. Labels come from hidden spans rendered from data/site.js
 * (pages.admin.analytics), so there is no second copy of the copy here.
 */
(function () {
  'use strict';

  var charts = {};
  var mapInstance = null;
  var markersLayer = null;
  var loadSeq = 0;
  var visitorsSeq = 0;
  var langObserver = null;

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

  function fmtSignedPct(value, lang) {
    var n = num(value);
    var text = fmtPct(n, lang);
    return n > 0 ? '+' + text : text;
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

  function fmtDayTick(value, lang) {
    var text = safeText(value);
    var match = text.match(/^(\d{4})-(\d{2})-(\d{2})/);
    if (!match) return text;
    var date = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3]), 12));
    try {
      return new Intl.DateTimeFormat(locale(lang), {
        month: 'short',
        day: 'numeric',
        timeZone: 'UTC'
      }).format(date);
    } catch (e) {
      return text;
    }
  }

  function fmtHour(hour) {
    var h = num(hour) % 24;
    return (h < 10 ? '0' : '') + h;
  }

  function currentLang() {
    var value = ((document.documentElement && document.documentElement.lang) || '').toLowerCase();
    return value === 'es' ? 'es' : 'en';
  }

  function escapeHtml(value) {
    return safeText(value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function csvCell(value) {
    var text = value == null ? '' : String(value);
    if (/[",\n\r]/.test(text)) {
      return '"' + text.replace(/"/g, '""') + '"';
    }
    return text;
  }

  function themeColor(varName, fallback) {
    try {
      var raw = window.getComputedStyle(document.documentElement).getPropertyValue(varName);
      var channels = safeText(raw).trim();
      if (channels) return 'oklch(' + channels + ' / 1)';
    } catch (e) { /* fall through to the hex fallback */ }
    return fallback;
  }

  function themeAlpha(varName, alpha, fallback) {
    try {
      var raw = window.getComputedStyle(document.documentElement).getPropertyValue(varName);
      var channels = safeText(raw).trim();
      if (channels) return 'oklch(' + channels + ' / ' + alpha + ')';
    } catch (e) { /* fall through to the hex fallback */ }
    return fallback;
  }

  function readLabelMaps() {
    var labels = {};
    var steps = {};
    var events = {};
    var devices = {};
    var days = [];
    document.querySelectorAll('[data-analytics-label]').forEach(function (el) {
      var key = el.getAttribute('data-analytics-label') || '';
      if (!key) return;
      labels[key] = {
        en: el.getAttribute('data-en') || '',
        es: el.getAttribute('data-es') || el.getAttribute('data-en') || ''
      };
    });
    document.querySelectorAll('[data-funnel-step]').forEach(function (el) {
      var id = el.getAttribute('data-funnel-step') || '';
      if (!id) return;
      steps[id] = {
        en: el.getAttribute('data-en') || id,
        es: el.getAttribute('data-es') || el.getAttribute('data-en') || id
      };
    });
    document.querySelectorAll('[data-event-label]').forEach(function (el) {
      var id = el.getAttribute('data-event-label') || '';
      if (!id) return;
      events[id] = {
        en: el.getAttribute('data-en') || id,
        es: el.getAttribute('data-es') || el.getAttribute('data-en') || id
      };
    });
    document.querySelectorAll('[data-device-value]').forEach(function (el) {
      var id = el.getAttribute('data-device-value') || '';
      if (!id) return;
      devices[id] = {
        en: el.getAttribute('data-en') || id,
        es: el.getAttribute('data-es') || el.getAttribute('data-en') || id
      };
    });
    document.querySelectorAll('[data-dow-index]').forEach(function (el) {
      var index = Number(el.getAttribute('data-dow-index'));
      if (!isFinite(index)) return;
      days[index] = {
        en: el.getAttribute('data-en') || '',
        es: el.getAttribute('data-es') || el.getAttribute('data-en') || ''
      };
    });
    return { labels: labels, steps: steps, events: events, devices: devices, days: days };
  }

  function pick(entry, lang) {
    if (!entry) return '';
    return lang === 'es' ? (entry.es || entry.en || '') : (entry.en || entry.es || '');
  }

  function isoDay(date) {
    var month = date.getMonth() + 1;
    var day = date.getDate();
    return date.getFullYear() + '-' + (month < 10 ? '0' : '') + month + '-' + (day < 10 ? '0' : '') + day;
  }

  document.addEventListener('alpine:init', function () {
    if (!window.Alpine || typeof window.Alpine.data !== 'function') return;

    window.Alpine.data('analyticsPage', function () {
      return {
        uiLang: 'en',
        isPreview: false,
        loading: true,
        visitorsLoading: false,
        visitorLoading: false,
        error: false,
        rangeError: false,
        isEmpty: false,
        filters: { range: '30d', start: '', end: '' },
        hours: Array.from({ length: 24 }, function (_, i) { return i; }),
        summary: null,
        statTiles: [],
        timeseries: [],
        geo: [],
        sources: [],
        pages: [],
        devices: [],
        browserRows: [],
        osRows: [],
        funnelSteps: [],
        funnelDropoff: [],
        heatmapRows: [],
        visitors: [],
        visitorsPage: 1,
        visitorsPerPage: 20,
        visitorsHasMore: false,
        selectedVisitor: null,
        visitorDetail: null,
        visitorEvents: [],
        visitorError: false,
        _labels: {},
        _stepLabels: {},
        _eventLabels: {},
        _deviceLabels: {},
        _dowLabels: [],

        init: function () {
          var self = this;
          var maps = readLabelMaps();
          this._labels = maps.labels;
          this._stepLabels = maps.steps;
          this._eventLabels = maps.events;
          this._deviceLabels = maps.devices;
          this._dowLabels = maps.days;
          this.uiLang = currentLang();
          this.isPreview = !!(
            window.AdminData &&
            typeof window.AdminData.isPreview === 'function' &&
            window.AdminData.isPreview()
          );
          var today = new Date();
          var weekAgo = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 6);
          this.filters.start = isoDay(weekAgo);
          this.filters.end = isoDay(today);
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
          return pick(this._labels[key], this.uiLang) || key;
        },

        fmtInt: function (value) { return fmtInt(value, this.uiLang); },
        fmtPct: function (value) { return fmtPct(value, this.uiLang); },
        fmtDateTime: function (value) { return fmtDateTime(value, this.uiLang); },
        fmtHour: function (value) { return fmtHour(value); },

        deviceLabel: function (id) {
          var key = safeText(id);
          return pick(this._deviceLabels[key], this.uiLang) || key || '—';
        },

        eventLabel: function (id) {
          var key = safeText(id);
          return pick(this._eventLabels[key], this.uiLang) || key;
        },

        stepLabel: function (id) {
          var key = safeText(id);
          return pick(this._stepLabels[key], this.uiLang) || key;
        },

        locationText: function (row) {
          if (!row) return '—';
          var parts = [row.city, row.region, row.country].filter(function (part) {
            return !!safeText(part).trim();
          });
          return parts.length ? parts.join(', ') : '—';
        },

        bookedLabel: function (booked) {
          return this.label(booked ? 'tblBooked' : 'tblNotBooked');
        },

        shortId: function (id) {
          var text = safeText(id);
          return text.length > 13 ? text.slice(0, 8) + '…' : text;
        },

        extraEntries: function (extra) {
          if (!extra || typeof extra !== 'object' || Array.isArray(extra)) return [];
          return Object.keys(extra).map(function (key) {
            var value = extra[key];
            return {
              key: key,
              value: value && typeof value === 'object' ? JSON.stringify(value) : safeText(value)
            };
          }).filter(function (entry) { return entry.value !== ''; });
        },

        detailVisitor: function () {
          return this.visitorDetail || this.selectedVisitor || {};
        },

        refreshIcons: function () {
          if (window.lucide && typeof window.lucide.createIcons === 'function') {
            window.lucide.createIcons();
          }
        },

        callAnalytics: function (method, args) {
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

        buildFilters: function (page) {
          var custom = this.filters.range === 'custom';
          return {
            range: this.filters.range,
            start: custom ? this.filters.start : '',
            end: custom ? this.filters.end : '',
            page: page || 1,
            perPage: this.visitorsPerPage
          };
        },

        relabelAll: function () {
          var self = this;
          this.buildStats();
          this.buildFunnel();
          this.buildHeatmap();
          this.$nextTick(function () {
            self.renderCharts();
            self.renderMap();
            self.refreshIcons();
          });
        },

        buildStats: function () {
          var totals = (this.summary && this.summary.totals) || {};
          var change = (this.summary && this.summary.change) || {};
          var defs = [
            { key: 'visits', labelKey: 'statsVisits', percent: false },
            { key: 'visitors', labelKey: 'statsVisitors', percent: false },
            { key: 'sessions', labelKey: 'statsSessions', percent: false },
            { key: 'bookings', labelKey: 'statsBookings', percent: false },
            { key: 'conversion', labelKey: 'statsConversion', percent: true }
          ];
          var self = this;
          this.statTiles = defs.map(function (def) {
            var changeValue = num(change[def.key]);
            return {
              key: def.key,
              label: self.label(def.labelKey),
              value: def.percent ? fmtPct(totals[def.key], self.uiLang) : fmtInt(totals[def.key], self.uiLang),
              changeText: fmtSignedPct(changeValue, self.uiLang),
              direction: changeValue > 0 ? 'up' : changeValue < 0 ? 'down' : 'flat'
            };
          });
        },

        buildBrowserOs: function () {
          function aggregate(rows, field) {
            var map = {};
            rows.forEach(function (row) {
              var key = safeText(row[field]).trim();
              if (!map[key]) map[key] = { name: key || '—', visits: 0, uniques: 0 };
              map[key].visits += num(row.visits);
              map[key].uniques += num(row.uniques);
            });
            return Object.keys(map)
              .map(function (key) { return map[key]; })
              .sort(function (a, b) { return b.visits - a.visits || a.name.localeCompare(b.name); });
          }
          this.browserRows = aggregate(this.devices, 'browser');
          this.osRows = aggregate(this.devices, 'os');
        },

        buildFunnel: function () {
          var data = this._funnelData || { steps: [], dropoff: [] };
          var counts = {};
          (data.steps || []).forEach(function (step) {
            if (step && step.id) counts[step.id] = num(step.count);
          });
          var order = ['visit', 'quote_started', 'quote_result', 'booking_opened', 'booking_submitted', 'confirmed', 'completed'];
          var max = 0;
          order.forEach(function (id) { if (counts[id] > max) max = counts[id]; });
          var self = this;
          this.funnelSteps = order.map(function (id) {
            var count = num(counts[id]);
            return {
              id: id,
              label: self.stepLabel(id),
              count: count,
              pct: max > 0 ? Math.round((count / max) * 100) : 0
            };
          });
          var rawDropoff = Array.isArray(data.dropoff) ? data.dropoff : [];
          this.funnelDropoff = this.funnelSteps.slice(1).map(function (step, index) {
            var prev = self.funnelSteps[index];
            var match = null;
            rawDropoff.forEach(function (entry) {
              if (entry && entry.from === prev.id && entry.to === step.id) match = entry;
            });
            var rate = match ? num(match.rate) : 0;
            return {
              from: prev.id,
              to: step.id,
              fromLabel: prev.label,
              toLabel: step.label,
              rate: rate,
              rateText: fmtPct(rate, self.uiLang)
            };
          });
        },

        buildHeatmap: function () {
          var bySlot = {};
          var max = 0;
          (this._heatmapItems || []).forEach(function (item) {
            var dow = num(item.dow);
            var hour = num(item.hour);
            var value = num(item.visits);
            if (dow >= 0 && dow <= 6 && hour >= 0 && hour <= 23) {
              bySlot[dow + '-' + hour] = value;
              if (value > max) max = value;
            }
          });
          var self = this;
          this.heatmapRows = [];
          for (var dow = 0; dow <= 6; dow++) {
            var label = pick(self._dowLabels[dow], self.uiLang) || String(dow);
            var cells = [];
            for (var hour = 0; hour <= 23; hour++) {
              var value = num(bySlot[dow + '-' + hour]);
              var alpha = max > 0 ? 0.05 + 0.8 * (value / max) : 0.05;
              var title = label + ' ' + fmtHour(hour) + ':00 — ' + fmtInt(value, self.uiLang);
              cells.push({
                hour: hour,
                value: value,
                text: value > 0 ? fmtInt(value, self.uiLang) : '',
                title: title,
                style:
                  'background-color:oklch(var(--p) / ' + alpha.toFixed(3) + ');' +
                  (alpha > 0.55 ? 'color:oklch(var(--pc));' : ''),
                ariaLabel: title
              });
            }
            this.heatmapRows.push({ dow: dow, label: label, cells: cells });
          }
        },

        setRange: function (range) {
          this.filters.range = range;
          this.rangeError = false;
          if (range !== 'custom') this.loadAll();
        },

        applyCustom: function () {
          var start = safeText(this.filters.start).trim();
          var end = safeText(this.filters.end).trim();
          if (!start || !end || end < start) {
            this.rangeError = true;
            return;
          }
          this.rangeError = false;
          this.loadAll();
        },

        loadAll: function () {
          var self = this;
          var seq = ++loadSeq;
          this.loading = true;
          this.error = false;
          this.rangeError = false;
          this.visitorsPage = 1;
          var filters = this.buildFilters(1);
          var calls = [
            this.callAnalytics('analyticsSummary', [filters]),
            this.callAnalytics('analyticsTimeseries', [filters]),
            this.callAnalytics('analyticsGeo', [filters]),
            this.callAnalytics('analyticsSources', [filters]),
            this.callAnalytics('analyticsPages', [filters]),
            this.callAnalytics('analyticsDevices', [filters]),
            this.callAnalytics('analyticsFunnel', [filters]),
            this.callAnalytics('analyticsHeatmap', [filters]),
            this.callAnalytics('analyticsVisitors', [filters])
          ];
          return Promise.all(calls)
            .then(function (results) {
              if (seq !== loadSeq) return;
              var failed = false;
              results.forEach(function (res) {
                if (!res || !res.ok || !res.data || res.data.ok === false) {
                  failed = true;
                  if (res) self.handleAuth(res.status);
                }
              });
              function dataAt(index) {
                var res = results[index];
                return res && res.ok && res.data ? res.data : null;
              }
              self.summary = dataAt(0);
              self.timeseries = (dataAt(1) && dataAt(1).items) || [];
              self.geo = (dataAt(2) && dataAt(2).items) || [];
              self.sources = (dataAt(3) && dataAt(3).items) || [];
              self.pages = (dataAt(4) && dataAt(4).items) || [];
              self.devices = (dataAt(5) && dataAt(5).items) || [];
              self._funnelData = dataAt(6) || { steps: [], dropoff: [] };
              self._heatmapItems = (dataAt(7) && dataAt(7).items) || [];
              var visitorsData = dataAt(8);
              self.visitors = (visitorsData && visitorsData.items) || [];
              self.visitorsHasMore = !!(visitorsData && visitorsData.hasMore);
              if (visitorsData && visitorsData.page) self.visitorsPage = num(visitorsData.page) || 1;
              self.buildStats();
              self.buildBrowserOs();
              self.buildFunnel();
              self.buildHeatmap();
              self.error = failed;
              self.isEmpty = !!(
                self.summary &&
                self.summary.totals &&
                num(self.summary.totals.visits) === 0
              );
              self.loading = false;
              self.$nextTick(function () {
                self.renderCharts();
                self.renderMap();
                self.refreshIcons();
              });
            })
            .catch(function () {
              if (seq !== loadSeq) return;
              self.error = true;
              self.loading = false;
            });
        },

        loadVisitors: function () {
          var self = this;
          var seq = ++visitorsSeq;
          this.visitorsLoading = true;
          return this.callAnalytics('analyticsVisitors', [this.buildFilters(this.visitorsPage)])
            .then(function (res) {
              if (seq !== visitorsSeq) return;
              if (res && res.ok && res.data && res.data.ok !== false) {
                self.visitors = res.data.items || [];
                self.visitorsHasMore = !!res.data.hasMore;
                if (res.data.page) self.visitorsPage = num(res.data.page) || self.visitorsPage;
                self.error = false;
              } else {
                if (res) self.handleAuth(res.status);
                self.error = true;
              }
            })
            .catch(function () {
              if (seq === visitorsSeq) self.error = true;
            })
            .finally(function () {
              if (seq === visitorsSeq) self.visitorsLoading = false;
            });
        },

        changePage: function (delta) {
          var next = this.visitorsPage + delta;
          if (next < 1) return;
          if (delta > 0 && !this.visitorsHasMore) return;
          this.visitorsPage = next;
          this.loadVisitors();
        },

        openVisitor: function (visitor) {
          var self = this;
          if (!visitor || !visitor.visitor_id) return;
          this.selectedVisitor = visitor;
          this.visitorDetail = null;
          this.visitorEvents = [];
          this.visitorError = false;
          this.visitorLoading = true;
          this.$nextTick(function () {
            var dialog = self.$refs && self.$refs.visitorDialog;
            if (dialog && typeof dialog.showModal === 'function' && !dialog.open) {
              try { dialog.showModal(); } catch (e) { /* content still renders */ }
            }
          });
          return this.callAnalytics('analyticsVisitor', [visitor.visitor_id, this.buildFilters(this.visitorsPage)])
            .then(function (res) {
              if (res && res.ok && res.data && res.data.ok !== false) {
                self.visitorDetail = res.data.visitor || null;
                self.visitorEvents = res.data.events || [];
                if (res.data.visitor) self.selectedVisitor = res.data.visitor;
              } else {
                if (res) self.handleAuth(res.status);
                self.visitorError = true;
              }
            })
            .catch(function () {
              self.visitorError = true;
            })
            .finally(function () {
              self.visitorLoading = false;
              self.$nextTick(function () { self.refreshIcons(); });
            });
        },

        closeVisitor: function () {
          var dialog = this.$refs && this.$refs.visitorDialog;
          if (dialog && dialog.open && typeof dialog.close === 'function') dialog.close();
        },

        resetVisitor: function () {
          this.selectedVisitor = null;
          this.visitorDetail = null;
          this.visitorEvents = [];
          this.visitorError = false;
          this.visitorLoading = false;
        },

        makeChart: function (id, config) {
          if (!window.Chart) return null;
          var canvas = document.getElementById(id);
          if (!canvas) return null;
          if (charts[id]) {
            try { charts[id].destroy(); } catch (e) { /* replace anyway */ }
            delete charts[id];
          }
          charts[id] = new window.Chart(canvas, config);
          return charts[id];
        },

        renderCharts: function () {
          var self = this;
          var primary = themeColor('--p', '#147d8a');
          var secondary = themeColor('--s', '#c98a4b');
          var primaryFill = themeAlpha('--p', 0.18, 'rgba(20,125,138,0.18)');
          var secondaryFill = themeAlpha('--s', 0.18, 'rgba(201,138,75,0.18)');

          this.makeChart('analytics-daily-chart', {
            type: 'line',
            data: {
              labels: this.timeseries.map(function (item) { return item.day; }),
              datasets: [
                {
                  label: self.label('statsVisits'),
                  data: this.timeseries.map(function (item) { return num(item.visits); }),
                  borderColor: primary,
                  backgroundColor: primaryFill,
                  fill: true,
                  tension: 0.3,
                  pointRadius: 0,
                  pointHitRadius: 8,
                  borderWidth: 2
                },
                {
                  label: self.label('statsVisitors'),
                  data: this.timeseries.map(function (item) { return num(item.uniques); }),
                  borderColor: secondary,
                  backgroundColor: secondaryFill,
                  fill: true,
                  tension: 0.3,
                  pointRadius: 0,
                  pointHitRadius: 8,
                  borderWidth: 2
                }
              ]
            },
            options: {
              responsive: true,
              maintainAspectRatio: false,
              interaction: { mode: 'index', intersect: false },
              plugins: {
                legend: { position: 'bottom', labels: { boxWidth: 12, usePointStyle: true } },
                tooltip: {
                  callbacks: {
                    title: function (items) {
                      return items && items[0] ? fmtDayTick(items[0].label, self.uiLang) : '';
                    }
                  }
                }
              },
              scales: {
                x: {
                  ticks: {
                    maxTicksLimit: 8,
                    maxRotation: 0,
                    callback: function (value) {
                      var label = this.getLabelForValue(value);
                      return fmtDayTick(label, self.uiLang);
                    }
                  },
                  grid: { display: false }
                },
                y: {
                  beginAtZero: true,
                  suggestedMax: 1,
                  ticks: { precision: 0 },
                  grid: { color: 'rgba(128,128,128,0.15)' }
                }
              }
            }
          });

          var byDevice = {};
          this.devices.forEach(function (row) {
            var key = safeText(row.device).trim() || 'other';
            byDevice[key] = (byDevice[key] || 0) + num(row.visits);
          });
          var deviceIds = Object.keys(byDevice).sort(function (a, b) {
            return byDevice[b] - byDevice[a];
          });
          var palette = [
            themeColor('--p', '#147d8a'),
            themeColor('--s', '#c98a4b'),
            themeColor('--su', '#2e9e7b'),
            themeColor('--wa', '#d9a03f'),
            themeColor('--er', '#b84a5b')
          ];
          this.makeChart('analytics-devices-chart', {
            type: 'doughnut',
            data: {
              labels: deviceIds.map(function (id) { return self.deviceLabel(id); }),
              datasets: [
                {
                  data: deviceIds.map(function (id) { return byDevice[id]; }),
                  backgroundColor: deviceIds.map(function (_, i) { return palette[i % palette.length]; }),
                  borderWidth: 2,
                  borderColor: themeColor('--b2', '#ffffff')
                }
              ]
            },
            options: {
              responsive: true,
              maintainAspectRatio: false,
              cutout: '62%',
              plugins: {
                legend: { position: 'bottom', labels: { boxWidth: 12, usePointStyle: true } }
              }
            }
          });
        },

        renderMap: function () {
          var mapEl = document.getElementById('analytics-map');
          if (!mapEl || !window.L) return;
          var self = this;
          try {
            if (!mapInstance) {
              mapInstance = window.L.map('analytics-map', { scrollWheelZoom: false });
              window.L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
                maxZoom: 19,
                attribution: '© OpenStreetMap'
              }).addTo(mapInstance);
              markersLayer = window.L.layerGroup().addTo(mapInstance);
            }
            if (markersLayer) markersLayer.clearLayers();
            var points = [];
            this.geo.forEach(function (row) {
              var lat = Number(row.lat);
              var lng = Number(row.lng);
              if (isFinite(lat) && isFinite(lng) && lat >= -90 && lat <= 90 && lng >= -180 && lng <= 180) {
                points.push({ lat: lat, lng: lng, row: row });
              }
            });
            var popupTitle = function (row) {
              var place = self.locationText(row);
              var visits = fmtInt(num(row.visits), self.uiLang);
              return '<strong>' + escapeHtml(place) + '</strong><br>' +
                escapeHtml(self.label('statsVisits')) + ': ' + escapeHtml(visits);
            };
            points.forEach(function (point) {
              var visits = num(point.row.visits);
              var radius = Math.max(7, Math.min(34, 7 + Math.sqrt(visits) * 4));
              window.L.circleMarker([point.lat, point.lng], {
                radius: radius,
                color: themeColor('--p', '#147d8a'),
                weight: 1.5,
                fillColor: themeColor('--p', '#147d8a'),
                fillOpacity: 0.45
              })
                .bindPopup(popupTitle(point.row))
                .addTo(markersLayer);
            });
            if (points.length > 1) {
              mapInstance.fitBounds(
                points.map(function (point) { return [point.lat, point.lng]; }),
                { padding: [24, 24] }
              );
            } else if (points.length === 1) {
              mapInstance.setView([points[0].lat, points[0].lng], 9);
            } else {
              mapInstance.setView([27.95, -82.45], 7);
            }
            if (typeof mapInstance.invalidateSize === 'function') {
              mapInstance.invalidateSize();
              window.setTimeout(function () {
                if (mapInstance && typeof mapInstance.invalidateSize === 'function') {
                  mapInstance.invalidateSize();
                }
              }, 60);
            }
          } catch (e) {
            /* A blocked map CDN must not break the rest of the page. */
          }
        },

        exportCsv: function () {
          if (this.loading) return;
          var self = this;
          var columns = [
            'section', 'range', 'start', 'end', 'day', 'label', 'value',
            'visits', 'uniques', 'country', 'region', 'city', 'lat', 'lng',
            'source', 'medium', 'campaign', 'path', 'browser', 'os', 'device',
            'visitor_id', 'ip_masked', 'first_seen', 'last_seen', 'pages_viewed', 'booked'
          ];
          var headerLabels = {
            section: self.label('csvSection'),
            range: self.label('csvRange'),
            start: self.label('rangeStart'),
            end: self.label('rangeEnd'),
            day: self.label('csvDay'),
            label: self.label('csvMetric'),
            value: self.label('csvValue'),
            visits: self.label('statsVisits'),
            uniques: self.label('statsVisitors'),
            country: self.label('tblCountry'),
            region: self.label('tblRegion'),
            city: self.label('tblCity'),
            lat: self.label('tblLat'),
            lng: self.label('tblLng'),
            source: self.label('tblSource'),
            medium: self.label('tblMedium'),
            campaign: self.label('tblCampaign'),
            path: self.label('tblPath'),
            browser: self.label('tblBrowser'),
            os: self.label('tblOs'),
            device: self.label('tblDevice'),
            visitor_id: self.label('tblVisitorId'),
            ip_masked: self.label('tblIpMasked'),
            first_seen: self.label('tblFirstSeen'),
            last_seen: self.label('tblLastSeen'),
            pages_viewed: self.label('tblPagesViewed'),
            booked: self.label('tblBooked')
          };
          var lines = [columns.map(function (col) { return csvCell(headerLabels[col] || col); }).join(',')];
          function pushRow(section, row) {
            var values = Object.assign({ section: section }, row || {});
            lines.push(columns.map(function (col) { return csvCell(values[col]); }).join(','));
          }
          if (this.summary) {
            var totals = this.summary.totals || {};
            var rangeRow = {
              range: this.summary.range || this.filters.range,
              start: this.summary.start || '',
              end: this.summary.end || ''
            };
            ['visits', 'visitors', 'sessions', 'bookings', 'conversion'].forEach(function (key) {
              var metricLabels = {
                visits: self.label('statsVisits'),
                visitors: self.label('statsVisitors'),
                sessions: self.label('statsSessions'),
                bookings: self.label('statsBookings'),
                conversion: self.label('statsConversion')
              };
              pushRow(self.label('csvSummary'), Object.assign({}, rangeRow, {
                label: metricLabels[key],
                value: totals[key]
              }));
            });
          }
          this.timeseries.forEach(function (item) {
            pushRow(self.label('csvTimeseries'), { day: item.day, visits: item.visits, uniques: item.uniques });
          });
          this.geo.forEach(function (item) {
            pushRow(self.label('csvGeo'), {
              country: item.country, region: item.region, city: item.city,
              lat: item.lat, lng: item.lng, visits: item.visits, uniques: item.uniques
            });
          });
          this.sources.forEach(function (item) {
            pushRow(self.label('csvSources'), {
              source: item.source, medium: item.medium, campaign: item.campaign,
              visits: item.visits, uniques: item.uniques
            });
          });
          this.pages.forEach(function (item) {
            pushRow(self.label('csvPages'), { path: item.path, visits: item.visits, uniques: item.uniques });
          });
          this.devices.forEach(function (item) {
            pushRow(self.label('csvDevices'), {
              browser: item.browser, os: item.os, device: item.device,
              visits: item.visits, uniques: item.uniques
            });
          });
          this.visitors.forEach(function (item) {
            pushRow(self.label('csvVisitors'), {
              visitor_id: item.visitor_id,
              ip_masked: item.ip_masked,
              country: item.country,
              region: item.region,
              city: item.city,
              first_seen: item.first_seen,
              last_seen: item.last_seen,
              pages_viewed: item.pages_viewed,
              source: item.source,
              device: item.device,
              booked: item.booked ? 'true' : 'false'
            });
          });
          var blob = new Blob([lines.join('\n') + '\n'], { type: 'text/csv;charset=utf-8' });
          var url = window.URL && window.URL.createObjectURL ? window.URL.createObjectURL(blob) : '';
          if (!url) return;
          var link = document.createElement('a');
          link.href = url;
          link.download = 'analytics-' + this.filters.range + '.csv';
          document.body.appendChild(link);
          link.click();
          link.remove();
          if (window.URL && window.URL.revokeObjectURL) window.URL.revokeObjectURL(url);
        }
      };
    });
  });
})();
