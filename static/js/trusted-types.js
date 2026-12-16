/**
 * Trusted Types Policies for CSP Strict Mode
 * Load this BEFORE any other JS that uses DOM sinks
 * Requires: trusted-types polyfill for older browsers (optional)
 */

(function() {
  'use strict';

  if (!window.trustedTypes || !trustedTypes.createPolicy) {
    console.warn('[TrustedTypes] Not supported in this browser');
    return;
  }

  try {
    // Policy 1: HTML sanitization - allows safe HTML, strips dangerous content
    // Uses a minimal allowlist; extend as needed
    trustedTypes.createPolicy('html', {
      createHTML: function(input) {
        // Minimal sanitization - allow common formatting tags only
        // For production, consider using DOMPurify library
        return String(input)
          .replace(/<script\b[^<]*(?:(?!<\/script>)<[^<]*)*<\/script>/gi, '')
          .replace(/<iframe\b[^<]*(?:(?!<\/iframe>)<[^<]*)*<\/iframe>/gi, '')
          .replace(/on\w+\s*=\s*["'][^"']*["']/gi, '')
          .replace(/javascript:/gi, '');
      }
    });

    // Policy 2: URL validation for script sources
    trustedTypes.createPolicy('url', {
      createScriptURL: function(url) {
        // Only allow same-origin or approved CDN
        if (url.startsWith('https://cdn.jsdelivr.net/') ||
            url.startsWith('https://fonts.googleapis.com/') ||
            url.startsWith('https://fonts.gstatic.com/') ||
            url.startsWith('/static/') ||
            url.startsWith('./') ||
            url.startsWith('/')) {
          return url;
        }
        console.warn('[TrustedTypes] Blocked script URL:', url);
        return 'about:blank';
      }
    });

    // Policy 3: Safe style values (if needed)
    trustedTypes.createPolicy('style', {
      createStyle: function(css) {
        // Allow common CSS, block expression() and javascript:
        return String(css)
          .replace(/expression\s*\(/gi, '')
          .replace(/javascript:/gi, '');
      }
    });

    console.log('[TrustedTypes] Policies created: html, url, style');
  } catch (e) {
    console.error('[TrustedTypes] Failed to create policies:', e);
  }
})();