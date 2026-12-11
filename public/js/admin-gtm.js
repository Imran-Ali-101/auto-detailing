/* Admin Google Tag Manager page.
 *
 * All data flows through window.AdminData (preview store in preview mode,
 * /api/admin/gtm/* in live mode). This file never calls /api/admin/*
 * directly. Labels come from hidden spans rendered from data/site.js
 * (pages.admin.gtm), so there is no second copy of the copy here.
 */
(function () {
  'use strict';

  var settingsSeq = 0;
  var langObserver = null;

  var CONTAINER_RE = /^GTM-[A-Z0-9]{4,12}$/;
  var MEASUREMENT_RE = /^G-[A-Z0-9]{4,14}$/;
  var SERVER_URL_RE = /^https:\/\/[^ ]{1,280}$/;

  function safeText(value) {
    return typeof value === 'string' ? value : (value == null ? '' : String(value));
  }

  function currentLang() {
    var value = ((document.documentElement && document.documentElement.lang) || '').toLowerCase();
    return value === 'es' ? 'es' : 'en';
  }

  function pick(entry, lang) {
    if (!entry) return '';
    return lang === 'es' ? (entry.es || entry.en || '') : (entry.en || entry.es || '');
  }

  function readLabelMaps() {
    var labels = {};
    document.querySelectorAll('[data-gtm-label]').forEach(function (el) {
      var key = el.getAttribute('data-gtm-label') || '';
      if (!key) return;
      labels[key] = {
        en: el.getAttribute('data-en') || '',
        es: el.getAttribute('data-es') || el.getAttribute('data-en') || ''
      };
    });
    return labels;
  }

  document.addEventListener('alpine:init', function () {
    if (!window.Alpine || typeof window.Alpine.data !== 'function') return;

    window.Alpine.data('gtmPage', function () {
      return {
        uiLang: 'en',
        isPreview: false,
        loading: true,
        error: false,
        settingsLoaded: false,

        settings: { container_id: '', server_url: '', measurement_id: '', api_secret_set: false, server_forward: false },
        form: { container_id: '', server_url: '', measurement_id: '', server_forward: false },
        formErrors: { container_id: '', server_url: '', measurement_id: '' },

        savingSettings: false,
        settingsMessage: '',
        settingsMessageError: false,

        testSending: false,
        testResult: '',
        testResultError: false,

        _labels: {},

        init: function () {
          var self = this;
          this._labels = readLabelMaps();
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
          return pick(this._labels[key], this.uiLang) || key;
        },

        refreshIcons: function () {
          if (window.lucide && typeof window.lucide.createIcons === 'function') {
            window.lucide.createIcons();
          }
        },

        relabelAll: function () {
          var self = this;
          this.$nextTick(function () { self.refreshIcons(); });
        },

        callGtm: function (method, args) {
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

        apiSecretIsSet: function () {
          if (!this.settings) return false;
          if (typeof this.settings.api_secret_set === 'boolean') return this.settings.api_secret_set;
          return !!this.settings.apiSecretSet;
        },

        hasValue: function (value) {
          return safeText(value).trim() !== '';
        },

        connectionValue: function (field) {
          var value = this.settings ? safeText(this.settings[field]) : '';
          return value ? this.label('set') + ' — ' + value : this.label('notSet');
        },

        applySettingsData: function (data, fallback) {
          var source = data || fallback || {};
          this.settings = {
            container_id: source.container_id != null ? safeText(source.container_id) : '',
            server_url: source.server_url != null ? safeText(source.server_url) : '',
            measurement_id: source.measurement_id != null ? safeText(source.measurement_id) : '',
            api_secret_set: typeof source.api_secret_set === 'boolean'
              ? source.api_secret_set
              : (typeof source.apiSecretSet === 'boolean'
                ? source.apiSecretSet
                : !!(this.settings && this.settings.api_secret_set)),
            server_forward: typeof source.server_forward === 'boolean'
              ? source.server_forward
              : (typeof source.gtm_server_forward === 'boolean'
                ? source.gtm_server_forward
                : !!(this.settings && this.settings.server_forward))
          };
          this.form = {
            container_id: this.settings.container_id,
            server_url: this.settings.server_url,
            measurement_id: this.settings.measurement_id,
            server_forward: !!this.settings.server_forward
          };
          this.settingsLoaded = true;
          return this.settings;
        },

        loadSettings: function () {
          var self = this;
          var seq = ++settingsSeq;
          this.loading = true;
          return this.callGtm('gtmSettings', []).then(function (res) {
            if (seq !== settingsSeq) return true;
            var data = self.unwrap(res);
            if (data) {
              self.applySettingsData(data);
              return true;
            }
            self.error = true;
            return false;
          }).catch(function () {
            if (seq === settingsSeq) self.error = true;
            return false;
          }).finally(function () {
            if (seq === settingsSeq) {
              self.loading = false;
              self.$nextTick(function () { self.refreshIcons(); });
            }
          });
        },

        loadAll: function () {
          var self = this;
          this.error = false;
          return this.loadSettings().then(function (ok) {
            self.error = ok === false;
            self.loading = false;
            self.$nextTick(function () { self.refreshIcons(); });
          }).catch(function () {
            self.error = true;
            self.loading = false;
          });
        },

        normalizeForm: function () {
          var payload = {
            container_id: safeText(this.form.container_id).trim().toUpperCase(),
            server_url: safeText(this.form.server_url).trim().replace(/\/+$/, ''),
            measurement_id: safeText(this.form.measurement_id).trim().toUpperCase(),
            server_forward: !!this.form.server_forward
          };
          this.form = {
            container_id: payload.container_id,
            server_url: payload.server_url,
            measurement_id: payload.measurement_id,
            server_forward: payload.server_forward
          };
          return payload;
        },

        validateForm: function (payload) {
          var errors = { container_id: '', server_url: '', measurement_id: '' };
          if (payload.container_id && !CONTAINER_RE.test(payload.container_id)) {
            errors.container_id = 'invalidContainer';
          }
          if (payload.server_url && !SERVER_URL_RE.test(payload.server_url)) {
            errors.server_url = 'invalidServerUrl';
          }
          if (payload.measurement_id && !MEASUREMENT_RE.test(payload.measurement_id)) {
            errors.measurement_id = 'invalidMeasurement';
          }
          this.formErrors = errors;
          return !errors.container_id && !errors.server_url && !errors.measurement_id;
        },

        saveSettings: function () {
          var self = this;
          if (this.savingSettings) return;
          this.settingsMessage = '';
          this.settingsMessageError = false;
          var payload = this.normalizeForm();
          if (!this.validateForm(payload)) return;
          this.savingSettings = true;
          return this.callGtm('gtmSaveSettings', [payload]).then(function (res) {
            var data = res && res.data ? res.data : null;
            if (res && res.ok && data && data.ok !== false) {
              self.applySettingsData(data, payload);
              self.settingsMessage = self.label('settingsSaved');
              self.settingsMessageError = false;
              return;
            }
            if (res) self.handleAuth(res.status);
            if (data && data.fields && typeof data.fields === 'object') {
              var keyMap = {
                container_id: 'invalidContainer',
                server_url: 'invalidServerUrl',
                measurement_id: 'invalidMeasurement'
              };
              var mapped = { container_id: '', server_url: '', measurement_id: '' };
              Object.keys(keyMap).forEach(function (field) {
                if (data.fields[field]) mapped[field] = keyMap[field];
              });
              self.formErrors = mapped;
            }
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
          return this.callGtm('gtmTest', []).then(function (res) {
            var data = res && res.data ? res.data : null;
            if (res && res.ok && data && data.ok !== false) {
              var parts = [self.label('testSuccess')];
              if (data.transport != null && data.transport !== '') {
                parts.push(self.label('transportLabel') + ': ' + data.transport);
              }
              if (data.status != null && data.status !== '') {
                parts.push(self.label('statusLabel') + ': ' + data.status);
              }
              self.testResult = parts.join(' · ');
              self.testResultError = false;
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
        }
      };
    });
  });
})();
