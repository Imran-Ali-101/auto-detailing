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

  document.addEventListener('alpine:init', function () {
    Alpine.data('site', function () {
      return {
        lang: 'en',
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
          message: '',
          errors: { name: '', message: '' },
          status: '',
          tried: false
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
          messageErrorEn: '',
          messageErrorEs: '',
          openedEn: '',
          openedEs: '',
          invalidEn: '',
          invalidEs: ''
        },

        init: function () {
          var self = this;
          var sync = function () {
            self.scrolled = window.scrollY > 8;
          };

          sync();
          window.addEventListener('scroll', sync, { passive: true });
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
            this.contactCfg.messageErrorEn = cf.messageErrorEn || '';
            this.contactCfg.messageErrorEs = cf.messageErrorEs || '';
            this.contactCfg.openedEn = cf.openedEn || '';
            this.contactCfg.openedEs = cf.openedEs || '';
            this.contactCfg.invalidEn = cf.invalidEn || '';
            this.contactCfg.invalidEs = cf.invalidEs || '';
          }

          this.initReviewsSwiper();
          this.initFaq();
          this.initMapLang();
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
          this.lang = lang;
          document.documentElement.lang = lang;
          applyLanguage(lang);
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

          form.errors.name = form.name.trim()
            ? ''
            : spanish
              ? cfg.nameErrorEs
              : cfg.nameErrorEn;
          form.errors.message = form.message.trim().length >= 10
            ? ''
            : spanish
              ? cfg.messageErrorEs
              : cfg.messageErrorEn;
          form.tried = true;

          return !form.errors.name && !form.errors.message;
        },

        contactSubmit: function () {
          var form = this.contactForm;
          var cfg = this.contactCfg;
          var spanish = this.lang === 'es';

          if (!this.contactValidate()) {
            form.status = spanish ? cfg.invalidEs : cfg.invalidEn;
            var field = document.getElementById(
              form.errors.name ? 'contact-name' : 'contact-message'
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
