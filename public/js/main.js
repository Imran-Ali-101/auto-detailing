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

  /* One storage key for the whole site, public pages and /admin alike. The
     ?lang=es query wins for a single visit, then the saved choice, then the
     server-rendered <html lang>. */
  var LANG_KEY = 'lang';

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
      return value === 'es' || value === 'en' ? value : '';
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

  var previewMeta = document.querySelector('meta[name="gs-preview"]');
  var previewEnabled = !!previewMeta && previewMeta.getAttribute('content') === 'true';

  /* Booking dates follow the shop's calendar day in Tampa, the same clock
     api/index.py validates against, so every visitor sees the exact 14-day
     window the server accepts. */
  var shopDate = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/New_York',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit'
  });

  function shopToday() {
    var parts = shopDate.formatToParts(new Date());
    var pick = function (type) {
      var part = parts.find(function (item) {
        return item.type === type;
      });
      return part ? part.value : '';
    };
    return pick('year') + '-' + pick('month') + '-' + pick('day');
  }

  function isoDateFromStamp(stamp) {
    var date = new Date(stamp);
    var month = date.getUTCMonth() + 1;
    var day = date.getUTCDate();
    return (
      date.getUTCFullYear() +
      '-' +
      (month < 10 ? '0' + month : month) +
      '-' +
      (day < 10 ? '0' + day : day)
    );
  }

  /* Add whole days to a YYYY-MM-DD string without leaving UTC. */
  function addIsoDays(iso, days) {
    var parts = iso.split('-');
    return isoDateFromStamp(
      Date.UTC(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]) + days)
    );
  }

  document.addEventListener('alpine:init', function () {
    Alpine.data('previewNudge', function () {
      return {
        enabled: false,
        open: false,
        blocked: false,
        blockedByDialog: false,
        _timer: null,
        _observer: null,
        _lastTick: 0,
        _accumulated: 0,

        init: function () {
          var meta = document.querySelector('meta[name="gs-preview"]');
          this.enabled = !!meta && meta.getAttribute('content') === 'true';
          if (!this.enabled) return;
          if (this._read('gs_preview_entered') === '1') {
            this.enabled = false;
            return;
          }

          var self = this;
          var idleMeta = document.querySelector('meta[name="gs-preview-idle"]');
          var idleMs = idleMeta ? Number(idleMeta.getAttribute('content')) || 60000 : 60000;
          var shown = this._read('gs_nudge_shown') === '1';
          this._accumulated = Number(this._read('gs_nudge_ms') || 0);
          this._lastTick = Date.now();

          this._timer = window.setInterval(function () {
            if (document.visibilityState !== 'visible') {
              self._lastTick = Date.now();
              return;
            }
            var now = Date.now();
            var delta = now - self._lastTick;
            self._lastTick = now;
            self._accumulated += delta;
            self._write('gs_nudge_ms', String(self._accumulated));
            if (!shown && self._accumulated >= idleMs && !self._otherDialogOpen()) {
              shown = true;
              self._write('gs_nudge_shown', '1');
              self.open = true; /* Auto-open never moves focus. */
              self.blocked = false;
            }
          }, 1000);

          this._flush = function () {
            self._lastTick = Date.now();
            self._write('gs_nudge_ms', String(self._accumulated));
          };
          this._pagehide = function () {
            self._write('gs_nudge_ms', String(self._accumulated));
          };
          this._scroll = function () { self._avoidForms(); };
          this._resize = function () { self._avoidForms(); };
          document.addEventListener('visibilitychange', this._flush);
          window.addEventListener('pagehide', this._pagehide);
          window.addEventListener('scroll', this._scroll, { passive: true });
          window.addEventListener('resize', this._resize);

          this._observer = new MutationObserver(function () {
            self.blockedByDialog = self._otherDialogOpen();
          });
          this._observer.observe(document.body, {
            childList: true,
            subtree: true,
            attributes: true,
            attributeFilter: ['open', 'aria-modal']
          });
          this.blockedByDialog = this._otherDialogOpen();
          this.$nextTick(function () { self._avoidForms(); });
        },

        destroy: function () {
          if (this._timer) window.clearInterval(this._timer);
          if (this._observer) this._observer.disconnect();
          if (this._flush) document.removeEventListener('visibilitychange', this._flush);
          if (this._pagehide) window.removeEventListener('pagehide', this._pagehide);
          if (this._scroll) window.removeEventListener('scroll', this._scroll);
          if (this._resize) window.removeEventListener('resize', this._resize);
        },

        _read: function (key) {
          try { return window.sessionStorage.getItem(key); } catch (e) { return null; }
        },

        _write: function (key, value) {
          try { window.sessionStorage.setItem(key, value); } catch (e) {}
        },

        _otherDialogOpen: function () {
          var card = this.$refs.card;
          return Array.from(document.querySelectorAll('dialog[open], [role="dialog"][aria-modal="true"]')).some(function (el) {
            return el !== card && !el.closest('#preview-nudge');
          });
        },

        /* Keep the docked circle off a visible submit/WhatsApp button or quote card. */
        _avoidForms: function () {
          if (this.open || !this.$refs.circle) {
            this.blocked = false;
            return;
          }
          var r = this.$refs.circle.getBoundingClientRect();
          var hit = false;
          document.querySelectorAll('form button[type="submit"], form input[type="submit"], a[href*="wa.me"], .form-actions a, .form-actions button, .quote-card, footer').forEach(function (el) {
            var style = window.getComputedStyle(el);
            if (style.display === 'none' || style.visibility === 'hidden') return;
            var b = el.getBoundingClientRect();
            if (!b.width || !b.height) return;
            if (!(r.right <= b.left || b.right <= r.left || r.bottom <= b.top || b.bottom <= r.top)) hit = true;
          });
          this.blocked = hit;
        },

        toggle: function () {
          if (this.open) this.close();
          else this.openCard();
        },

        openCard: function () {
          var self = this;
          this.open = true;
          this.$nextTick(function () {
            if (self.$refs.card) self.$refs.card.focus();
          });
        },

        close: function () {
          var self = this;
          if (!this.open) return;
          this.open = false;
          this.$nextTick(function () {
            if (self.$refs.circle) self.$refs.circle.focus();
            self._avoidForms();
          });
        },

        dismiss: function () {
          this._write('gs_nudge_shown', '1');
          this.close();
        },

        enterPreview: function () {
          this._write('gs_preview_entered', '1');
          this._write('gs_preview_mode', 'preview');
          this.enabled = false;
        }
      };
    });
    Alpine.data('mapCard', function () {
      return {
        loaded: false,
        embedUrl: '',
        titleEn: '',
        titleEs: '',
        init: function () {
          this.embedUrl = this.$el.dataset.embedUrl || '';
          this.titleEn = this.$el.dataset.titleEn || 'Map';
          this.titleEs = this.$el.dataset.titleEs || this.titleEn;
          if (this.embedUrl && this.hasConsent()) this.loaded = true;
          var self = this;
          this._onConsent = function (e) {
            if (e && e.detail && e.detail.choice === 'granted' && self.hasConsent()) {
              self.loaded = true;
            }
          };
          document.addEventListener('gs:consent', this._onConsent);
        },
        destroy: function () {
          if (this._onConsent) document.removeEventListener('gs:consent', this._onConsent);
        },
        hasConsent: function () {
          try {
            var v = window.localStorage.getItem('gs_consent');
            var gpc = navigator.globalPrivacyControl === true;
            var dnt = navigator.doNotTrack === '1' || navigator.doNotTrack === 'yes' || window.doNotTrack === '1';
            return v === 'granted' && !gpc && !dnt;
          } catch (e) {
            return false;
          }
        },
        load: function () {
          if (!this.embedUrl) return;
          this.loaded = true;
        },
        title: function () {
          var lang = (document.documentElement.lang || 'en').toLowerCase();
          try {
            var root = Alpine.$data(document.body);
            if (root && root.lang) lang = root.lang;
          } catch (e) {}
          return lang === 'es' ? this.titleEs : this.titleEn;
        }
      };
    });
    Alpine.data('site', function () {
      /* Booking DOM cache: the chips render inside x-for, so avoid a fresh
         querySelector on every evaluation. Kept outside the reactive tree. */
      var bookingRoot = null;

      return {
        lang: initialLang,
        menuOpen: false,
        scrolled: false,
        coating: false,
        coatingStatus: '',

        quote: {
          step: 1,
          vehicle: '',
          service: '',
          min: 0,
          max: 0,
          displayMin: 0,
          displayMax: 0,
          vehicleEn: '',
          vehicleEs: '',
          serviceEn: '',
          serviceEs: '',
          includesEn: '',
          includesEs: '',
          announce: ''
        },
        quoteCfg: {
          phone: '',
          shop: '',
          waEn: '',
          waEs: ''
        },
        _quoteTimer: null,
        packageCfg: {
          phone: '',
          shop: '',
          waEn: '',
          waEs: '',
          onEn: '',
          onEs: '',
          offEn: '',
          offEs: '',
          coatingEn: '',
          coatingEs: ''
        },
        contactForm: {
          name: '',
          whatsapp: '',
          message: '',
          website: '',
          errors: { name: '', whatsapp: '', message: '' },
          status: '',
          tried: false,
          busy: false
        },
        contactCfg: {
          shop: '',
          phone: '',
          email: '',
          waEn: '',
          waEs: '',
          subjectEn: '',
          subjectEs: '',
          nameErrorEn: '',
          nameErrorEs: '',
          whatsappErrorEn: '',
          whatsappErrorEs: '',
          messageErrorEn: '',
          messageErrorEs: '',
          openedEn: '',
          openedEs: '',
          invalidEn: '',
          invalidEs: '',
          sentEn: '',
          sentEs: '',
          sentDemoEn: '',
          sentDemoEs: '',
          sendErrorEn: '',
          sendErrorEs: ''
        },
        booking: {
          service: '',
          vehicle: '',
          location: '',
          date: '',
          time: '',
          name: '',
          phone: '',
          email: '',
          notes: '',
          website: '',
          package: '',
          coating: false,
          busy: false,
          demo: false,
          state: 'form',
          trackingCode: '',
          copied: false,
          errors: {},
          idempotencyKey: ''
        },
        bookingCfg: {
          shop: '',
          phone: '',
          wa: '',
          waSuccessEn: '',
          waSuccessEs: '',
          errors: {
            service: { en: '', es: '' },
            vehicle: { en: '', es: '' },
            location: { en: '', es: '' },
            dateRequired: { en: '', es: '' },
            dateRange: { en: '', es: '' },
            dateClosed: { en: '', es: '' },
            time: { en: '', es: '' },
            name: { en: '', es: '' },
            phone: { en: '', es: '' },
            email: { en: '', es: '' },
            summary: { en: '', es: '' }
          },
          prefill: {
            vehicle: { en: '', es: '' },
            service: { en: '', es: '' },
            package: { en: '', es: '' },
            coating: { en: '', es: '' }
          }
        },
        /* Ids that arrived from a quote or package link. Chips only show
           while the model still matches the id, so changing a select hides
           the stale chip. */
        bookingPicks: {
          vehicle: '',
          service: '',
          package: '',
          coating: false
        },
        bookingMin: '',
        bookingMax: '',
        bookingClosedDays: [],

        /* ---------- Tracking ----------
         * Labels are stored in both languages and resolved with this.lang at
         * call time, so switching the language re-renders them without a
         * reload and without caching a single-language string in state. */
        tracking: {
          code: '',
          busy: false,
          message: '',
          messageKey: '',
          result: null,
          demoCodes: [],
          announce: ''
        },
        trackingCfg: {
          shop: '',
          phone: '',
          wa: '',
          prefix: '',
          waEn: '',
          waEs: '',
          invalidEn: '',
          invalidEs: '',
          notFoundEn: '',
          notFoundEs: '',
          errorEn: '',
          errorEs: ''
        },
        trackingLabels: {
          statuses: [],
          vehicles: {},
          services: {},
          locations: {}
        },

        init: function () {
          var self = this;
          var sync = function () {
            self.scrolled = window.scrollY > 8;
          };

          sync();
          window.addEventListener('scroll', sync, { passive: true });
          window.addEventListener('storage', function (event) {
            if (event.key !== LANG_KEY) return;
            if (event.newValue !== 'en' && event.newValue !== 'es') return;
            if (event.newValue !== self.lang) self.setLang(event.newValue);
          });
          window.addEventListener('resize', function () {
            if (window.innerWidth >= 900) self.menuOpen = false;
          });

          var quoteSection = document.querySelector('[data-quote]');
          if (quoteSection) {
            this.quoteCfg.phone = quoteSection.dataset.phone || '';
            this.quoteCfg.shop = quoteSection.dataset.shop || '';
            this.quoteCfg.waEn = quoteSection.dataset.waEn || '';
            this.quoteCfg.waEs = quoteSection.dataset.waEs || '';
          }

          var packageSection = document.querySelector('[data-packages]');
          if (packageSection) {
            var pkg = packageSection.dataset;
            this.packageCfg.phone = pkg.phone || '';
            this.packageCfg.shop = pkg.shop || '';
            this.packageCfg.waEn = pkg.waEn || '';
            this.packageCfg.waEs = pkg.waEs || '';
            this.packageCfg.onEn = pkg.onEn || '';
            this.packageCfg.onEs = pkg.onEs || '';
            this.packageCfg.offEn = pkg.offEn || '';
            this.packageCfg.offEs = pkg.offEs || '';
            this.packageCfg.coatingEn = pkg.coatingEn || '';
            this.packageCfg.coatingEs = pkg.coatingEs || '';
          }

          var contactSection = document.querySelector('[data-contact-form]');
          if (contactSection) {
            var cf = contactSection.dataset;
            this.contactCfg.shop = cf.shop || '';
            this.contactCfg.phone = cf.phone || '';
            this.contactCfg.email = cf.email || '';
            this.contactCfg.waEn = cf.waEn || '';
            this.contactCfg.waEs = cf.waEs || '';
            this.contactCfg.subjectEn = cf.subjectEn || '';
            this.contactCfg.subjectEs = cf.subjectEs || '';
            this.contactCfg.nameErrorEn = cf.nameErrorEn || '';
            this.contactCfg.nameErrorEs = cf.nameErrorEs || '';
            this.contactCfg.whatsappErrorEn = cf.whatsappErrorEn || '';
            this.contactCfg.whatsappErrorEs = cf.whatsappErrorEs || '';
            this.contactCfg.messageErrorEn = cf.messageErrorEn || '';
            this.contactCfg.messageErrorEs = cf.messageErrorEs || '';
            this.contactCfg.openedEn = cf.openedEn || '';
            this.contactCfg.openedEs = cf.openedEs || '';
            this.contactCfg.invalidEn = cf.invalidEn || '';
            this.contactCfg.invalidEs = cf.invalidEs || '';
            this.contactCfg.sentEn = cf.sentEn || '';
            this.contactCfg.sentEs = cf.sentEs || '';
            this.contactCfg.sentDemoEn = cf.sentDemoEn || '';
            this.contactCfg.sentDemoEs = cf.sentDemoEs || '';
            this.contactCfg.sendErrorEn = cf.sendErrorEn || '';
            this.contactCfg.sendErrorEs = cf.sendErrorEs || '';
          }

          this.initReviewsSwiper();
          this.initFaq();
          this.initMapLang();
          this.bookingInit();
          if (document.querySelector('[data-tracking]')) this.trackingInit();
        },

        toggleMenu: function () {
          this.menuOpen = !this.menuOpen;

          if (this.menuOpen) {
            var first = document.querySelector('#site-nav a, #site-nav button');
            if (first) {
              setTimeout(function () {
                first.focus();
              }, 60);
            }
          }
        },

        closeMenu: function (returnFocus) {
          if (!this.menuOpen) return;
          this.menuOpen = false;

          if (returnFocus) {
            var button = document.querySelector('.menu-btn');
            if (button) button.focus();
          }
        },

        setLang: function (lang) {
          lang = lang === 'es' ? 'es' : 'en';
          this.lang = lang;
          document.documentElement.lang = lang;
          rememberLang(lang);
          applyLanguage(lang);
          document.documentElement.classList.remove('lang-pending');
          document.querySelectorAll('.booking-form select option[data-name-en]').forEach(function (option) {
            var label = lang === 'es' ? option.dataset.nameEs : option.dataset.nameEn;
            if (label) option.textContent = label;
          });
          /* Errors are stored as keys, so the messages only need a re-render.
             Validating again keeps the same keys and drops any field the
             visitor has already corrected. */
          if (Object.keys(this.booking.errors).length) this.bookingValidate();
          /* The tracking message is bound straight to the panel copy, so keep
             its key and rebuild it in the new language. */
          if (this.tracking.messageKey) this.trackingSetMessage(this.tracking.messageKey);
          document.dispatchEvent(new CustomEvent('site:lang', { detail: lang }));
          if (this.contactForm.tried) this.contactValidate();
          this.contactForm.status = '';
          this.quote.announce = '';
          if (this.coatingStatus) {
            this.coatingStatus = this.coating
              ? lang === 'es'
                ? this.packageCfg.onEs
                : this.packageCfg.onEn
              : lang === 'es'
                ? this.packageCfg.offEs
                : this.packageCfg.offEn;
          }
        },

        initReviewsSwiper: function () {
          if (!window.Swiper) return;
          var shell = document.querySelector('[data-reviews]');
          if (!shell) return;

          var swiperEl = shell.querySelector('[data-swiper="reviews"]');
          if (!swiperEl || swiperEl.dataset.swiperReady) return;

          var self = this;
          var swiper = new window.Swiper(swiperEl, {
            slidesPerView: 1,
            spaceBetween: 16,
            grabCursor: true,
            loop: true,
            allowSlidePrev: true,
            allowSlideNext: true,
            navigation: {
              prevEl: shell.querySelector('.review-prev'),
              nextEl: shell.querySelector('.review-next')
            },
            pagination: {
              el: shell.querySelector('.review-pagination'),
              clickable: true,
              bulletClass: 'swiper-pagination-bullet',
              bulletActiveClass: 'swiper-pagination-bullet-active'
            },
            breakpoints: {
              900: { spaceBetween: 24 }
            },
            on: {
              slideChange: function () {
                var idx = this.realIndex + 1;
                self.updateReviewButtons(idx, this.slides.length);
              }
            }
          });
          swiperEl.dataset.swiperReady = 'true';

          var prevBtn = shell.querySelector('.review-prev');
          var nextBtn = shell.querySelector('.review-next');
          if (prevBtn && nextBtn) {
            var total = swiperEl.querySelectorAll('.swiper-slide').length;
            this.updateReviewButtons(1, total);
            prevBtn.addEventListener('click', function () { swiper.slidePrev(); });
            nextBtn.addEventListener('click', function () { swiper.slideNext(); });
          }
        },

        updateReviewButtons: function (idx, total) {
          var shell = document.querySelector('[data-reviews]');
          if (!shell) return;
          var prevBtn = shell.querySelector('.review-prev');
          var nextBtn = shell.querySelector('.review-next');
          if (!prevBtn || !nextBtn) return;
          var lang = this.lang;
          var prevLabel = lang === 'es' ? prevBtn.dataset.ariaEs : prevBtn.dataset.ariaEn;
          var nextLabel = lang === 'es' ? nextBtn.dataset.ariaEs : nextBtn.dataset.ariaEn;
          prevBtn.setAttribute('aria-label', prevLabel + ' ' + idx + ' ' + (lang === 'es' ? 'de' : 'of') + ' ' + total);
          nextBtn.setAttribute('aria-label', nextLabel + ' ' + idx + ' ' + (lang === 'es' ? 'de' : 'of') + ' ' + total);
        },

        initFaq: function () {
          var self = this;
          document.querySelectorAll('.faq-item').forEach(function (item) {
            var summary = item.querySelector('summary');
            if (!summary) return;
            summary.addEventListener('click', function (e) {
              if (item.open) return;
              var all = document.querySelectorAll('.faq-item[open]');
              all.forEach(function (openItem) {
                if (openItem !== item) openItem.open = false;
              });
            });
          });
        },

        initMapLang: function () {
          var self = this;
          var iframe = document.querySelector('.area-map');
          if (!iframe) return;
          var update = function () {
            var title = self.lang === 'es' ? iframe.dataset.titleEs : iframe.dataset.titleEn;
            iframe.title = title;
          };
          update();
          var oldSetLang = this.setLang;
          this.setLang = function (lang) {
            oldSetLang.call(this, lang);
            update();
          };
        },

        /* ---------- Quick quote ---------- */

        quoteSelectVehicle: function (id, element) {
          var self = this;
          window.clearTimeout(this._quoteTimer);

          if (this.quote.vehicle !== id) {
            this.quote.service = '';
            this.quote.serviceEn = '';
            this.quote.serviceEs = '';
            this.quote.includesEn = '';
            this.quote.includesEs = '';
            this.quote.min = 0;
            this.quote.max = 0;
            this.quote.displayMin = 0;
            this.quote.displayMax = 0;
          }

          if (!this.quote.vehicle) {
            document.dispatchEvent(new CustomEvent('site:quote-start'));
          }
          this.quote.vehicle = id;
          this.quote.vehicleEn = element.dataset.nameEn || '';
          this.quote.vehicleEs = element.dataset.nameEs || '';

          this._quoteTimer = window.setTimeout(function () {
            self.quoteGoTo(2);
          }, 200);
        },

        quoteSelectService: function (id, element) {
          var self = this;
          window.clearTimeout(this._quoteTimer);

          this.quote.service = id;
          this.quote.serviceEn = element.dataset.nameEn || '';
          this.quote.serviceEs = element.dataset.nameEs || '';
          this.quote.includesEn = element.dataset.includesEn || '';
          this.quote.includesEs = element.dataset.includesEs || '';
          this.quote.min = Number(element.dataset[this.quote.vehicle + 'Min']) || 0;
          this.quote.max = Number(element.dataset[this.quote.vehicle + 'Max']) || 0;
          this.quote.displayMin = 0;
          this.quote.displayMax = 0;

          this._quoteTimer = window.setTimeout(function () {
            self.quoteGoTo(3);
          }, 200);
        },

        quoteBack: function () {
          if (this.quote.step > 1) this.quoteGoTo(this.quote.step - 1);
        },

        quoteGoTo: function (step) {
          var self = this;
          window.clearTimeout(this._quoteTimer);
          this.quote.step = step;

          if (step === 3 && this.quote.vehicle && this.quote.service) {
            document.dispatchEvent(new CustomEvent('site:quote-result', {
              detail: { vehicle: this.quote.vehicle, service: this.quote.service }
            }));
          }

          this.$nextTick(function () {
            self.quoteAnimateStep(step);

            var heading = self.$refs['quoteHeading' + step];
            var label = self.$refs.quoteStepLabel;
            self.quote.announce =
              (label ? label.textContent.trim() : '') +
              '. ' +
              (heading ? heading.textContent.trim() : '');

            /* Wait for x-show to write display before moving focus. */
            window.setTimeout(function () {
              if (heading) heading.focus();
              self.quoteEnsureVisible();
            }, 60);
          });
        },

        /* Keep the full card, including the action buttons, above the fixed
           mobile bar after a taller step appears. */
        quoteEnsureVisible: function () {
          var card = this.$refs.quoteCard;
          if (!card) return;

          var bar = document.querySelector('.mobile-bar');
          var barHeight =
            bar && window.getComputedStyle(bar).display !== 'none' ? bar.offsetHeight : 0;
          var limit = window.innerHeight - barHeight - 12;
          var overshoot = card.getBoundingClientRect().bottom - limit;

          if (overshoot > 0) {
            window.scrollBy({
              top: overshoot,
              left: 0,
              behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches
                ? 'auto'
                : 'smooth'
            });
          }
        },

        quoteAnimateStep: function (step) {
          if (step === 3) this.quoteCountPrice();

          if (!window.gsap) return;
          if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

          var panel = this.$refs['quoteStep' + step];
          if (!panel) return;

          window.gsap.fromTo(
            panel,
            { opacity: 0, y: 16 },
            {
              opacity: 1,
              y: 0,
              duration: 0.42,
              ease: 'power2.out',
              clearProps: 'transform,opacity'
            }
          );
        },

        quoteCountPrice: function () {
          var self = this;
          var min = this.quote.min;
          var max = this.quote.max;

          if (
            !window.gsap ||
            window.matchMedia('(prefers-reduced-motion: reduce)').matches
          ) {
            this.quote.displayMin = min;
            this.quote.displayMax = max;
            return;
          }

          var proxy = { min: 0, max: 0 };
          window.gsap.to(proxy, {
            min: min,
            max: max,
            duration: 0.8,
            ease: 'power2.out',
            overwrite: true,
            onUpdate: function () {
              self.quote.displayMin = Math.round(proxy.min);
              self.quote.displayMax = Math.round(proxy.max);
            },
            onComplete: function () {
              self.quote.displayMin = min;
              self.quote.displayMax = max;
            }
          });
        },

        quoteVehicleLabel: function () {
          return this.lang === 'es' ? this.quote.vehicleEs : this.quote.vehicleEn;
        },

        quoteServiceLabel: function () {
          return this.lang === 'es' ? this.quote.serviceEs : this.quote.serviceEn;
        },

        quoteServiceIncludes: function () {
          return this.lang === 'es' ? this.quote.includesEs : this.quote.includesEn;
        },

        /* Spanish common nouns stay lowercase inside a sentence, but acronyms
           such as SUV keep their capitals. */
        quoteMessageLabel: function (value) {
          if (this.lang !== 'es' || !value) return value;
          if (value === value.toUpperCase()) return value;
          return value.charAt(0).toLowerCase() + value.slice(1);
        },

        quoteBookHref: function () {
          if (!this.quote.vehicle || !this.quote.service) return 'booking.html';

          return (
            'booking.html?vehicle=' +
            encodeURIComponent(this.quote.vehicle) +
            '&service=' +
            encodeURIComponent(this.quote.service)
          );
        },

        quoteWhatsAppHref: function () {
          var fallback = 'https://wa.me/' + this.quoteCfg.phone;
          var template = this.lang === 'es' ? this.quoteCfg.waEs : this.quoteCfg.waEn;

          if (!template || !this.quote.vehicle || !this.quote.service) {
            return fallback;
          }

          var message = template
            .replace(/\{shop\}/g, this.quoteCfg.shop)
            .replace(/\{service\}/g, this.quoteMessageLabel(this.quoteServiceLabel()))
            .replace(/\{vehicle\}/g, this.quoteMessageLabel(this.quoteVehicleLabel()))
            .replace(/\{min\}/g, this.quote.min)
            .replace(/\{max\}/g, this.quote.max);

          return fallback + '?text=' + encodeURIComponent(message);
        },

        /* ---------- Packages ---------- */

        packageSetCoating: function () {
          var self = this;
          var cfg = this.packageCfg;
          this.coating = !this.coating;

          this.coatingStatus = this.coating
            ? this.lang === 'es'
              ? cfg.onEs
              : cfg.onEn
            : this.lang === 'es'
              ? cfg.offEs
              : cfg.offEn;

          this.$nextTick(function () {
            if (!window.gsap) return;
            if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

            var section = document.querySelector('[data-packages]');
            if (!section) return;

            window.gsap.fromTo(
              section.querySelectorAll('.package-price-amount'),
              { y: 4, opacity: 0.35 },
              {
                y: 0,
                opacity: 1,
                duration: 0.26,
                stagger: 0.04,
                ease: 'power2.out',
                clearProps: 'transform,opacity'
              }
            );
          });
        },

        packageCard: function (element) {
          return element.closest('.package-card');
        },

        packageCardName: function (element) {
          var card = this.packageCard(element);
          if (!card) return '';
          return this.lang === 'es' ? card.dataset.packageEs : card.dataset.packageEn;
        },

        packagePrice: function (element) {
          return '$' + (this.coating ? element.dataset.coatingPrice : element.dataset.basePrice);
        },

        packageLine: function (element) {
          if (this.coating) {
            return this.lang === 'es' ? element.dataset.coatingEs : element.dataset.coatingEn;
          }
          return this.lang === 'es' ? element.dataset.baseEs : element.dataset.baseEn;
        },

        packageBookHref: function (element) {
          var card = this.packageCard(element);
          if (!card) return 'booking.html';
          return (
            'booking.html?package=' +
            encodeURIComponent(card.dataset.packageId) +
            (this.coating ? '&coating=1' : '')
          );
        },

        packageBookAria: function (element) {
          var name = this.packageCardName(element);
          return this.lang === 'es'
            ? 'Reservar el paquete ' + name
            : 'Book the ' + name + ' package';
        },

        packageWhatsAppAria: function (element) {
          var name = this.packageCardName(element);
          return this.lang === 'es'
            ? 'Preguntar por el paquete ' + name + ' por WhatsApp'
            : 'Ask about the ' + name + ' package on WhatsApp';
        },

        packageWhatsAppHref: function (element) {
          var fallback = 'https://wa.me/' + this.packageCfg.phone;
          var card = this.packageCard(element);
          var cfg = this.packageCfg;
          var template = this.lang === 'es' ? cfg.waEs : cfg.waEn;

          if (!card || !template) return fallback;

          var name = this.lang === 'es' ? card.dataset.packageEs : card.dataset.packageEn;
          var price = '$' + (this.coating ? card.dataset.coatingPrice : card.dataset.basePrice);
          var label = this.coating
            ? name + (this.lang === 'es' ? cfg.coatingEs : cfg.coatingEn)
            : name;

          var message = template
            .replace(/\{shop\}/g, cfg.shop)
            .replace(/\{package\}/g, label)
            .replace(/\{price\}/g, price);

          return fallback + '?text=' + encodeURIComponent(message);
        },

        /* ---------- Contact form ----------
         * Nothing is sent from the page. A valid submit opens WhatsApp with
         * the message ready to send; the mailto link is the second option. */
        contactError: function (field) {
          return this.contactForm.tried ? this.contactForm.errors[field] : '';
        },

        contactInvalid: function (field) {
          return this.contactForm.tried && this.contactForm.errors[field] ? 'true' : 'false';
        },

        contactValidate: function () {
          var spanish = this.lang === 'es';
          var cfg = this.contactCfg;
          var form = this.contactForm;
          var whatsappDigits = (form.whatsapp || '').replace(/\D/g, '');

          form.errors.name = form.name.trim()
            ? ''
            : spanish
              ? cfg.nameErrorEs
              : cfg.nameErrorEn;
          form.errors.whatsapp = whatsappDigits.length >= 7 && whatsappDigits.length <= 15
            ? ''
            : spanish
              ? cfg.whatsappErrorEs
              : cfg.whatsappErrorEn;
          form.errors.message = form.message.trim().length >= 10
            ? ''
            : spanish
              ? cfg.messageErrorEs
              : cfg.messageErrorEn;
          form.tried = true;

          return !form.errors.name && !form.errors.whatsapp && !form.errors.message;
        },

        contactWhatsApp: function () {
          var form = this.contactForm;
          var cfg = this.contactCfg;
          var spanish = this.lang === 'es';

          if (!this.contactValidate()) {
            form.status = spanish ? cfg.invalidEs : cfg.invalidEn;
            var field = document.getElementById(
              form.errors.name ? 'contact-name' : (form.errors.whatsapp ? 'contact-whatsapp' : 'contact-message')
            );
            if (field) field.focus();
            return;
          }

          var template = spanish ? cfg.waEs : cfg.waEn;
          var message = template
            .replace(/\{shop\}/g, cfg.shop)
            .replace(/\{name\}/g, form.name.trim())
            .replace(/\{message\}/g, form.message.trim());

          window.open(
            'https://wa.me/' + cfg.phone + '?text=' + encodeURIComponent(message),
            '_blank',
            'noopener'
          );
          form.status = spanish ? cfg.openedEs : cfg.openedEn;
        },

        contactSubmit: function () {
          var self = this;
          var form = this.contactForm;
          var cfg = this.contactCfg;
          var spanish = this.lang === 'es';

          if (form.busy) return;

          if (!this.contactValidate()) {
            form.status = spanish ? cfg.invalidEs : cfg.invalidEn;
            var field = document.getElementById(
              form.errors.name ? 'contact-name' : (form.errors.whatsapp ? 'contact-whatsapp' : 'contact-message')
            );
            if (field) field.focus();
            return;
          }

          form.busy = true;

          var website = '';
          var formEl = document.querySelector('[data-contact-form]');
          if (formEl) {
            var honeypot = formEl.querySelector('input[name="website"]');
            if (honeypot) website = honeypot.value || '';
          }

          var payload = {
            name: form.name.trim(),
            whatsapp: form.whatsapp.trim(),
            message: form.message.trim(),
            lang: this.lang,
            website: website
          };

          fetch('/api/contact', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
          })
            .then(function (response) {
              return response.json().catch(function () {
                return {};
              }).then(function (data) {
                return { ok: response.ok, data: data && typeof data === 'object' ? data : {} };
              });
            })
            .then(function (result) {
              if (result.ok && result.data && result.data.ok) {
                form.status = result.data.demo
                  ? (spanish ? cfg.sentDemoEs : cfg.sentDemoEn)
                  : (spanish ? cfg.sentEs : cfg.sentEn);
                form.message = '';
                form.errors.message = '';
                form.tried = false;
                if (formEl) {
                  var honeypot = formEl.querySelector('input[name="website"]');
                  if (honeypot) honeypot.value = '';
                }
              } else {
                form.status = spanish ? cfg.sendErrorEs : cfg.sendErrorEn;
              }
            })
            .catch(function () {
              form.status = spanish ? cfg.sendErrorEs : cfg.sendErrorEn;
            })
            .then(function () {
              form.busy = false;
            });
        },

        contactMailto: function () {
          var cfg = this.contactCfg;
          var form = this.contactForm;
          var spanish = this.lang === 'es';
          var subject = (spanish ? cfg.subjectEs : cfg.subjectEn).replace(/\{shop\}/g, cfg.shop);
          var body = [form.name.trim(), form.message.trim()].filter(Boolean).join('\n\n');

          return (
            'mailto:' +
            cfg.email +
            '?subject=' +
            encodeURIComponent(subject) +
            '&body=' +
            encodeURIComponent(body)
          );
        },

        /* ---------- Booking ----------
         * The form posts to /api/bookings. Nothing is written from the browser
         * until the endpoint answers { ok: true }; errors never echo the
         * server response back to the visitor. */

        bookingNewKey: function () {
          if (window.crypto && typeof window.crypto.randomUUID === 'function') {
            return window.crypto.randomUUID();
          }
          return 'bk-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10);
        },

        bookingInit: function () {
          var card = document.querySelector('[data-booking]');
          if (!card) return;

          bookingRoot = card;
          var data = card.dataset;
          var cfg = this.bookingCfg;
          var self = this;

          var pair = function (target, base) {
            target.en = data[base + 'En'] || '';
            target.es = data[base + 'Es'] || '';
          };

          cfg.shop = data.shop || '';
          cfg.phone = data.phone || '';
          cfg.wa = data.wa || '';
          cfg.waSuccessEn = data.waSuccessEn || '';
          cfg.waSuccessEs = data.waSuccessEs || '';

          pair(cfg.errors.service, 'serviceError');
          pair(cfg.errors.vehicle, 'vehicleError');
          pair(cfg.errors.location, 'locationError');
          pair(cfg.errors.dateRequired, 'dateRequired');
          pair(cfg.errors.dateRange, 'dateRange');
          pair(cfg.errors.dateClosed, 'dateClosed');
          pair(cfg.errors.time, 'timeError');
          pair(cfg.errors.name, 'nameError');
          pair(cfg.errors.phone, 'phoneError');
          pair(cfg.errors.email, 'emailError');
          pair(cfg.errors.summary, 'summary');

          pair(cfg.prefill.vehicle, 'prefillVehicle');
          pair(cfg.prefill.service, 'prefillService');
          pair(cfg.prefill.package, 'prefillPackage');
          pair(cfg.prefill.coating, 'prefillCoating');

          this.booking.idempotencyKey = this.bookingNewKey();

          this.bookingClosedDays = [];
          card.querySelectorAll('.booking-hours-data [data-weekdays]').forEach(function (span) {
            if (span.dataset.closed !== 'true') return;
            (span.dataset.weekdays || '').split(',').forEach(function (part) {
              var weekday = parseInt(part, 10);
              if (isNaN(weekday) || weekday < 0 || weekday > 6) return;
              if (self.bookingClosedDays.indexOf(weekday) === -1) {
                self.bookingClosedDays.push(weekday);
              }
            });
          });

          var today = shopToday();
          this.bookingMin = today;
          this.bookingMax = addIsoDays(today, 13);

          var params = new URLSearchParams(window.location.search);
          var service = params.get('service') || '';
          var vehicle = params.get('vehicle') || '';
          var packageId = params.get('package') || '';
          var coating = params.get('coating') || '';

          if (service && this.bookingOptionLabel('booking-service', service)) {
            this.booking.service = service;
            this.bookingPicks.service = service;
          }
          if (vehicle && this.bookingOptionLabel('booking-vehicle', vehicle)) {
            this.booking.vehicle = vehicle;
            this.bookingPicks.vehicle = vehicle;
          }
          if (packageId && this.bookingPackageLabel(packageId)) {
            this.booking.package = packageId;
            this.bookingPicks.package = packageId;
          }
          if (coating === '1' || coating === 'true') {
            this.booking.coating = true;
            this.bookingPicks.coating = true;
          }

          /* The selects always show one option, so the model has to agree
             with what the visitor reads. No chip for these defaults. */
          var serviceSelect = document.getElementById('booking-service');
          if (!this.booking.service && serviceSelect && serviceSelect.options.length) {
            this.booking.service = serviceSelect.options[0].value;
          }

          var vehicleSelect = document.getElementById('booking-vehicle');
          if (!this.booking.vehicle && vehicleSelect && vehicleSelect.options.length) {
            this.booking.vehicle = vehicleSelect.options[0].value;
          }
        },

        /* Option label in the current language, looked up by value. */
        bookingOptionLabel: function (selectId, value) {
          var select = document.getElementById(selectId);
          if (!select || !value) return '';

          var option = null;
          Array.prototype.forEach.call(select.options, function (item) {
            if (item.value === value) option = item;
          });
          if (!option) return '';

          var name = this.lang === 'es' ? option.dataset.nameEs : option.dataset.nameEn;
          return name || option.textContent.trim();
        },

        bookingPackageLabel: function (id) {
          if (!bookingRoot || !id) return '';

          var label = '';
          var spanish = this.lang === 'es';
          bookingRoot.querySelectorAll('.booking-package-data [data-package-id]').forEach(function (span) {
            if (span.getAttribute('data-package-id') !== id) return;
            label = (spanish ? span.dataset.nameEs : span.dataset.nameEn) || '';
          });
          return label;
        },

        bookingTimeLabel: function (id) {
          if (!id) return '';

          var input = document.querySelector('input[name="booking-time"][value="' + id + '"]');
          if (!input) return '';

          var radio = input.closest('.booking-radio');
          var title = radio ? radio.querySelector('.booking-radio-title') : null;
          return title ? title.textContent.trim() : '';
        },

        bookingPrefill: function () {
          var picks = this.bookingPicks;
          var b = this.booking;
          var cfg = this.bookingCfg;
          var lang = this.lang;
          var chips = [];

          if (picks.vehicle && b.vehicle === picks.vehicle) {
            var vehicleLabel = this.bookingOptionLabel('booking-vehicle', picks.vehicle);
            if (vehicleLabel) chips.push(cfg.prefill.vehicle[lang] + ': ' + vehicleLabel);
          }
          if (picks.service && b.service === picks.service) {
            var serviceLabel = this.bookingOptionLabel('booking-service', picks.service);
            if (serviceLabel) chips.push(cfg.prefill.service[lang] + ': ' + serviceLabel);
          }
          if (picks.package && b.package === picks.package) {
            var packageLabel = this.bookingPackageLabel(picks.package);
            if (packageLabel) chips.push(cfg.prefill.package[lang] + ': ' + packageLabel);
          }
          if (picks.coating && b.coating) {
            chips.push(cfg.prefill.coating[lang]);
          }

          return chips;
        },

        bookingError: function (field) {
          var key = this.booking.errors[field];
          if (!key) return '';

          var messages = this.bookingCfg.errors[key];
          if (!messages) return '';
          return this.lang === 'es' ? messages.es : messages.en;
        },

        bookingInvalid: function (field) {
          return this.booking.errors[field] ? 'true' : 'false';
        },

        bookingStatus: function () {
          if (!Object.keys(this.booking.errors).length) return '';
          var summary = this.bookingCfg.errors.summary;
          return this.lang === 'es' ? summary.es : summary.en;
        },

        /* Errors are stored as config keys ('dateRange'), so switching the
           language re-renders the right message without losing the state. */
        bookingValidate: function () {
          var b = this.booking;
          var errors = {};
          var match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(b.date);

          if (!b.service) errors.service = 'service';
          if (!b.vehicle) errors.vehicle = 'vehicle';
          if (!b.location) errors.location = 'location';

          if (!b.date) {
            errors.date = 'dateRequired';
          } else if (!match) {
            errors.date = 'dateRange';
          } else {
            var year = Number(match[1]);
            var month = Number(match[2]);
            var day = Number(match[3]);
            /* UTC midnight keeps the calendar weekday identical in every
               visitor timezone and matches the server's date stamps. */
            var parsed = new Date(Date.UTC(year, month - 1, day));
            var real =
              parsed.getUTCFullYear() === year &&
              parsed.getUTCMonth() === month - 1 &&
              parsed.getUTCDate() === day;

            if (!real) {
              errors.date = 'dateRange';
            } else if (b.date < this.bookingMin || b.date > this.bookingMax) {
              errors.date = 'dateRange';
            } else if (this.bookingClosedDays.indexOf(parsed.getUTCDay()) !== -1) {
              errors.date = 'dateClosed';
            }
          }

          if (!b.time) errors.time = 'time';
          if (!b.name.trim()) errors.name = 'name';

          /* Same rule as api/index.py: length, allowed characters, 10 digits. */
          var phone = b.phone.trim();
          if (
            phone.length < 7 ||
            phone.length > 20 ||
            !/^[0-9+\-(). ]+$/.test(phone) ||
            phone.replace(/[^0-9]/g, '').length < 10
          ) {
            errors.phone = 'phone';
          }

          if (b.email.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(b.email.trim())) {
            errors.email = 'email';
          }

          b.errors = errors;
          return Object.keys(errors).length === 0;
        },

        bookingFocusFirst: function () {
          var order = ['service', 'vehicle', 'location', 'date', 'time', 'name', 'phone', 'email'];

          for (var i = 0; i < order.length; i++) {
            var field = order[i];
            if (!this.booking.errors[field]) continue;

            var target = null;
            if (field === 'location') {
              target = document.querySelector('input[name="booking-location"]');
            } else if (field === 'time') {
              target = document.querySelector('input[name="booking-time"]');
            } else {
              target = document.getElementById('booking-' + field);
            }

            if (target) {
              target.focus();
              return;
            }
          }
        },

        bookingSubmit: function () {
          var self = this;
          var b = this.booking;
          if (b.busy) return;

          if (!this.bookingValidate()) {
            this.bookingFocusFirst();
            return;
          }

          b.busy = true;

          var payload = {
            name: b.name.trim(),
            phone: b.phone.trim(),
            email: b.email.trim(),
            vehicle: b.vehicle,
            service: b.service,
            package: b.package,
            coating: b.coating,
            locationType: b.location,
            preferredDate: b.date,
            timeWindow: b.time,
            notes: b.notes.trim(),
            lang: this.lang,
            website: b.website,
            idempotencyKey: b.idempotencyKey
          };

          var visitorId = window.GSAnalytics && typeof window.GSAnalytics.visitorId === 'function'
            ? window.GSAnalytics.visitorId()
            : '';
          if (visitorId) payload.visitor_id = visitorId;

          var pixel = window.GSPixel;
          var fbEventId = (pixel && typeof pixel.eventId === 'function' && pixel.eventId()) || '';
          if (!fbEventId) {
            if (window.crypto && typeof window.crypto.randomUUID === 'function') {
              fbEventId = window.crypto.randomUUID();
            } else {
              fbEventId = 'gs-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10);
            }
          }
          payload.fb_event_id = fbEventId;
          var marketingConsent = false;
          try {
            var _gsConsent = window.localStorage.getItem('gs_consent');
            var _gpc = navigator.globalPrivacyControl === true;
            var _dnt = navigator.doNotTrack === '1' || navigator.doNotTrack === 'yes' || window.doNotTrack === '1';
            marketingConsent = _gsConsent === 'granted' && !_gpc && !_dnt;
          } catch (e) {
            marketingConsent = false;
          }
          payload.marketing_consent = marketingConsent;
          if (pixel && typeof pixel.fbp === 'function') {
            var fbp = pixel.fbp();
            if (fbp) payload.fbp = fbp;
          }
          if (pixel && typeof pixel.fbc === 'function') {
            var fbc = pixel.fbc();
            if (fbc) payload.fbc = fbc;
          }

          fetch('/api/bookings', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
          })
            .then(function (response) {
              /* Read the JSON even on a 400, but never trust the body. */
              return response.json().then(
                function (body) {
                  return { ok: response.ok, data: body && typeof body === 'object' ? body : {} };
                },
                function () {
                  return { ok: response.ok, data: {} };
                }
              );
            })
            .then(function (result) {
              if (result.ok && result.data.ok) {
                b.demo = !!result.data.demo;
                b.trackingCode = result.data.tracking_code || '';
                b.copied = false;
                b.state = 'done';
                self.bookingAnnounceSuccess();
                document.dispatchEvent(new CustomEvent('site:booking-submit', {
                  detail: {
                    trackingCode: b.trackingCode,
                    demo: b.demo,
                    eventId: fbEventId
                  }
                }));
              } else {
                b.state = 'error';
              }
            })
            .catch(function () {
              b.state = 'error';
            })
            .then(function () {
              b.busy = false;
            });
        },

        /* The form is replaced by the success panel; move focus to its
           heading so the swap is announced and the keyboard lands somewhere
           sensible. tabindex="-1" on the heading makes it focusable, and the
           retry covers x-show painting after the next frame. */
        bookingAnnounceSuccess: function () {
          var attempts = 0;

          var focusHeading = function () {
            var heading = document.querySelector('.booking-success .booking-result-title');
            if (!heading) return;

            heading.focus();
            attempts += 1;
            if (document.activeElement !== heading && attempts < 6) {
              window.requestAnimationFrame(focusHeading);
            }
          };

          this.$nextTick(function () {
            window.requestAnimationFrame(focusHeading);
          });
        },

        bookingWhatsAppHref: function () {
          var cfg = this.bookingCfg;
          var b = this.booking;
          var fallback = 'https://wa.me/' + cfg.wa;
          var template = this.lang === 'es' ? cfg.waSuccessEs : cfg.waSuccessEn;
          if (!template) return fallback;

          var date = '';
          var match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(b.date);
          if (match) {
            date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]))
              .toLocaleDateString(this.lang === 'es' ? 'es-US' : 'en-US', {
                month: 'short',
                day: 'numeric'
              });
          }

          var message = template
            .replace(/\{shop\}/g, cfg.shop)
            .replace(/\{service\}/g, this.bookingOptionLabel('booking-service', b.service))
            .replace(/\{vehicle\}/g, this.bookingOptionLabel('booking-vehicle', b.vehicle))
            .replace(/\{date\}/g, date)
            .replace(/\{window\}/g, this.bookingTimeLabel(b.time))
            .replace(/\{code\}/g, b.trackingCode);

          return fallback + '?text=' + encodeURIComponent(message);
        },

        /* Clipboard first, hidden textarea second. Either way the button reads
           Copied for two seconds, and a fresh copy restarts that clock. */
        bookingCopyCode: function () {
          var code = this.booking.trackingCode;
          if (!code) return;

          var self = this;
          var copied = function () {
            self.booking.copied = true;
            window.clearTimeout(self._bookingCopyTimer);
            self._bookingCopyTimer = window.setTimeout(function () {
              self.booking.copied = false;
            }, 2000);
          };
          var fallback = function () {
            var area = document.createElement('textarea');
            area.value = code;
            area.setAttribute('readonly', '');
            area.style.position = 'fixed';
            area.style.top = '-1000px';
            area.style.opacity = '0';
            document.body.appendChild(area);
            area.select();
            try {
              document.execCommand('copy');
            } catch (error) {
              /* The code is still on screen to select by hand. */
            }
            document.body.removeChild(area);
            copied();
          };

          if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(code).then(copied, fallback);
          } else {
            fallback();
          }
        },

        bookingReset: function () {
          this.booking.state = 'form';
          this.booking.demo = false;
          this.booking.trackingCode = '';
          this.booking.copied = false;
          this.booking.errors = {};
          this.booking.idempotencyKey = this.bookingNewKey();
          window.clearTimeout(this._bookingCopyTimer);
        },

        /* ---------- Tracking ---------- */

        trackingInit: function () {
          var card = document.querySelector('[data-tracking]');
          if (!card) return;

          var data = card.dataset;
          var cfg = this.trackingCfg;

          cfg.shop = data.shop || '';
          cfg.phone = data.phone || '';
          cfg.wa = data.wa || '';
          cfg.prefix = data.prefix || '';
          cfg.waEn = data.waEn || '';
          cfg.waEs = data.waEs || '';
          cfg.invalidEn = data.invalidEn || '';
          cfg.invalidEs = data.invalidEs || '';
          cfg.notFoundEn = data.notFoundEn || '';
          cfg.notFoundEs = data.notFoundEs || '';
          cfg.errorEn = data.errorEn || '';
          cfg.errorEs = data.errorEs || '';

          /* The label block holds all four kinds of span; the data attribute
             present on the span says which map it belongs to. Statuses keep
             their document order because the stepper follows it. */
          var labels = { statuses: [], vehicles: {}, services: {}, locations: {} };
          card.querySelectorAll('.tracking-labels-data span').forEach(function (span) {
            var s = span.dataset;

            if (s.statusId) {
              labels.statuses.push({ id: s.statusId, en: s.labelEn || '', es: s.labelEs || '' });
            } else if (s.vehicleId) {
              labels.vehicles[s.vehicleId] = { en: s.nameEn || '', es: s.nameEs || '' };
            } else if (s.serviceId) {
              labels.services[s.serviceId] = { en: s.nameEn || '', es: s.nameEs || '' };
            } else if (s.locationId) {
              labels.locations[s.locationId] = { en: s.nameEn || '', es: s.nameEs || '' };
            }
          });
          this.trackingLabels = labels;

          var self = this;
          fetch('/api/config')
            .then(function (response) {
              return response.ok ? response.json() : null;
            })
            .then(function (body) {
              if (!body || !Array.isArray(body.sample_codes)) return;
              self.tracking.demoCodes = body.sample_codes.slice();
            })
            .catch(function () {
              /* Demo chips are a convenience; the form works without them. */
            });

          var code = (new URLSearchParams(window.location.search).get('code') || '').trim();
          if (!code) return;

          this.tracking.code = code.toUpperCase();
          this.trackingSubmit();
        },

        /* Typed codes read best in caps; the model is the source of truth so
           the field and the request agree. */
        trackingFormat: function () {
          var code = (this.tracking.code || '').toUpperCase();
          if (code !== this.tracking.code) this.tracking.code = code;
          this.trackingSetMessage('');
        },

        /* The panel binds tracking.message directly, so it holds the resolved
           copy; the key is kept to rebuild it when the language flips. */
        trackingSetMessage: function (key) {
          var cfg = this.trackingCfg;
          this.tracking.messageKey = key || '';

          if (!key) {
            this.tracking.message = '';
            return;
          }

          var pairs = {
            invalid: { en: cfg.invalidEn, es: cfg.invalidEs },
            notFound: { en: cfg.notFoundEn, es: cfg.notFoundEs },
            error: { en: cfg.errorEn, es: cfg.errorEs }
          };
          var pair = pairs[key] || { en: '', es: '' };
          this.tracking.message = this.lang === 'es' ? pair.es : pair.en;
        },

        trackingSubmit: function () {
          var self = this;
          var t = this.tracking;
          if (t.busy) return;

          var code = (t.code || '').trim().toUpperCase();
          if (!code) {
            this.trackingSetMessage('invalid');
            return;
          }

          t.code = code;
          t.announce = '';
          t.busy = true;
          this.trackingSetMessage('');
          document.dispatchEvent(new CustomEvent('site:track-lookup', {
            detail: { code: code }
          }));

          /* Preview codes are resolved in this browser; real codes never read
             localStorage and always go to the API. */
          if (
            previewEnabled &&
            window.GulfPreviewStore &&
            window.GulfPreviewStore.isDemoCode(code, this.trackingCfg.prefix)
          ) {
            t.result = window.GulfPreviewStore.trackingFor(code);
            t.announce = this.trackingStatusLabel();
            t.busy = false;
            return;
          }

          fetch('/api/track/' + encodeURIComponent(code))
            .then(function (response) {
              if (response.status === 404) {
                t.result = null;
                self.trackingSetMessage('notFound');
                return null;
              }
              if (!response.ok) {
                t.result = null;
                self.trackingSetMessage('error');
                return null;
              }

              return response.json().then(
                function (body) {
                  if (!body || typeof body !== 'object' || !body.ok) {
                    t.result = null;
                    self.trackingSetMessage('error');
                    return;
                  }
                  t.result = body;
                  self.trackingSetMessage('');
                  t.announce = self.trackingStatusLabel();
                },
                function () {
                  t.result = null;
                  self.trackingSetMessage('error');
                }
              );
            })
            .catch(function () {
              t.result = null;
              self.trackingSetMessage('error');
            })
            .then(function () {
              t.busy = false;
            });
        },

        trackingUseDemo: function (code) {
          this.tracking.code = (code || '').toUpperCase();
          this.trackingSubmit();
        },

        trackingStatusLabel: function () {
          var result = this.tracking.result;
          if (!result || !result.status) return '';
          return this.trackingStatusById(result.status);
        },

        trackingVisibleNote: function (ev) {
          if (!ev) return '';
          var note = typeof ev.note === 'string' ? ev.note.trim() : '';
          if (!note) return '';
          if (/^Moved to\s/i.test(note)) return '';

          var id = ev.status || '';
          var statuses = this.trackingLabels.statuses;
          for (var i = 0; i < statuses.length; i++) {
            if (statuses[i].id === id) {
              var en = (statuses[i].en || '').trim().toLowerCase();
              var es = (statuses[i].es || '').trim().toLowerCase();
              var lower = note.toLowerCase();
              if (lower === en || lower === es) return '';
              break;
            }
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
          return ev.note;
        },

        trackingStatusById: function (id) {
          if (!id) return this.lang === 'es' ? 'Actualización' : 'Update';

          var statuses = this.trackingLabels.statuses;
          for (var i = 0; i < statuses.length; i++) {
            if (statuses[i].id === id) {
              var label = this.lang === 'es' ? statuses[i].es : statuses[i].en;
              return label || (this.lang === 'es' ? 'Actualización' : 'Update');
            }
          }
          return this.lang === 'es' ? 'Actualización' : 'Update';
        },

        /* Done, current, upcoming, in the order the status spans declare.
           A cancelled request has no stepper at all. */
        trackingSteps: function () {
          var result = this.tracking.result;
          if (!result || !result.status || result.status === 'cancelled') return [];

          var lang = this.lang;
          var list = [];
          this.trackingLabels.statuses.forEach(function (item) {
            if (item.id !== 'cancelled') list.push(item);
          });

          var current = -1;
          list.forEach(function (item, index) {
            if (item.id === result.status) current = index;
          });

          return list.map(function (item, index) {
            var state = index < current ? 'done' : index === current ? 'current' : 'upcoming';
            return {
              id: item.id,
              label: lang === 'es' ? item.es : item.en,
              state: state
            };
          });
        },

        trackingIsCancelled: function () {
          var result = this.tracking.result;
          return !!(result && result.status === 'cancelled');
        },

        trackingFormatDate: function (iso) {
          if (!iso) return '';

          var date = new Date(iso);
          if (isNaN(date.getTime())) return '';

          return date.toLocaleString(this.lang === 'es' ? 'es-US' : 'en-US', {
            month: 'short',
            day: 'numeric',
            hour: 'numeric',
            minute: '2-digit'
          });
        },

        /* Built from parts so the calendar day never moves with the timezone. */
        trackingFormatDay: function (iso) {
          var match = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || '');
          if (!match) return '';

          var date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
          return date.toLocaleDateString(this.lang === 'es' ? 'es-US' : 'en-US', {
            weekday: 'short',
            month: 'short',
            day: 'numeric'
          });
        },

        trackingMeta: function () {
          var result = this.tracking.result;
          if (!result) return '';

          var lang = this.lang;
          var lookup = function (map, id) {
            var entry = map[id];
            if (!entry) return '';
            return lang === 'es' ? entry.es : entry.en;
          };

          var parts = [
            lookup(this.trackingLabels.vehicles, result.vehicle),
            lookup(this.trackingLabels.services, result.service),
            lookup(this.trackingLabels.locations, result.location_type)
          ];

          return parts.filter(Boolean).join(' · ');
        },

        trackingWhatsAppHref: function () {
          var cfg = this.trackingCfg;
          var fallback = 'https://wa.me/' + cfg.wa;
          var template = this.lang === 'es' ? cfg.waEs : cfg.waEn;
          if (!template) return fallback;

          var result = this.tracking.result;
          var code = result && result.tracking_code ? result.tracking_code : this.tracking.code;
          var message = template
            .replace(/\{shop\}/g, cfg.shop)
            .replace(/\{code\}/g, code || '');

          return fallback + '?text=' + encodeURIComponent(message);
        }
      };
    });
  });

  function initIcons() {
    if (window.lucide) window.lucide.createIcons();
  }

  /*
   * Swiper stays reserved for the gallery. img-comparison-slider is used by
   * the before/after frame on the home page.
   */
  function initSwiper() {
    if (!window.Swiper) return;

    document.querySelectorAll('[data-swiper]').forEach(function (element) {
      if (element.dataset.swiperReady) return;

      var type = element.dataset.swiper;

      var base = {
        slidesPerView: 'auto',
        spaceBetween: 16,
        grabCursor: true,
        breakpoints: {
          900: { spaceBetween: 24 }
        }
      };

      var cfg = { ...base };

      if (type === 'reviews') {
        cfg.slidesPerView = 1;
        cfg.spaceBetween = 16;
        cfg.grabCursor = true;
        cfg.navigation = {
          prevEl: element.closest('.reviews-shell')?.querySelector('.review-prev'),
          nextEl: element.closest('.reviews-shell')?.querySelector('.review-next')
        };
        cfg.pagination = {
          el: element.closest('.reviews-shell')?.querySelector('.review-pagination'),
          clickable: true,
          bulletClass: 'swiper-pagination-bullet',
          bulletActiveClass: 'swiper-pagination-bullet-active'
        };
        cfg.loop = true;
        cfg.allowSlidePrev = true;
        cfg.allowSlideNext = true;
      }

      new window.Swiper(element, cfg);
      element.dataset.swiperReady = 'true';
    });
  }

  function initComparison() {
    document.querySelectorAll('img-comparison-slider[data-start]').forEach(function (element) {
      var start = Number(element.dataset.start);
      if (Number.isNaN(start)) start = 50;
      start = Math.max(0, Math.min(100, start));

      if (typeof element.setExposure === 'function') {
        element.setExposure(start - element.exposure);
      } else {
        element.setAttribute('value', String(start));
      }

      var sync = function () {
        var value = Math.round(Number(element.exposure));
        if (Number.isNaN(value)) value = Math.round(start);
        element.setAttribute('aria-valuenow', String(value));
        element.setAttribute('aria-valuetext', value + '%');
      };

      sync();
      element.addEventListener('slide', sync);

      /* Pointer presses focus the slider. Mark them so the copper keyboard
         ring does not stay around the photo after a drag. */
      element.addEventListener(
        'pointerdown',
        function () {
          element.setAttribute('data-pointer-focus', '');
        },
        { capture: true, passive: true }
      );

      element.addEventListener('blur', function () {
        element.removeAttribute('data-pointer-focus');
      });

      /*
       * The pinned slider starts its keyboard animation on keydown and only
       * moves while the key is held, so a quick arrow tap can do nothing.
       * Handle the keys here instead: one press, one step.
       */
      element.addEventListener(
        'keydown',
        function (event) {
          element.removeAttribute('data-pointer-focus');
          if (typeof element.slide !== 'function') return;

          var value = Number(element.exposure);
          var next = null;

          if (event.key === 'ArrowLeft' || event.key === 'ArrowDown') next = value - 4;
          else if (event.key === 'ArrowRight' || event.key === 'ArrowUp') next = value + 4;
          else if (event.key === 'PageDown') next = value - 20;
          else if (event.key === 'PageUp') next = value + 20;
          else if (event.key === 'Home') next = 0;
          else if (event.key === 'End') next = 100;

          if (next === null) return;

          event.preventDefault();
          event.stopImmediatePropagation();
          element.slide(Math.max(0, Math.min(100, next)) - value);
        },
        true
      );
    });
  }

  /*
   * Gallery lightbox. GLightbox is pinned from the CDN on the gallery page.
   * Captions are bilingual: the current language is copied into data-title
   * before the lightbox is built, and it is rebuilt when the language flips.
   */
  function initGallery() {
    if (!window.GLightbox) return;

    var items = document.querySelectorAll('[data-gallery-item]');
    if (!items.length) return;

    var spanish = document.documentElement.lang === 'es';
    items.forEach(function (link) {
      var title = spanish ? link.dataset.titleEs : link.dataset.titleEn;
      var desc = spanish ? link.dataset.descEs : link.dataset.descEn;
      if (title) link.setAttribute('data-title', title);
      if (desc) link.setAttribute('data-description', desc);
    });

    if (window.__galleryLightbox && window.__galleryLightbox.destroy) {
      window.__galleryLightbox.destroy();
    }

    window.__galleryLightbox = window.GLightbox({
      selector: '[data-gallery-item]',
      touchNavigation: true,
      loop: true,
      draggable: true,
      zoomable: false,
      openEffect: 'fade',
      closeEffect: 'fade',
      slideEffect: 'slide',
      preload: false,
      moreLength: 0
    });
  }

  document.addEventListener('site:lang', initGallery);

  document.addEventListener('DOMContentLoaded', function () {
    initIcons();
    initSwiper();
    initComparison();
    initGallery();
  });

  /* Alpine can touch the tree during startup; draw any icon it left behind. */
  document.addEventListener('alpine:initialized', initIcons);
})();
