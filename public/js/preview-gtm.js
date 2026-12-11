/*
 * Gulf Standard preview Google Tag Manager data adapter.
 *
 * Deterministic sample settings for the admin GTM page.
 * Exposes window.GulfPreviewGtm.seed(now) -> { settings }.
 *
 * IIFE, var, no modules — matches preview-facebook.js and preview-store.js style.
 */
(function () {
  'use strict';

  function seed() {
    return {
      settings: {
        container_id: 'GTM-XXXXXXX',
        server_url: '',
        measurement_id: 'G-XXXXXXX',
        server_forward: false
      }
    };
  }

  window.GulfPreviewGtm = {
    seed: seed
  };
})();
