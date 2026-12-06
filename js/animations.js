(function () {
  if (!window.gsap) return;

  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reduce) return;

  var hasScroll = !!window.ScrollTrigger;
  if (hasScroll) gsap.registerPlugin(ScrollTrigger);

  var header = document.querySelector('.site-header');
  var lines = gsap.utils.toArray('.intro .line > span');
  var tl = gsap.timeline({ defaults: { ease: 'power3.out' } });

  if (header) {
    tl.from(header, { y: -14, opacity: 0, duration: 0.55 }, 0);
  }

  if (lines.length) {
    tl.from(lines, { yPercent: 112, duration: 1.05, stagger: 0.08 }, 0.12);
  }

  tl.from('.intro-lede', { y: 16, opacity: 0, duration: 0.8 }, 0.4)
    .from('.intro-meta', { y: 10, opacity: 0, duration: 0.7 }, 0.52)
    .from('.intro-panel', { opacity: 0, scale: 1.035, duration: 1.2 }, 0.2)
    .from('.hero-car', { y: 18, opacity: 0, duration: 1.05 }, 0.34)
    .fromTo(
      '.panel-sweep',
      { xPercent: -180, opacity: 0 },
      { xPercent: 380, opacity: 1, duration: 1.5, ease: 'power2.inOut' },
      0.72
    )
    .fromTo(
      '.car-sheen',
      { x: -280, opacity: 0 },
      { x: 860, opacity: 1, duration: 1.5, ease: 'power2.inOut' },
      1.05
    );

  gsap.to('.panel-sun-group', {
    xPercent: 1.6,
    yPercent: -1.2,
    duration: 14,
    ease: 'sine.inOut',
    yoyo: true,
    repeat: -1
  });

  if (hasScroll) {
    gsap.from('.note-inner', {
      y: 26,
      duration: 0.9,
      ease: 'power2.out',
      scrollTrigger: {
        trigger: '.note',
        start: 'top 84%'
      }
    });
  }
})();
