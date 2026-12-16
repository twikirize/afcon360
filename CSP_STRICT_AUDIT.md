# CSP Strict Migration Audit

**Branch**: `feat/csp-strict-migration`
**Goal**: Enable `CSP_STRICT_ENFORCE=true` + `require-trusted-types-for 'script'`
**Risk**: HIGH - touches 100+ templates and 50+ JS modules

---

## Audit Summary

| Sink Type | Count | Files | Migration Strategy |
|-----------|-------|-------|-------------------|
| Inline event handlers (`onclick`, `onchange`, etc.) | ~500+ | 100+ templates | Move to `addEventListener` in JS modules |
| `innerHTML` / DOM sinks | ~200+ | 40+ JS modules | Trusted Types policies or safe DOM APIs |
| `setTimeout`/`setInterval` (string) | ~80+ | 30+ JS modules | Already function refs - verify |
| `eval`/`Function`/`document.write` | TBD | TBD | Audit needed |

---

## Phase 1: Template Inline Handlers → `addEventListener`

### High-Priority Templates (most handlers)

| Template | Handlers | Status |
|----------|----------|--------|
| `templates/admin/settings.html` | 28 onclick, 2 onload, 2 oninput | ⬜ |
| `templates/owner/wallet_settings.html` | 24 onclick, 6 onchange | ⬜ |
| `templates/owner/aggregator_settings.html` | 15 onclick | ⬜ |
| `templates/admin/moderator/dashboard.js` | 7 innerHTML, 2 setTimeout | ⬜ |
| `templates/events/admin/events.html` | 21 onclick, 1 oninput | ⬜ |
| `templates/transport/driver/dashboard.js` | 23 innerHTML, 7 setTimeout | ⬜ |

### Migration Pattern

**Before (inline)**:
```html
<button onclick="doSomething()">Click</button>
```

**After (delegated)**:
```html
<button data-action="do-something">Click</button>
```

```js
// In module JS
document.addEventListener('click', e => {
  if (e.target.matches('[data-action="do-something"]')) {
    doSomething();
  }
});
```

---

## Phase 2: DOM Sinks → Trusted Types

### Create Trusted Types Policy

**New file**: `static/js/trusted-types.js`

```javascript
// Define policies for safe DOM manipulation
if (window.trustedTypes && trustedTypes.createPolicy) {
  // Policy for HTML sanitization (DOMPurify-like)
  trustedTypes.createPolicy('html', {
    createHTML: (input) => DOMPurify.sanitize(input)
  });

  // Policy for safe URL handling
  trustedTypes.createPolicy('url', {
    createScriptURL: (url) => url.startsWith('https://') ? url : '#',
    createScript: (url) => url
  });

  // Policy for safe style values
  trustedTypes.createPolicy('style', {
    createStyle: (css) => css // Add sanitization if needed
  });
}
```

### Migrate `innerHTML` Usage

**Before**:
```js
element.innerHTML = userContent;
```

**After**:
```js
// Option A: Trusted Types (requires policy)
element.innerHTML = trustedTypes.html.createHTML(userContent);

// Option B: Safe DOM (preferred)
element.textContent = userContent;
// or
element.appendChild(document.createTextNode(userContent));
```

---

## Phase 3: CSP Configuration Changes

### In `app/__init__.py`

```python
# Current: report-only only
# Target: enforce + strict-dynamic + trusted-types

strict = is_csp_strict_enforce()
if strict:
    csp_enforce = (
        "default-src 'self'; "
        "script-src 'self' 'strict-dynamic' 'nonce-{nonce}' https://cdn.jsdelivr.net; "
        "script-src-attr 'none'; "  # No inline event handlers
        "style-src 'self' 'nonce-{nonce}' https://fonts.googleapis.com https://cdn.jsdelivr.net; "
        "style-src-attr 'none'; "   # No inline styles
        "require-trusted-types-for 'script'; "  # Enforce Trusted Types
        "trusted-types html url style; "  # Allow our policies
        + csp_common_tail
    )
```

---

## Phase 4: Testing & Rollout

### Staging Checklist

- [ ] All inline handlers migrated
- [ ] All `innerHTML` migrated to Trusted Types
- [ ] Trusted Types policies loaded before app JS
- [ ] `CSP_STRICT_ENFORCE=true` in staging
- [ ] No CSP violations in console
- [ ] All interactive features work
- [ ] Form submissions work
- [ ] Modal/dropdown/tooltip interactions work
- [ ] Third-party widgets (if any) work

### Production Rollout

1. Enable `CSP_STRICT_ENFORCE` in production config
2. Monitor CSP violation reports at `/csp-report`
3. Fix any violations within 24h
4. Keep report-only header for 1 week as safety net

---

## Tracking

| Task | Owner | Status | Notes |
|------|-------|--------|-------|
| Audit templates | | ⬜ | |
| Create Trusted Types policy | | ⬜ | |
| Migrate top 10 templates | | ⬜ | |
| Migrate all templates | | ⬜ | |
| Migrate JS innerHTML | | ⬜ | |
| Test in staging | | ⬜ | |
| Production deploy | | ⬜ | |

---

## Notes

- Do NOT enable strict mode until ALL templates migrated
- Use `nonce` for inline scripts that must remain (e.g., critical CSS)
- Keep `script-src-attr 'unsafe-inline'` temporarily during transition if needed
- Report-only header should stay active throughout migration