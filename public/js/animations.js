(function () {
  'use strict';

  if (!window.gsap) return;

  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reduce) return;

  var hasScroll = !!window.ScrollTrigger;
  if (hasScroll) gsap.registerPlugin(ScrollTrigger);

  /* Hero text fade-up, requested as part of the first view. Inner pages have
     no hero, so nothing is built there and GSAP logs no empty targets. */
  var hero = document.querySelector('[data-hero]');

  if (hero) {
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

    if (hasScroll) {
      /* Subtle parallax on the hero photo. The image is scaled in CSS so the
         edges never show while it moves. */
      gsap.to('[data-hero-photo]', {
        yPercent: 5,
        scale: 1.06,
        ease: 'none',
        scrollTrigger: {
          trigger: hero,
          start: 'top top',
          end: 'bottom top',
          scrub: 0.6
        }
      });
    }
  }

  if (!hasScroll) return;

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

  /*
   * Sun, Rain, Salt story. The markup is a plain stacked list so it reads
   * without JS. On a wide screen with motion allowed it becomes one short
   * pinned stage, scrubbed by ordinary scroll: photo crossfade with a slight
   * scale, text swap and tint shift. Mobile keeps the stacked scenes.
   */
  var story = document.querySelector('[data-story]');
  if (story) {
    var scenes = Array.prototype.slice.call(story.querySelectorAll('[data-story-scene]'));
    var jumps = Array.prototype.slice.call(story.querySelectorAll('[data-story-jump]'));
    var status = story.querySelector('[data-story-status]');
    var storyTrigger = null;

    /* Keep exactly in sync with the pinned media query in css/components.css:
       wide enough, tall enough, a real mouse/trackpad, motion allowed. */
    var STORY_PIN_QUERY =
      '(min-width: 1024px) and (min-height: 640px) and (hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)';

    var setActive = function (index) {
      jumps.forEach(function (button, i) {
        button.setAttribute('aria-pressed', i === index ? 'true' : 'false');
      });
    };

    var announce = function (index) {
      var button = jumps[index];
      if (status && button) status.textContent = button.textContent.trim();
    };

    var jumpToScene = function (index) {
      var smooth = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;

      if (storyTrigger) {
        var span = storyTrigger.end - storyTrigger.start;
        var target =
          index === 0
            ? storyTrigger.start + 1
            : index === scenes.length - 1
              ? storyTrigger.end - 2
              : storyTrigger.start + span * (index / (scenes.length - 1));
        window.scrollTo({ top: target, behavior: smooth ? 'smooth' : 'auto' });
      } else if (scenes[index]) {
        var header = document.querySelector('.site-header');
        var offset = header ? header.offsetHeight + 16 : 80;
        var top = scenes[index].getBoundingClientRect().top + window.scrollY - offset;
        window.scrollTo({ top: top, behavior: smooth ? 'smooth' : 'auto' });
      }

      setActive(index);
      announce(index);
    };

    jumps.forEach(function (button, i) {
      button.addEventListener('click', function () {
        jumpToScene(i);
      });
    });

    if (hasScroll && scenes.length === 3) {
      var storyMedia = gsap.matchMedia();

      storyMedia.add(STORY_PIN_QUERY, function () {
        story.classList.add('is-pinned');

        var timeline = gsap.timeline({
          defaults: { ease: 'none' },
          scrollTrigger: {
            trigger: story.querySelector('[data-story-track]'),
            start: function () {
              var header = document.querySelector('.site-header');
              return 'top ' + (header ? header.offsetHeight : 0) + 'px';
            },
            end: 'bottom bottom',
            scrub: 0.5,
            invalidateOnRefresh: true,
            onUpdate: function (self) {
              var index =
                self.progress < 0.37 ? 0 : self.progress < 0.69 ? 1 : 2;
              if (story._storyIndex !== index) {
                story._storyIndex = index;
                setActive(index);
              }
            }
          }
        });

        storyTrigger = timeline.scrollTrigger;

        /* Photos crossfade with a slight scale, but the copy clears before
           the next copy arrives so two headlines never sit on top of each
           other. Positions are timeline fractions. */
        var timing = [
          { scaleEnd: 0.42, photoOut: 0.3, copyOut: 0.28 },
          { in: 0.34, scaleEnd: 0.71, photoOut: 0.63, copyOut: 0.61 },
          { in: 0.66, scaleEnd: 1, photoOut: null, copyOut: null }
        ];

        scenes.forEach(function (scene, i) {
          var photo = scene.querySelector('.story-photo img');
          var copy = scene.querySelector('.story-copy');
          var t = timing[i];

          if (i > 0) {
            gsap.set(scene, { opacity: 0 });
            gsap.set(copy, { y: 26, opacity: 0 });
            timeline
              .to(scene, { opacity: 1, duration: 0.08 }, t.in)
              .to(copy, { y: 0, opacity: 1, duration: 0.04 }, t.in + 0.04);
          }

          timeline.fromTo(
            photo,
            { scale: 1.06 },
            { scale: 1, duration: t.scaleEnd - (t.in || 0) },
            t.in || 0
          );

          if (t.photoOut !== null) {
            timeline
              .to(copy, { y: -16, opacity: 0, duration: 0.04 }, t.copyOut)
              .to(scene, { opacity: 0, duration: 0.08 }, t.photoOut);
          }
        });

        setActive(0);

        return function () {
          story.classList.remove('is-pinned');
          story._storyIndex = null;
          storyTrigger = null;
          gsap.set(scenes, { clearProps: 'all' });
          setActive(0);
        };
      });
    }
  }
})();
