(function () {
  'use strict';

  if (!window.gsap) return;

  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reduce) return;

  var hasScroll = !!window.ScrollTrigger;
  if (hasScroll) gsap.registerPlugin(ScrollTrigger);

  /* Hero text fade-up, requested as part of the first view. */
  var heroLines = gsap.utils.toArray('[data-hero-line]');
  var timeline = gsap.timeline({ defaults: { ease: 'power3.out' } });

  timeline
    .from('[data-hero-kicker]', { y: 12, opacity: 0, duration: 0.6 }, 0)
    .from('[data-hero-media]', { opacity: 0, duration: 0.9 }, 0)
    .from(heroLines, { yPercent: 112, duration: 1, stagger: 0.08 }, 0.05)
    .from('[data-hero-lede]', { y: 16, opacity: 0, duration: 0.75 }, 0.35)
    .from(
      '[data-hero-actions] a',
      { y: 12, opacity: 0, duration: 0.6, stagger: 0.07, clearProps: 'transform,opacity' },
      0.45
    )
    .from('[data-hero-meta]', { y: 10, opacity: 0, duration: 0.6 }, 0.55);

  if (!hasScroll) return;

  /* Subtle parallax on the hero photo. The image is scaled in CSS so the
     edges never show while it moves. */
  gsap.to('[data-hero-photo]', {
    yPercent: 5,
    scale: 1.06,
    ease: 'none',
    scrollTrigger: {
      trigger: '[data-hero]',
      start: 'top top',
      end: 'bottom top',
      scrub: 0.6
    }
  });

  /* Quiet reveals for the note and the photo strip. */
  gsap.utils.toArray('[data-reveal]').forEach(function (element) {
    gsap.from(element, {
      y: 24,
      opacity: 0,
      duration: 0.8,
      ease: 'power2.out',
      scrollTrigger: {
        trigger: element,
        start: 'top 88%'
      }
    });
  });

  var strip = document.querySelector('[data-strip]');
  if (strip) {
    gsap.from(strip.querySelectorAll('.strip-item'), {
      y: 20,
      opacity: 0,
      duration: 0.7,
      stagger: 0.08,
      ease: 'power2.out',
      scrollTrigger: {
        trigger: strip,
        start: 'top 90%'
      }
    });
  }

  /* One quiet nudge of the before/after handle when the frame first comes
     into view. It moves the divider, not the page. */
  var compare = document.querySelector('[data-compare]');
  if (compare) {
    var slider = compare.querySelector('img-comparison-slider');
    if (slider && typeof slider.slide === 'function') {
      var nudge = { value: 0 };
      var applied = 0;
      var applyNudge = function () {
        var delta = nudge.value - applied;
        applied = nudge.value;
        if (delta) slider.slide(delta);
      };

      gsap
        .timeline({
          scrollTrigger: {
            trigger: compare,
            start: 'top 78%',
            once: true
          }
        })
        .to(nudge, { value: 6, duration: 0.5, ease: 'power2.out', onUpdate: applyNudge })
        .to(nudge, { value: 0, duration: 0.75, ease: 'power2.inOut', onUpdate: applyNudge }, '+=0.12');
    }
  }

  /* Reserved for the Sun, Rain, Salt story block. The selector is empty for
     now; when the block is added, its lines animate on scroll. */
  gsap.utils.toArray('[data-story]').forEach(function (section) {
    var lines = section.querySelectorAll('[data-story-line]');
    if (!lines.length) return;

    gsap.from(lines, {
      yPercent: 32,
      opacity: 0.25,
      stagger: 0.06,
      ease: 'none',
      scrollTrigger: {
        trigger: section,
        start: 'top 75%',
        end: 'bottom 45%',
        scrub: true
      }
    });
  });
})();
