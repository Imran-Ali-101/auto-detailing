(function () {
  'use strict';

  function applyLanguage(lang) {
    document.querySelectorAll('[data-en][data-es]').forEach(function (el) {
      var value = lang === 'es' ? el.dataset.es : el.dataset.en;
      if (value) el.textContent = value;
    });

    document.querySelectorAll('[data-aria-en][data-aria-es]').forEach(function (el) {
      var label = lang === 'es' ? el.dataset.ariaEs : el.dataset.ariaEn;
      if (label) el.setAttribute('aria-label', label);
    });

    document.querySelectorAll('[data-alt-en][data-alt-es]').forEach(function (el) {
      var alt = lang === 'es' ? el.dataset.altEs : el.dataset.altEn;
      if (alt) el.setAttribute('alt', alt);
    });
  }

  /* Same "lang" key as the public pages, so the choice follows a staff member
     from the site into /admin and back. */
  var LANG_KEY = 'lang';
  var SEEN_KEY = 'admin_seen_orders';
  var NAV_COLLAPSED_KEY = 'gs_admin_nav_collapsed';

  function queryLang() {
    try {
      var value = new URLSearchParams(window.location.search).get('lang');
      return value === 'es' || value === 'en' ? value : '';
    } catch (e) {
      return '';
    }
  }

  function savedLang() {
    try {
      var value = window.localStorage.getItem(LANG_KEY);
      if (value === 'es' || value === 'en') return value;
      /* One-time read of the old admin-only key keeps existing sessions. */
      var legacy = window.localStorage.getItem('gs_lang');
      return legacy === 'es' || legacy === 'en' ? legacy : '';
    } catch (e) {
      return '';
    }
  }

  function rememberLang(lang) {
    try {
      window.localStorage.setItem(LANG_KEY, lang);
    } catch (e) {
      /* Private mode or blocked storage: the page still switches this visit. */
    }
  }

  function initialLanguage() {
    var fromQuery = queryLang();
    if (fromQuery) {
      rememberLang(fromQuery);
      return fromQuery;
    }
    var saved = savedLang();
    if (saved) return saved;
    return (document.documentElement.lang || '').toLowerCase() === 'es' ? 'es' : 'en';
  }

  var initialLang = initialLanguage();
  applyLanguage(initialLang);
  document.documentElement.lang = initialLang;
  document.documentElement.classList.remove('lang-pending');

  function readLabelMap(selector, idAttr, enAttr, esAttr) {
    var map = {};
    document.querySelectorAll(selector).forEach(function (el) {
      var id = el.getAttribute(idAttr) || '';
      if (!id) return;
      map[id] = {
        en: el.getAttribute(enAttr) || id,
        es: el.getAttribute(esAttr) || el.getAttribute(enAttr) || id
      };
    });
    return map;
  }

  function readStatusList() {
    var list = [];
    document.querySelectorAll('.admin-labels-data [data-status-id]').forEach(function (el) {
      var id = el.getAttribute('data-status-id') || '';
      if (!id) return;
      list.push({
        id: id,
        en: el.getAttribute('data-label-en') || id,
        es: el.getAttribute('data-label-es') || el.getAttribute('data-label-en') || id
      });
    });
    return list;
  }

  function pickLabel(entry, lang) {
    if (!entry) return '';
    return lang === 'es' ? (entry.es || entry.en || '') : (entry.en || entry.es || '');
  }

  /* One exact route map for the admin shell: pathname -> page key.
     Unknown admin routes map to '' (none), never default to orders. */
  var ADMIN_ROUTES = {
    '/admin/messages.html': 'messages',
    '/admin/index.html': 'orders',
    '/admin/': 'orders',
    '/admin/analytics.html': 'analytics',
    '/admin/facebook.html': 'facebook',
    '/admin/gtm.html': 'gtm',
    '/admin/settings.html': 'settings',
    '/admin/login.html': 'login'
  };

  function pageName() {
    var path = window.location.pathname || '';
    return Object.prototype.hasOwnProperty.call(ADMIN_ROUTES, path) ? ADMIN_ROUTES[path] : '';
  }

  function requestJson(url, options) {
    var opts = options || {};
    var headers = opts.headers || {};
    if (opts.body && !headers['Content-Type']) {
      headers['Content-Type'] = 'application/json';
    }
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

  function toLocalTimeString(value, lang) {
    if (!value) return '';
    var date = new Date(value);
    if (isNaN(date.getTime())) return '';
    try {
      return new Intl.DateTimeFormat(lang === 'es' ? 'es-US' : 'en-US', {
        hour: 'numeric',
        minute: '2-digit'
      }).format(date);
    } catch (e) {
      return '';
    }
  }

  function toLocalDateTimeString(value, lang) {
    if (!value) return '';
    var date = new Date(value);
    if (isNaN(date.getTime())) return '';
    try {
      return new Intl.DateTimeFormat(lang === 'es' ? 'es-US' : 'en-US', {
        month: 'short',
        day: 'numeric',
        hour: 'numeric',
        minute: '2-digit'
      }).format(date);
    } catch (e) {
      return '';
    }
  }

  function formatIsoDate(iso, lang) {
    if (!iso || typeof iso !== 'string') return '';
    var parts = iso.split('-');
    if (parts.length !== 3) return iso;
    var year = Number(parts[0]);
    var month = Number(parts[1]);
    var day = Number(parts[2]);
    if (!year || !month || !day) return iso;
    var date = new Date(Date.UTC(year, month - 1, day, 12, 0, 0));
    try {
      return new Intl.DateTimeFormat(lang === 'es' ? 'es-US' : 'en-US', {
        month: 'short',
        day: 'numeric',
        timeZone: 'UTC'
      }).format(date);
    } catch (e) {
      return iso;
    }
  }

  function safeText(value) {
    return typeof value === 'string' ? value : (value == null ? '' : String(value));
  }

  function normalizeCode(value) {
    return safeText(value).trim().toUpperCase().replace(/\s+/g, '');
  }

  document.addEventListener('alpine:init', function () {
    Alpine.data('adminApp', function () {
      var refreshTimer = null;

      return {
        lang: 'en',
        navOpen: false,
        navCollapsed: false,
        dialogOpen: false,
        session: { email: '', mustChange: false, role: 'admin' },
        sessionError: { kind: '', message: '' },
        login: { email: '', password: '', busy: false, error: '', notConfigured: false },
        health: { mode: '', adminReady: null, loaded: false },
        preview: false,
        previewEnabled: false,
        _previewMessages: {},
        orders: {
          items: [],
          summary: { counts: {}, todayNew: 0 },
          loading: false,
          error: '',
          filters: { status: '', q: '', date: '', page: 1 },
          hasMore: false,
          lastUpdated: '',
          selected: null,
          events: [],
          detailLoading: false,
          detailError: '',
          dirty: {
            status: '',
            customerNote: '',
            customerVisible: true,
            estimatedReady: '',
            internalNotes: ''
          },
          saving: false,
          saveError: '',
          saved: false,
          cancelConfirm: false
        },
        settings: { current: '', next: '', confirm: '', busy: false, error: '', success: '' },
        seenOrders: {},
        _page: '',
        _wa: '',
        _shop: '',
        _statusList: [],
        _statusMap: {},
        _vehicleMap: {},
        _serviceMap: {},
        _locationMap: {},
        _timeMap: {},
        _loginMessages: {},

        init: function () {
          var self = this;
          this._page = pageName();
          this._shop = (document.body && document.body.dataset && document.body.dataset.shop) || '';
          this._wa = ((document.body && document.body.dataset && document.body.dataset.wa) || '').replace(/\D/g, '');
          this._statusList = readStatusList();
          this._statusMap = {};
          this._statusList.forEach(function (item) {
            self._statusMap[item.id] = { en: item.en, es: item.es };
          });
          this._vehicleMap = readLabelMap('.admin-labels-data [data-vehicle-id]', 'data-vehicle-id', 'data-name-en', 'data-name-es');
          this._serviceMap = readLabelMap('.admin-labels-data [data-service-id]', 'data-service-id', 'data-name-en', 'data-name-es');
          this._locationMap = readLabelMap('.admin-labels-data [data-location-id]', 'data-location-id', 'data-name-en', 'data-name-es');
          this._timeMap = readLabelMap('.admin-labels-data [data-time-id]', 'data-time-id', 'data-label-en', 'data-label-es');
          this._loginMessages = this._readLoginMessages();
          this._sessionErrorMessages = this._readSessionErrorMessages();
          this._previewMessages = this._readPreviewMessages();
          this.previewEnabled = !!(window.AdminData && window.AdminData.previewEnabled);
          this.preview = !!(window.AdminData && window.AdminData.isPreview());
          try {
            this.navCollapsed = window.localStorage.getItem(NAV_COLLAPSED_KEY) === '1';
          } catch (e) {
            this.navCollapsed = false;
          }
          if (!this.previewEnabled) {
            document.querySelectorAll('[data-preview-ui]').forEach(function (el) { el.remove(); });
          }

          window.addEventListener('storage', function (event) {
            if (event.key !== LANG_KEY) return;
            if (event.newValue !== 'en' && event.newValue !== 'es') return;
            if (event.newValue !== self.lang) self.setLang(event.newValue);
          });

          try {
            var storedSeen = JSON.parse(window.localStorage.getItem(SEEN_KEY) || '[]');
            if (Array.isArray(storedSeen)) {
              storedSeen.forEach(function (id) {
                if (id) self.seenOrders[id] = true;
              });
            }
          } catch (e) {
            /* A broken value just means every order starts highlighted. */
          }

          var savedLang = initialLang;
          this.lang = savedLang;
          this.applyLang(this.lang);
          this.refreshIcons();
          if (this.preview) {
            this.health.mode = 'preview';
            this.health.loaded = true;
          } else {
            this.loadHealth();
          }

          if (this._page === 'login') {
            this._initLogin();
          } else {
            this._initAdminPage();
          }
        },

        _readLoginMessages: function () {
          var messages = { error: {}, rateLimited: {}, unavailable: {}, notConfigured: {} };
          document.querySelectorAll('[data-login-message]').forEach(function (el) {
            var key = el.getAttribute('data-login-message') || '';
            if (!messages[key]) return;
            messages[key].en = el.getAttribute('data-en') || '';
            messages[key].es = el.getAttribute('data-es') || el.getAttribute('data-en') || '';
          });
          // Fallbacks for the current template which ships no hidden carriers.
          if (!messages.error.en) {
            messages.error = {
              en: 'That email or password did not match.',
              es: 'Ese correo o contraseña no coincide.'
            };
          }
          if (!messages.rateLimited.en) {
            messages.rateLimited = {
              en: 'Too many attempts. Wait a bit and try again.',
              es: 'Demasiados intentos. Espera un poco e inténtalo otra vez.'
            };
          }
          if (!messages.unavailable.en) {
            messages.unavailable = {
              en: 'Sign-in is not available right now.',
              es: 'El acceso no está disponible ahora mismo.'
            };
          }
          return messages;
        },

        _loginMessage: function (key) {
          var entry = this._loginMessages[key] || {};
          return this.lang === 'es' ? (entry.es || entry.en || '') : (entry.en || entry.es || '');
        },

        _readPreviewMessages: function () {
          var messages = {};
          document.querySelectorAll('[data-preview-message]').forEach(function (el) {
            var key = el.getAttribute('data-preview-message') || '';
            if (!key) return;
            messages[key] = {
              en: el.getAttribute('data-en') || '',
              es: el.getAttribute('data-es') || el.getAttribute('data-en') || ''
            };
          });
          return messages;
        },

        _previewMessage: function (key) {
          var entry = this._previewMessages[key] || {};
          return this.lang === 'es' ? (entry.es || entry.en || '') : (entry.en || entry.es || '');
        },

        _readSessionErrorMessages: function () {
          var messages = { unavailable: {}, server: {} };
          document.querySelectorAll('[data-session-error]').forEach(function (el) {
            var key = el.getAttribute('data-session-error') || '';
            if (!messages[key]) return;
            messages[key].en = el.getAttribute('data-en') || '';
            messages[key].es = el.getAttribute('data-es') || el.getAttribute('data-en') || '';
          });
          if (!messages.unavailable.en) {
            messages.unavailable = {
              en: 'Sign-in is not available right now.',
              es: 'El acceso no está disponible ahora mismo.'
            };
          }
          if (!messages.server.en) {
            messages.server = {
              en: 'Could not load. Please try again.',
              es: 'No se pudo cargar. Inténtalo otra vez.'
            };
          }
          return messages;
        },

        _sessionErrorMessage: function (key) {
          var entry = (this._sessionErrorMessages && this._sessionErrorMessages[key]) || {};
          return this.lang === 'es' ? (entry.es || entry.en || '') : (entry.en || entry.es || '');
        },

        _setSessionError: function (kind) {
          this.sessionError.kind = kind || '';
          this.sessionError.message = kind ? this._sessionErrorMessage(kind) : '';
          var self = this;
          this.$nextTick(function () { self.refreshIcons(); });
        },

        retrySession: function () {
          this._setSessionError('');
          this._initAdminPage();
        },

        startPreview: function () {
          if (!this.previewEnabled || !window.AdminData) return;
          window.AdminData.enterPreview();
          window.location.href = '/admin/index.html';
        },

        previewSignIn: function () {
          if (window.AdminData) window.AdminData.exitPreview();
          window.location.href = '/admin/login.html';
        },

        resetPreview: function () {
          if (!this.preview || !window.AdminData) return;
          window.AdminData.resetPreview();
          window.location.reload();
        },

        showPreviewWelcome: function () {
          if (!this.preview) return;
          var seen = false;
          try {
            seen = window.sessionStorage.getItem('gs_preview_welcome') === '1';
          } catch (e) {
            seen = false;
          }
          if (seen) return;
          try {
            window.sessionStorage.setItem('gs_preview_welcome', '1');
          } catch (e) {}
          var self = this;
          this.$nextTick(function () {
            var dialog = self.$refs.previewWelcome;
            if (dialog && typeof dialog.showModal === 'function' && !dialog.open) {
              try {
                dialog.showModal();
              } catch (e) {
                /* Leave the page usable if a browser refuses the dialog. */
              }
            }
          });
        },

        closePreviewWelcome: function () {
          var dialog = this.$refs && this.$refs.previewWelcome;
          if (dialog && dialog.open && typeof dialog.close === 'function') dialog.close();
        },

        /* The health payload is booleans and fixed words only: mode tells the
           header which data is on screen, admin_ready tells login whether the
           admin backend can work at all on this deployment. */
        loadHealth: function () {
          var self = this;
          return requestJson('/api/health', { method: 'GET' }).then(function (res) {
            if (!res.ok || !res.data || typeof res.data !== 'object') return;
            self.health.mode = res.data.mode === 'demo' ? 'demo' : 'live';
            self.health.adminReady = res.data.admin_ready === true;
            self.health.loaded = true;
            if (self._page === 'login') {
              self.login.notConfigured = !self.health.adminReady;
            }
          });
        },

        _initLogin: function () {
          var self = this;
          if (this.preview) {
            this.refreshIcons();
            return;
          }
          requestJson('/api/admin/me', { method: 'GET' }).then(function (res) {
            if (res.ok && res.data && res.data.ok) {
              if (res.data.must_change_password) {
                window.location.href = '/admin/settings.html?required=1';
              } else {
                window.location.href = '/admin/index.html';
              }
              return;
            }
            // 401 means stay on login; other errors stay quietly.
            self.refreshIcons();
          });
        },

        _initAdminPage: function () {
          var self = this;
          if (this.preview) {
            this.session.mustChange = false;
            if (this._page === 'orders') {
              this.refreshOrders();
              this.startAutoRefresh();
            }
            this.showPreviewWelcome();
            this.refreshIcons();
            return;
          }
          this._loadSession().then(function (ok) {
            if (!ok) {
              self.refreshIcons();
              return;
            }
            if (self.session.mustChange && self._page !== 'settings') {
              window.location.replace('/admin/settings.html?required=1');
              return;
            }
            if (self._page === 'orders') {
              self.refreshOrders();
              self.startAutoRefresh();
            }
            self.refreshIcons();
          });
        },
        refreshIcons: function () {
          if (window.lucide && typeof window.lucide.createIcons === 'function') {
            window.lucide.createIcons();
          }
        },

        applyLang: function (l) {
          var self = this;
          this.lang = l === 'es' ? 'es' : 'en';
          applyLanguage(this.lang);
          document.documentElement.lang = this.lang;
          document.documentElement.classList.remove('lang-pending');
          rememberLang(this.lang);
          // Re-apply any visible session error in the new language.
          if (this.sessionError && this.sessionError.kind) {
            this.sessionError.message = this._sessionErrorMessage(this.sessionError.kind);
          }
          this.$nextTick(function () { self.refreshIcons(); });
        },

        setLang: function (l) {
          this.applyLang(l);
        },

        toggleNav: function () {
          this.navOpen = !this.navOpen;
          if (this.navOpen) {
            var self = this;
            this.$nextTick(function () {
              var active = document.querySelector('#admin-nav a[aria-current="page"]');
              if (active && typeof active.scrollIntoView === 'function') {
                active.scrollIntoView({ block: 'nearest' });
              }
            });
          }
        },

        toggleNavCollapse: function () {
          this.navCollapsed = !this.navCollapsed;
          try {
            window.localStorage.setItem(NAV_COLLAPSED_KEY, this.navCollapsed ? '1' : '0');
          } catch (e) {
            /* Private mode or blocked storage: the rail lasts this visit only. */
          }
          var self = this;
          this.$nextTick(function () { self.refreshIcons(); });
        },

        _setSessionFromPayload: function (data) {
          this.session.email = safeText(data && data.email);
          this.session.mustChange = !!(data && data.must_change_password);
          this.session.role = 'admin';
        },

        _handleAuthError: function (status) {
          if (this.preview) return false;
          if (status === 401) {
            window.location.replace('/admin/login.html');
            return true;
          }
          if (status === 403) {
            // 403 on admin API can mean password change required.
            window.location.replace('/admin/settings.html?required=1');
            return true;
          }
          return false;
        },

        _loadSession: function () {
          var self = this;
          return requestJson('/api/admin/me', { method: 'GET' }).then(function (res) {
            if (res.ok && res.data && res.data.ok) {
              self._setSessionFromPayload(res.data);
              self._setSessionError('');
              return true;
            }
            if (res.status === 401) {
              window.location.replace('/admin/login.html');
              return false;
            }
            if (res.status === 403) {
              window.location.replace('/admin/settings.html?required=1');
              return false;
            }
            if (res.status === 503 || res.status === 0) {
              self._setSessionError('unavailable');
            } else {
              self._setSessionError('server');
            }
            return false;
          });
        },

        _genericError: function () {
          return this.lang === 'es'
            ? 'No se pudo cargar. Inténtalo otra vez.'
            : 'Could not load. Please try again.';
        },

        _genericSaveError: function () {
          return this.lang === 'es'
            ? 'No se pudo guardar. Inténtalo otra vez.'
            : 'Could not save. Please try again.';
        },

        adminLogin: function () {
          var self = this;
          if (this.preview) {
            window.AdminData.exitPreview();
            this.preview = false;
          }
          this.login.error = '';
          var email = safeText(this.login.email).trim().toLowerCase();
          var password = safeText(this.login.password);
          if (!email || !password) {
            this.login.error = this._loginMessage('error');
            return;
          }
          this.login.busy = true;
          requestJson('/api/admin/login', {
            method: 'POST',
            headers: { 'X-Admin-Action': '1' },
            body: JSON.stringify({ email: email, password: password })
          }).then(function (res) {
            if (res.ok && res.data && res.data.ok) {
              if (res.data.must_change_password) {
                window.location.href = '/admin/settings.html?required=1';
              } else {
                window.location.href = '/admin/index.html';
              }
              return;
            }
            if (res.status === 401) {
              self.login.error = self._loginMessage('error');
            } else if (res.status === 429) {
              self.login.error = self._loginMessage('rateLimited');
            } else {
              // 503, 0 (network), or other
              self.login.error = self._loginMessage('unavailable');
            }
          }).finally(function () {
            self.login.busy = false;
          });
        },

        adminLogout: function () {
          if (this.preview) {
            window.AdminData.exitPreview();
            window.location.href = '/admin/login.html';
            return;
          }
          requestJson('/api/admin/logout', {
            method: 'POST',
            headers: { 'X-Admin-Action': '1' },
            body: '{}'
          }).then(function () {
            window.location.href = '/admin/login.html';
          }).catch(function () {
            window.location.href = '/admin/login.html';
          });
        },

        loadOrders: function () {
          var self = this;
          this.orders.loading = true;
          this.orders.error = '';
          return window.AdminData.listBookings({
            status: safeText(this.orders.filters.status).trim(),
            q: safeText(this.orders.filters.q).trim(),
            date: safeText(this.orders.filters.date).trim(),
            page: this.orders.filters.page || 1
          }).then(function (res) {
            if (res.ok && res.data && res.data.ok) {
              self.orders.items = Array.isArray(res.data.items) ? res.data.items : [];
              self.orders.hasMore = !!res.data.hasMore;
              self.orders.lastUpdated = toLocalTimeString(new Date().toISOString(), self.lang);
              self.$nextTick(function () {
                self.refreshIcons();
              });
              return;
            }
            if (self._handleAuthError(res.status)) return;
            self.orders.error = self._genericError();
          }).finally(function () {
            self.orders.loading = false;
          });
        },

        loadSummary: function () {
          var self = this;
          return window.AdminData.summary().then(function (res) {
            if (res.ok && res.data && res.data.ok) {
              self.orders.summary.counts = res.data.counts || {};
              self.orders.summary.todayNew = Number(res.data.todayNew || 0);
              return;
            }
            if (self._handleAuthError(res.status)) return;
            // summary failure is non-fatal; keep board usable
          });
        },

        refreshOrders: function () {
          var self = this;
          if (this.orders.loading) return Promise.resolve();
          return Promise.all([this.loadOrders(), this.loadSummary()]).then(function () {
            return undefined;
          });
        },

        scrollActiveChip: function () {
          var container = document.querySelector('.admin-chips');
          if (!container) return;
          var active = container.querySelector('.admin-chip.is-on');
          if (!active) return;
          var reduce = false;
          try {
            reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
          } catch (e) {}
          var left = active.offsetLeft - 16;
          if (left < 0) left = 0;
          try {
            container.scrollTo({ left: left, behavior: reduce ? 'auto' : 'smooth' });
          } catch (e) {
            container.scrollLeft = left;
          }
        },

        setStatusFilter: function (status) {
          var self = this;
          this.orders.filters.status = status || '';
          this.orders.filters.page = 1;
          if (this.$nextTick) {
            this.$nextTick(function () { self.scrollActiveChip(); });
          } else {
            this.scrollActiveChip();
          }
          this.loadOrders();
        },

        orderIsNew: function (id) {
          return !!id && !this.seenOrders[id];
        },

        /* Keep the New marker until the card is actually opened, and remember
           that across reloads so the board does not re-flag old requests. */
        markOrderSeen: function (id) {
          if (!id || this.seenOrders[id]) return;
          this.seenOrders[id] = true;
          try {
            var ids = Object.keys(this.seenOrders).slice(-300);
            window.localStorage.setItem(SEEN_KEY, JSON.stringify(ids));
          } catch (e) {
            /* The marker still clears for this visit. */
          }
        },

        openOrder: function (id) {
          var self = this;
          this.markOrderSeen(id);
          this.orders.detailError = '';
          this.orders.saveError = '';
          this.orders.saved = false;
          this.orders.cancelConfirm = false;
          this.orders.selected = null;
          this.orders.events = [];
          this.orders.dirty = {
            status: '',
            customerNote: '',
            customerVisible: true,
            estimatedReady: '',
            internalNotes: ''
          };
          this.orders.detailLoading = true;
          this.dialogOpen = true;
          this.$nextTick(function () {
            var dialog = self.$refs.orderDialog;
            if (dialog && typeof dialog.showModal === 'function') {
              if (!dialog.open) {
                try {
                  dialog.showModal();
                } catch (e) {
                  // fallback: leave dialogOpen true; content still renders
                }
              }
            }
          });

          window.AdminData.getBooking(id).then(function (res) {
            if (res.ok && res.data && res.data.ok && res.data.booking) {
              self._applyBookingDetail(res.data.booking, res.data.events || []);
              self.$nextTick(function () {
                self.refreshIcons();
              });
              return;
            }
            if (self._handleAuthError(res.status)) return;
            if (res.status === 404) {
              self.orders.detailError = self._genericError();
            } else {
              self.orders.detailError = self._genericError();
            }
          }).finally(function () {
            self.orders.detailLoading = false;
          });
        },

        _applyBookingDetail: function (booking, events) {
          this.orders.selected = booking;
          this.orders.events = Array.isArray(events) ? events : [];
          this.orders.dirty.status = safeText(booking.status);
          this.orders.dirty.customerNote = '';
          this.orders.dirty.customerVisible = true;
          this.orders.dirty.estimatedReady = safeText(booking.estimated_ready);
          this.orders.dirty.internalNotes = safeText(booking.internal_notes);
        },

        closeOrder: function () {
          var dialog = this.$refs && this.$refs.orderDialog;
          if (dialog && dialog.open && typeof dialog.close === 'function') {
            try {
              dialog.close();
            } catch (e) {
              // ignore
            }
          }
          this.dialogOpen = false;
          this.orders.selected = null;
          this.orders.events = [];
          this.orders.detailError = '';
          this.orders.saveError = '';
          this.orders.saved = false;
          this.orders.cancelConfirm = false;
        },
        nextStatus: function () {
          var current = this.orders.selected ? safeText(this.orders.selected.status) : '';
          var order = ['new', 'confirmed', 'checked_in', 'in_progress', 'quality_check', 'ready', 'completed'];
          var idx = order.indexOf(current);
          if (idx === -1 || idx >= order.length - 1) return '';
          return order[idx + 1];
        },

        moveTo: function (status) {
          if (!status) return;
          this.orders.dirty.status = status;
          this.saveOrder();
        },

        saveOrder: function () {
          var self = this;
          if (!this.orders.selected || !this.orders.selected.id) return;
          this.orders.saving = true;
          this.orders.saveError = '';
          this.orders.saved = false;

          var payload = {
            status: safeText(this.orders.dirty.status),
            customerNote: safeText(this.orders.dirty.customerNote).trim() || null,
            customerVisible: !!this.orders.dirty.customerVisible,
            estimatedReady: safeText(this.orders.dirty.estimatedReady).trim() || null,
            internalNotes: safeText(this.orders.dirty.internalNotes)
          };

          return window.AdminData.updateBooking(this.orders.selected.id, payload).then(function (res) {
            if (res.ok && res.data && res.data.ok && res.data.booking) {
              self.orders.selected = res.data.booking;
              self.orders.dirty.status = safeText(res.data.booking.status);
              self.orders.dirty.estimatedReady = safeText(res.data.booking.estimated_ready);
              self.orders.dirty.internalNotes = safeText(res.data.booking.internal_notes);
              // keep note as typed? after save it was sent; clear it to avoid accidental resend confusion
              self.orders.dirty.customerNote = '';
              self.orders.dirty.customerVisible = true;
              self.orders.saved = true;
              self.orders.cancelConfirm = false;
              setTimeout(function () {
                self.orders.saved = false;
              }, 2000);
              // Reload events and board
              self._reloadSelectedEvents(res.data.booking.id);
              self.loadOrders();
              self.loadSummary();
              return;
            }
            if (self._handleAuthError(res.status)) return;
            if (res.data && res.data.error === 'validation') {
              self.orders.saveError = self._genericSaveError();
            } else {
              self.orders.saveError = self._genericSaveError();
            }
          }).catch(function () {
            self.orders.saveError = self._genericSaveError();
          }).finally(function () {
            self.orders.saving = false;
          });
        },

        _reloadSelectedEvents: function (id) {
          var self = this;
          return window.AdminData.getBooking(id).then(function (res) {
            if (res.ok && res.data && res.data.ok) {
              if (res.data.booking) {
                self.orders.selected = res.data.booking;
              }
              self.orders.events = Array.isArray(res.data.events) ? res.data.events : [];
              self.$nextTick(function () {
                self.refreshIcons();
              });
            }
          });
        },

        requestCancel: function () {
          this.orders.cancelConfirm = true;
        },

        dismissCancel: function () {
          this.orders.cancelConfirm = false;
        },

        confirmCancel: function () {
          this.orders.dirty.status = 'cancelled';
          this.orders.cancelConfirm = false;
          this.saveOrder();
        },

        visibleNote: function (ev) {
          if (!ev) return '';
          var note = safeText(ev.note).trim();
          if (!note) return '';
          if (/^Moved to\s/i.test(note)) return '';
          var key = safeText(ev.status);
          var entry = this._statusMap[key];
          if (entry) {
            var en = safeText(entry.en).trim().toLowerCase();
            var es = safeText(entry.es).trim().toLowerCase();
            var lower = note.toLowerCase();
            if (lower === en || lower === es) return '';
          }
          var systemNotes = [
            'request received',
            'confirmed by call',
            'car arrived',
            'work started',
            'final check',
            'ready for pickup',
            'picked up'
          ];
          if (systemNotes.indexOf(note.toLowerCase()) !== -1) return '';
          return safeText(ev.note);
        },

        statusLabel: function (id) {
          var key = safeText(id);
          var entry = this._statusMap[key];
          if (entry) return pickLabel(entry, this.lang);
          return this.lang === 'es' ? 'Actualización' : 'Update';
        },

        /* daisyUI badge variants keep the eight statuses visually distinct. */
        statusBadge: function (id) {
          switch (safeText(id)) {
            case 'new':
            case 'confirmed': return 'border-base-300 bg-base-100 text-base-content/70';
            case 'checked_in':
            case 'quality_check': return 'border-primary/25 bg-primary/5 text-primary';
            case 'in_progress': return 'border-primary/30 bg-primary/10 text-primary';
            case 'ready': return 'border-secondary/40 bg-secondary/10 text-secondary';
            case 'completed': return 'border-base-300 bg-base-200 text-base-content/60';
            case 'cancelled': return 'border-error/30 bg-error/5 text-error';
            default: return 'border-base-300 bg-base-100 text-base-content/60';
          }
        },

        vehicleLabel: function (id) {
          var key = safeText(id);
          var entry = this._vehicleMap[key];
          if (entry) return pickLabel(entry, this.lang);
          return key;
        },

        serviceLabel: function (id) {
          var key = safeText(id);
          var entry = this._serviceMap[key];
          if (entry) return pickLabel(entry, this.lang);
          return key;
        },

        locationLabel: function (id) {
          var key = safeText(id);
          var entry = this._locationMap[key];
          if (entry) return pickLabel(entry, this.lang);
          return key;
        },

        dateLabel: function (iso) {
          return formatIsoDate(safeText(iso), this.lang);
        },

        timeLabel: function (value) {
          var raw = safeText(value);
          if (!raw) return '';
          // If it looks like an ISO timestamp, format as local date/time.
          if (raw.indexOf('T') !== -1) {
            return toLocalDateTimeString(raw, this.lang);
          }
          var entry = this._timeMap[raw];
          if (entry) return pickLabel(entry, this.lang);
          return raw;
        },

        whatsappHref: function () {
          var code = this.orders.selected ? normalizeCode(this.orders.selected.tracking_code) : '';
          var message;
          if (this.lang === 'es') {
            message = 'Hola, te escribo por la solicitud ' + (code || '') + '.';
          } else {
            message = 'Hi, I am reaching out about request ' + (code || '') + '.';
          }
          var wa = this._wa || '';
          if (!wa) return 'https://wa.me/';
          return 'https://wa.me/' + wa + '?text=' + encodeURIComponent(message);
        },

        startAutoRefresh: function () {
          var self = this;
          if (refreshTimer) {
            clearInterval(refreshTimer);
            refreshTimer = null;
          }
          if (this._page !== 'orders') return;
          refreshTimer = setInterval(function () {
            if (self._page !== 'orders') return;
            if (document.visibilityState !== 'visible') return;
            if (self.orders.loading) return;
            if (self.dialogOpen) return; // avoid clobbering an open detail edit
            self.refreshOrders();
          }, 30000);
        },

        changePassword: function () {
          var self = this;
          this.settings.error = '';
          this.settings.success = '';
          if (this.preview) {
            this.settings.error = this._previewMessage('password');
            return;
          }
          var currentPassword = safeText(this.settings.current);
          var newPassword = safeText(this.settings.next);
          var confirmPassword = safeText(this.settings.confirm);

          var mismatchMsg = this.lang === 'es'
            ? 'Las contraseñas nuevas no coinciden.'
            : 'The new passwords do not match.';
          var shortMsg = this.lang === 'es'
            ? 'La contraseña nueva debe tener al menos 10 caracteres.'
            : 'The new password must be at least 10 characters.';
          var requiredMsg = this.lang === 'es'
            ? 'Completa todos los campos.'
            : 'Please fill in all fields.';
          var invalidMsg = this.lang === 'es'
            ? 'La contraseña actual no es correcta.'
            : 'The current password is not correct.';
          var successMsg = this.lang === 'es'
            ? 'Contraseña actualizada.'
            : 'Password updated.';

          if (!currentPassword || !newPassword || !confirmPassword) {
            this.settings.error = requiredMsg;
            return;
          }
          if (newPassword.length < 10) {
            this.settings.error = shortMsg;
            return;
          }
          if (newPassword !== confirmPassword) {
            this.settings.error = mismatchMsg;
            return;
          }

          this.settings.busy = true;
          requestJson('/api/admin/password', {
            method: 'POST',
            headers: { 'X-Admin-Action': '1' },
            body: JSON.stringify({
              currentPassword: currentPassword,
              newPassword: newPassword
            })
          }).then(function (res) {
            if (res.ok && res.data && res.data.ok) {
              self.settings.success = successMsg;
              self.settings.current = '';
              self.settings.next = '';
              self.settings.confirm = '';
              self.session.mustChange = false;
              // If we came from required flow, move to orders after a brief moment.
              var params = new URLSearchParams(window.location.search || '');
              if (params.get('required') === '1') {
                setTimeout(function () {
                  window.location.href = '/admin/index.html';
                }, 800);
              }
              return;
            }
            if (self._handleAuthError(res.status)) return;
            if (res.status === 401) {
              self.settings.error = invalidMsg;
            } else if (res.data && res.data.error === 'validation' && res.data.fields) {
              if (res.data.fields.newPassword === 'too_short') {
                self.settings.error = shortMsg;
              } else if (res.data.fields.newPassword === 'same_as_current') {
                self.settings.error = self.lang === 'es'
                  ? 'La contraseña nueva debe ser diferente.'
                  : 'The new password must be different.';
              } else {
                self.settings.error = requiredMsg;
              }
            } else {
              self.settings.error = self._genericSaveError();
            }
          }).catch(function () {
            self.settings.error = self._genericSaveError();
          }).finally(function () {
            self.settings.busy = false;
          });
        }
      };
    });
  });
})();
