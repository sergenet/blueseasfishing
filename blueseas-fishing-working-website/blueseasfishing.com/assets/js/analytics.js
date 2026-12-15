/**
 * analytics.js — site-wide GA4 loader (one line to activate, zero per-page edits).
 *
 * Loads Google Analytics 4 on every page that includes this file, driven by
 * analytics-config.js (window.BSF_GA_ID). While the ID is empty, nothing loads
 * and nothing is tracked — safe to ship site-wide before the ID exists.
 *
 * Privacy posture: IP anonymization is GA4 default; cookie consent banner is
 * handled separately if/when you add one.
 */
(function () {
  'use strict';
  var GA_ID = window.BSF_GA_ID || '';

  // --- Scroll depth: the signal that a long page actually got read ---
  if (window.localStorage) {
    try {
      var marks = [25, 50, 75, 100];
      var sent = {};
      var onScroll = function () {
        if (!window.gtag) return;
        var h = document.documentElement.scrollHeight - window.innerHeight;
        if (h <= 0) return;
        var pct = Math.min(100, Math.round((window.scrollY / h) * 100));
        marks.forEach(function (m) {
          if (pct >= m && !sent[m]) {
            sent[m] = true;
            window.gtag('event', 'scroll_depth', { percent_scrolled: m, page_path: location.pathname });
          }
        });
        if (sent[100]) window.removeEventListener('scroll', onScroll);
      };
      window.addEventListener('scroll', onScroll, { passive: true });

      // --- outbound affiliate click tracking (Awin revenue attribution) ---
      document.addEventListener('click', function (e) {
        var a = e.target && e.target.closest ? e.target.closest('a[href*="awin1.com"]') : null;
        if (a && window.gtag) {
          window.gtag('event', 'affiliate_click', {
            link_url: a.href,
            page_path: location.pathname,
            transport_type: 'beacon'
          });
        }
      }, { passive: true });
    } catch (e) { /* storage blocked — scroll tracking unavailable, page unaffected */ }
  }

  if (!GA_ID) return; // not configured yet — helpers above stay dormant

  // --- standard GA4 bootstrap ---
  var s = document.createElement('script');
  s.async = true;
  s.src = 'https://www.googletagmanager.com/gtag/js?id=' + encodeURIComponent(GA_ID);
  document.head.appendChild(s);
  window.dataLayer = window.dataLayer || [];
  function gtag() { dataLayer.push(arguments); }
  window.gtag = gtag;
  gtag('js', new Date());
  gtag('config', GA_ID, { anonymize_ip: true });
})();
