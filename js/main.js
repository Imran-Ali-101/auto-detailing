(function () {
  'use strict';

  function applyLanguage(lang) {
    document.querySelectorAll('[data-en][data-es]').forEach(function (el) {
      var value = lang === 'es' ? el.dataset.es : el.dataset.en;
      if (value) el.textContent = value;
    });
  }

  document.addEventListener('alpine:init', function () {
    Alpine.data('site', function () {
      return {
        lang: 'en',
        menuOpen: false,
        scrolled: false,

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
        }
      };
    });
  });

  function initIcons() {
    if (window.lucide) window.lucide.createIcons();
  }

  /*
   * These selectors are empty in the first template. They keep the pinned
   * Swiper and img-comparison-slider libraries wired for the gallery and
   * before/after sections without shipping those sections yet.
   */
  function initSwiper() {
    if (!window.Swiper) return;

    document.querySelectorAll('[data-swiper]').forEach(function (element) {
      if (element.dataset.swiperReady) return;

      new window.Swiper(element, {
        slidesPerView: 'auto',
        spaceBetween: 16,
        grabCursor: true,
        breakpoints: {
          900: { spaceBetween: 24 }
        }
      });
      element.dataset.swiperReady = 'true';
    });
  }

  function initComparison() {
    document.querySelectorAll('img-comparison-slider[data-start]').forEach(function (element) {
      var start = Number(element.dataset.start);
      if (!Number.isNaN(start)) element.value = start;
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    initIcons();
    initSwiper();
    initComparison();
  });
})();
