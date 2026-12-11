/* Admin messages inbox page.
 *
 * All data flows through window.AdminData (preview store in preview mode,
 * /api/admin/messages* in live mode). This file never calls /api/admin/*
 * directly. Labels come from hidden spans rendered from data/site.js
 * (pages.admin.messages), so there is no second copy of the copy here.
 * Response bodies are validated before use; failures only ever show the
 * generic localized error copy from the template.
 */
(function () {
  'use strict';

  var loadSeq = 0;
  var detailSeq = 0;
  var langObserver = null;
  var STATUSES = ['new', 'read', 'archived'];

  function safeText(value) {
    return typeof value === 'string' ? value : (value == null ? '' : String(value));
  }

  function locale(lang) {
    return lang === 'es' ? 'es-US' : 'en-US';
  }

  function fmtDateTime(value, lang) {
    if (!value) return '—';
    var date = new Date(value);
    if (isNaN(date.getTime())) return safeText(value);
    try {
      return new Intl.DateTimeFormat(locale(lang), {
        month: 'short',
        day: 'numeric',
        year: 'numeric',
        hour: 'numeric',
        minute: '2-digit'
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

  function allowedStatus(value) {
    var status = safeText(value).trim().toLowerCase();
    return STATUSES.indexOf(status) !== -1 ? status : '';
  }

  function sanitizeWhatsapp(value) {
    if (value == null) return null;
    var digits = safeText(value).replace(/\D/g, '');
    return digits || null;
  }

  function sanitizeMessage(row) {
    if (!row || typeof row !== 'object' || Array.isArray(row)) return null;
    var id = safeText(row.id).trim();
    if (!id) return null;
    return {
      id: id,
      created_at: safeText(row.created_at),
      updated_at: safeText(row.updated_at),
      name: safeText(row.name),
      whatsapp: sanitizeWhatsapp(row.whatsapp),
      message: safeText(row.message),
      lang: safeText(row.lang),
      status: allowedStatus(row.status) || 'new'
    };
  }

  function readLabelMaps() {
    var labels = {};
    document.querySelectorAll('[data-messages-label]').forEach(function (el) {
      var key = el.getAttribute('data-messages-label') || '';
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

    window.Alpine.data('messagesPage', function () {
      return {
        uiLang: 'en',
        isPreview: false,
        loading: true,
        error: false,
        filter: 'all',
        items: [],
        page: 1,
        perPage: 20,
        hasMore: false,
        selected: null,
        detail: null,
        detailLoading: false,
        detailError: false,
        statusBusy: false,
        updateError: false,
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
          this.load();
          if (window.MutationObserver && document.documentElement) {
            langObserver = new MutationObserver(function () {
              var next = currentLang();
              if (next !== self.uiLang) {
                self.uiLang = next;
                self.$nextTick(function () { self.refreshIcons(); });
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

        fmtDateTime: function (value) { return fmtDateTime(value, this.uiLang); },

        statusLabel: function (status) {
          var value = allowedStatus(status);
          if (!value) return '';
          var keys = { new: 'statusNew', read: 'statusRead', archived: 'statusArchived' };
          return this.label(keys[value]);
        },

        /* daisyUI badge variants keep the three inbox statuses distinct. */
        statusBadge: function (status) {
          switch (allowedStatus(status)) {
            case 'new': return 'border-primary/30 bg-primary/10 text-primary';
            case 'read': return 'border-base-300 bg-base-200 text-base-content/70';
            case 'archived': return 'border-base-300 bg-base-100 text-base-content/50';
            default: return 'border-base-300 bg-base-100 text-base-content/60';
          }
        },

        detailMessage: function () {
          return this.detail || this.selected || {};
        },

        whatsappHref: function () {
          var current = this.detailMessage();
          var digits = current.whatsapp ? safeText(current.whatsapp).replace(/\D/g, '') : '';
          if (!digits) return '';
          var rawMessage = safeText(current.message);
          var snippet = rawMessage.length > 140 ? rawMessage.slice(0, 140) + '…' : rawMessage;
          var template = this.label('whatsappTemplate');
          if (template === 'whatsappTemplate') template = '';
          var shop = (document.body && document.body.getAttribute('data-shop')) || '';
          var text = template
            .split('{name}').join(safeText(current.name))
            .split('{shop}').join(shop)
            .split('{message}').join(snippet);
          return 'https://wa.me/' + digits + '?text=' + encodeURIComponent(text);
        },

        refreshIcons: function () {
          if (window.lucide && typeof window.lucide.createIcons === 'function') {
            window.lucide.createIcons();
          }
        },

        callMessages: function (method, args) {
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

        buildFilters: function () {
          return {
            status: this.filter === 'all' ? '' : this.filter,
            page: this.page,
            perPage: this.perPage
          };
        },

        _syncItem: function (message) {
          if (!message || !message.id) return;
          for (var i = 0; i < this.items.length; i++) {
            if (this.items[i].id !== message.id) continue;
            if (this.filter !== 'all' && message.status !== this.filter) {
              this.items.splice(i, 1);
            } else {
              this.items.splice(i, 1, message);
            }
            return;
          }
        },

        load: function () {
          var self = this;
          var seq = ++loadSeq;
          this.loading = true;
          this.error = false;
          return this.callMessages('messagesList', [this.buildFilters()])
            .then(function (res) {
              if (seq !== loadSeq) return;
              if (res && res.ok && res.data && res.data.ok !== false && Array.isArray(res.data.items)) {
                self.items = res.data.items
                  .map(function (row) { return sanitizeMessage(row); })
                  .filter(function (row) { return !!row; });
                self.hasMore = !!res.data.hasMore;
                var perPage = parseInt(res.data.perPage, 10);
                if (perPage > 0) self.perPage = perPage;
                var page = parseInt(res.data.page, 10);
                if (page > 0) self.page = page;
                self.error = false;
              } else {
                if (res) self.handleAuth(res.status);
                self.error = true;
              }
            })
            .catch(function () {
              if (seq === loadSeq) self.error = true;
            })
            .finally(function () {
              if (seq !== loadSeq) return;
              self.loading = false;
              self.$nextTick(function () { self.refreshIcons(); });
            });
        },

        setFilter: function (status) {
          this.filter = allowedStatus(status) || 'all';
          this.page = 1;
          this.load();
        },

        prevPage: function () {
          if (this.page <= 1 || this.loading) return;
          this.page -= 1;
          this.load();
        },

        nextPage: function () {
          if (!this.hasMore || this.loading) return;
          this.page += 1;
          this.load();
        },

        open: function (target) {
          var self = this;
          var id = target && typeof target === 'object'
            ? safeText(target.id).trim()
            : safeText(target).trim();
          if (!id) return;
          var fromList = null;
          this.items.forEach(function (item) {
            if (item.id === id) fromList = item;
          });
          this.selected = fromList
            || (target && typeof target === 'object' ? sanitizeMessage(target) : null);
          this.detail = null;
          this.detailError = false;
          this.updateError = false;
          this.statusBusy = false;
          this.detailLoading = true;
          var seq = ++detailSeq;
          this.$nextTick(function () {
            var dialog = self.$refs && self.$refs.messageDialog;
            if (dialog && typeof dialog.showModal === 'function' && !dialog.open) {
              try { dialog.showModal(); } catch (e) { /* content still renders */ }
            }
          });
          return this.callMessages('messageDetail', [id])
            .then(function (res) {
              if (seq !== detailSeq) return;
              var message = res && res.ok && res.data && res.data.ok !== false
                ? sanitizeMessage(res.data.message)
                : null;
              if (message) {
                self.detail = message;
                self.selected = message;
                self._syncItem(message);
                self.detailError = false;
              } else {
                var handled = res ? self.handleAuth(res.status) : false;
                if (!handled && !self.selected) self.detailError = true;
              }
            })
            .catch(function () {
              if (seq === detailSeq && !self.selected) self.detailError = true;
            })
            .finally(function () {
              if (seq !== detailSeq) return;
              self.detailLoading = false;
              self.$nextTick(function () { self.refreshIcons(); });
            });
        },

        close: function () {
          var dialog = this.$refs && this.$refs.messageDialog;
          if (dialog && dialog.open && typeof dialog.close === 'function') dialog.close();
        },

        resetDetail: function () {
          detailSeq += 1;
          this.selected = null;
          this.detail = null;
          this.detailLoading = false;
          this.detailError = false;
          this.updateError = false;
          this.statusBusy = false;
        },

        setStatus: function (status) {
          var self = this;
          var next = allowedStatus(status);
          if (!next || this.statusBusy) return;
          var current = this.detailMessage();
          if (!current || !current.id || next === current.status) return;
          this.statusBusy = true;
          this.updateError = false;
          return this.callMessages('messageUpdate', [current.id, { status: next }])
            .then(function (res) {
              if (res && res.ok && res.data && res.data.ok !== false) {
                var fallback = Object.assign({}, self.detailMessage(), { status: next });
                var message = sanitizeMessage(res.data.message) || fallback;
                self.detail = message;
                self.selected = message;
                self._syncItem(message);
                self.updateError = false;
              } else {
                if (res) self.handleAuth(res.status);
                self.updateError = true;
              }
            })
            .catch(function () {
              self.updateError = true;
            })
            .finally(function () {
              self.statusBusy = false;
              self.$nextTick(function () { self.refreshIcons(); });
            });
        }
      };
    });
  });
})();
