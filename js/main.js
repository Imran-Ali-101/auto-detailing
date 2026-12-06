(function () {
  var header = document.querySelector('[data-header]');
  var menuBtn = document.querySelector('.menu-btn');
  var nav = document.getElementById('site-nav');

  if (header) {
    var onScroll = function () {
      header.classList.toggle('is-scrolled', window.scrollY > 8);
    };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
  }

  function setMenu(open, returnFocus) {
    if (!menuBtn || !nav) return;
    menuBtn.setAttribute('aria-expanded', String(open));
    nav.classList.toggle('is-open', open);
    document.body.classList.toggle('nav-open', open);

    if (open) {
      var first = nav.querySelector('a, button');
      if (first) first.focus();
    } else if (returnFocus) {
      menuBtn.focus();
    }
  }

  if (menuBtn && nav) {
    menuBtn.addEventListener('click', function () {
      setMenu(menuBtn.getAttribute('aria-expanded') !== 'true');
    });

    nav.addEventListener('click', function (event) {
      if (event.target.closest('a')) setMenu(false);
    });

    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && menuBtn.getAttribute('aria-expanded') === 'true') {
        setMenu(false, true);
      }
    });

    window.addEventListener('resize', function () {
      if (window.innerWidth >= 900) setMenu(false);
    });
  }

  var langButtons = Array.prototype.slice.call(document.querySelectorAll('.lang-btn'));

  function applyLang(lang) {
    document.documentElement.lang = lang;

    langButtons.forEach(function (button) {
      button.setAttribute('aria-pressed', String(button.dataset.lang === lang));
    });

    document.querySelectorAll('[data-en][data-es]').forEach(function (el) {
      var value = lang === 'es' ? el.dataset.es : el.dataset.en;
      if (value) el.textContent = value;
    });
  }

  langButtons.forEach(function (button) {
    button.addEventListener('click', function () {
      applyLang(button.dataset.lang);
    });
  });
})();
