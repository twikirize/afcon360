# BACKLOG

## Owner MFA Login Flow Issue

### Issue Summary
When MFA is required for owner login, the system currently re-prompts for the **full credential set** (name/password) after the initial authentication, instead of only prompting for the MFA code. This creates a poor user experience where users must re-enter credentials they already provided.

### Current Behavior
1. User enters credentials (identifier/password) at login
2. System validates credentials
3. MFA is required (based on `owner_mfa_required()` check)
4. **Current**: System re-prompts for **all credentials** (identifier + password) again
5. **Desired**: System should only prompt for **MFA code** after initial successful authentication

### Desired Behavior
1. User enters credentials (identifier/password) at login
2. System validates credentials successfully
3. If MFA is required (`owner_mfa_required()` returns True)
4. **Only** prompt for MFA code (not re-prompt for identifier/password)
5. User enters MFA code
6. System validates MFA code
7. Access granted

### Technical Context
- **Location**: `app/auth/mobile_api.py` - Mobile auth endpoints
- **Location**: `app/auth/routes.py` - MFA verification functions `_verify_mfa_token()`, `_owner_has_active_totp()`
- **Location**: `app/auth/security_policy.py` - `owner_mfa_required()` function
- **Related code**: `app/auth/mobile_tokens.py` - Token issue/revocation
- **Affected roles**: Owner, Super Admin (MFA is enforced for owners)

### affected flows:
- Owner login via mobile app
- Owner authentication with MFA requirement
- Any flow where `owner_mfa_required()` returns True

### Proposed Solution
Modify the login/post-auth flow so that after initial credential validation and MFA requirement check, only the MFA code prompt is shown (not re-prompt for identifier/password).

**Code locations that would need modification:**
- `app/auth/mobile_api.py` - The login and auth flow endpoints
- `app/auth/routes.py` - The MFA verification flow
- `app/auth/security_policy.py` - The `owner_mfa_required()` function

### Security Considerations
- ⚠️ **Do not modify authentication code** without explicit authorization (AGENTS.md §34, §48)
- ⚠️ **Any flow restructuring must go through proper authorization channels**
- ⚠️ **Security controls must not be weakened** - any changes must maintain or improve security posture
- ✅ **This is a UX improvement** that, if properly authorized, can enhance user experience while maintaining security

### Proposed Implementation Approach
1. **Submit through official channels** - Project issue tracker with detailed description
2. **Await formal review** - Security team evaluates the UX improvement
3. **If authorized**, modify the flow to show MFA prompt only after initial auth
4. **Test the flow** - Ensure MFA still works correctly with the new flow
5. **Document the change** - Update documentation and add to release notes

### Related Backlog Items
- This issue should be tracked alongside other authentication/UX improvements
- May be prioritized based on user feedback and security review
- Related to: MFA setup/backup codes, owner authentication flows

### Priority
- **Priority**: Medium (UX improvement, not security critical)
- **Dependencies**: Requires formal authorization per AGENTS.md §34, §48
- **Estimated effort**: Medium (code modification + testing)

### Related Issues
- MFA backup code recovery (already addressed in this backlog)
- MFA enrollment flow for new owners
- MFA reset procedures for locked-out owners

---
*Backlog entry created for tracking MFA login flow improvement.*
---

## CSP Strict Migration (Content Security Policy + Trusted Types)

### Issue Summary
The application currently runs CSP in **report-only mode** with `upgrade-insecure-requests` directive that browsers ignore in report-only context, causing console warnings. Full CSP strict enforcement (`CSP_STRICT_ENFORCE=true`) requires migrating ~500 inline event handlers, ~200 `innerHTML` DOM sinks, and ~80 `setTimeout`/`setInterval` calls across 140+ files before enforcement can be safely enabled.

### Current State (as of 2026-12-16)
- **CSP Mode**: Report-only (headers sent but not enforced)
- **upgrade-insecure-requests**: Present in both enforce + report-only (ignored in report-only per spec)
- **CSP_STRICT_ENFORCE**: `false` (disabled)
- **Trusted Types**: Not implemented
- **Inline handlers**: ~500+ across 100+ templates
- **DOM sinks (`innerHTML`)**: ~200+ across 40+ JS modules
- **Timers (`setTimeout`/`setInterval`)**: ~80+ across 30+ JS modules
- **Branch**: `feat/csp-strict-migration` (created 2026-12-16)

### Audit Findings (Automated grep - 2026-12-16)

#### Inline Event Handlers (~500+)
| Template | Handlers | Priority |
|----------|----------|----------|
| `templates/admin/settings.html` | 28 onclick, 2 onload, 2 oninput | P1 |
| `templates/owner/wallet_settings.html` | 24 onclick, 6 onchange | P1 |
| `templates/owner/aggregator_settings.html` | 15 onclick | P1 |
| `templates/owner/compliance_settings.html` | 18 onclick | P1 |
| `templates/owner/wallet_config/edit_provider.html` | 3 onclick | P1 |
| `templates/admin/moderator/content.html` | 3 onclick, 2 onchange | P1 |
| `templates/events/admin/events.html` | 21 onclick, 1 oninput | P2 |
| `templates/transport/driver/dashboard.js` | 23 innerHTML, 7 setTimeout | P2 |
| `templates/accommodation/explore.html` | 22 onclick, 1 onchange | P2 |
| `templates/events/organizer/accommodation_manage.html` | 14 onclick | P2 |
| `templates/owner/users.html` | 10 onclick, 1 onchange | P2 |
| `templates/owner/role_management/users.html` | 5 onclick | P2 |
| `templates/accommodation/moderate_property.html` | 9 onclick | P3 |
| `templates/admin/manage_roles.html` | 1 onclick | P3 |
| `templates/errors/404.html` | 1 onclick | P3 |
| `templates/errors/500.html` | 2 onclick | P3 |
| ... | ... | ... |
| **Total templates with handlers** | **100+** | |

#### DOM Sinks - `innerHTML` (~200+)
| JS Module | innerHTML Count | Priority |
|-----------|-----------------|----------|
| `static/js/modules/transport/driver-dashboard.js` | 23 | P1 |
| `static/js/modules/transport/rider_status_sync.js` | 14 | P1 |
| `static/js/modules/admin/moderator_dashboard.js` | 7 | P1 |
| `static/js/modules/accommodation/checkout.js` | 11 | P1 |
| `static/js/modules/events/event-create.js` | 11 | P1 |
| `static/js/modules/events/event-register.js` | 7 | P1 |
| `static/js/modules/transport/base.js` | 5 | P1 |
| `static/js/modules/transport/dashboard.js` | 4 | P2 |
| `static/js/modules/accommodation/detail.js` | 5 | P2 |
| `static/js/modules/accommodation/explore.js` | 3 | P2 |
| `static/js/modules/transport/dropoff-search.js` | 2 | P2 |
| `static/js/modules/transport/pickup-search.js` | 2 | P2 |
| `static/js/global/theme-manager.js` | 4 | P2 |
| `static/js/global/media-manager.js` | 12 | P3 |
| `static/js/modules/accommodation/search.js` | 2 | P3 |
| `static/js/modules/user/user-dashboard.js` | 3 | P3 |
| `static/js/owner/backups.js` | 4 | P3 |
| **Total JS modules with innerHTML** | **40+** | |

#### Timers - `setTimeout`/`setInterval` (~80+)
| JS Module | Timers | Priority |
|-----------|--------|----------|
| `static/js/modules/transport/driver-dashboard.js` | 7 setTimeout, 3 setInterval | P1 |
| `static/js/modules/transport/rider_status_sync.js` | 2 setTimeout, 2 setInterval | P1 |
| `static/js/modules/transport/rider_matching.js` | 3 setTimeout | P1 |
| `static/js/modules/transport/driver_alerts.js` | 2 setInterval | P1 |
| `static/js/modules/transport/driver_offer_poll.js` | 1 setInterval | P1 |
| `static/js/modules/admin/moderator_dashboard.js` | 6 setTimeout | P1 |
| `static/js/modules/accommodation/host-dashboard-enhanced.js` | 2 setTimeout, 1 setInterval | P1 |
| `static/js/global/theme-manager.js` | 2 setTimeout | P2 |
| `static/js/modules/user/events-calendar.js` | 2 setInterval | P2 |
| `static/js/modules/transport/dashboard.js` | 2 setTimeout, 1 setInterval | P2 |
| `static/js/modules/transport/trips_panel.js` | 5 innerHTML | P2 |
| ... | ... | ... |
| **Total JS modules with timers** | **30+** | |

### Technical Context

#### Files Created (Branch: `feat/csp-strict-migration`)
| File | Purpose |
|------|---------|
| `CSP_STRICT_AUDIT.md` | Complete audit document with migration roadmap |
| `static/js/trusted-types.js` | Trusted Types policies (html, url, style) |
| `templates/base.html` | Added trusted-types.js loading before other scripts |

#### Trusted Types Policies (in `static/js/trusted-types.js`)
```javascript
// Policy 1: HTML sanitization
trustedTypes.createPolicy('html', {
  createHTML: function(input) { /* sanitize */ }
});

// Policy 2: URL validation for script sources
trustedTypes.createPolicy('url', {
  createScriptURL: function(url) { /* validate */ }
});

// Policy 3: Safe style values
trustedTypes.createPolicy('style', {
  createStyle: function(css) { /* sanitize */ }
});
```

#### CSP Builder (in `app/__init__.py`)
The CSP builder in `after_request_pipeline()` already supports `is_csp_strict_enforce()`:
- When `CSP_STRICT_ENFORCE=true`: adds `require-trusted-types-for 'script'; trusted-types html url style; script-src-attr 'none'; style-src-attr 'none'`
- Report-only header always includes strict policy for violation logging

#### Current CSP Headers
```
Content-Security-Policy: [enforce policy - currently permissive]
Content-Security-Policy-Report-Only: [strict policy with upgrade-insecure-requests - logs violations]
```

### Affected Code Locations

#### Templates Requiring Migration (Priority Order)
**Priority 1 - Admin/Owner Dashboards (Security-sensitive, high traffic)**
- `templates/admin/settings.html` (28 onclick, 2 onload, 2 oninput)
- `templates/owner/wallet_settings.html` (24 onclick, 6 onchange)
- `templates/owner/aggregator_settings.html` (15 onclick)
- `templates/owner/compliance_settings.html` (18 onclick)
- `templates/admin/moderator/content.html` (3 onclick, 2 onchange)
- `templates/admin/moderator/content_safety.html` (4 onclick)
- `templates/admin/moderator/cross_platform.html` (8 onclick)
- `templates/admin/moderator/items.html` (2 onclick)
- `templates/admin/moderator/stats.html` (2 onclick)
- `templates/admin/moderator/training.html` (4 onclick)
- `templates/admin/moderator/transport_bookings.html` (1 onclick)
- `templates/admin/moderator/transport_booking_view.html` (3 onclick)
- `templates/admin/moderator/transport_drivers.html` (1 onclick)
- `templates/admin/moderator/transport_driver_view.html` (4 onclick)
- `templates/admin/moderator/transport_third_party.html` (4 onclick)
- `templates/admin/moderator/transport_vehicles.html` (1 onclick)
- `templates/admin/moderator/transport_vehicle_view.html` (5 onclick)
- `templates/admin/owner/auth_settings.html` (3 onclick)
- `templates/admin/owner/security_dashboard.html` (1 onchange)
- `templates/admin/settings/analytics.html` (1 onclick)
- `templates/admin/settings/impersonation.html` (2 onclick)
- `templates/admin/settings/moderation.html` (2 onclick)
- `templates/admin/settings/platform.html` (4 onclick)
- `templates/admin/settings/system.html` (4 onclick)
- `templates/admin/wallet/webhook_detail.html` (5 onclick)

**Priority 2 - Events/Transport Dashboards (Core user flows)**
- `templates/events/admin/events.html` (21 onclick, 1 oninput)
- `templates/events/admin/registrations.html` (2 onclick, 5 onsubmit)
- `templates/events/admin/settings.html` (1 onclick, 1 onchange, 1 onfocus, 1 onblur)
- `templates/events/organizer/accommodation_manage.html` (14 onclick)
- `templates/events/organizer/assignments_universal.html` (4 onclick)
- `templates/events/organizer/community_hosts_universal.html` (4 onclick)
- `templates/events/organizer/organizer_dashboard.html` (7 onclick)
- `templates/events/organizer/organizer_dashboard_1.html` (4 onclick)
- `templates/events/organizer/organizer_dashboard_index.html` (3 onclick)
- `templates/events/organizer/scanner_universal.html` (1 onclick)
- `templates/events/organizer/staff_dashboard.html` (3 onclick)
- `templates/events/organizer/staff_universal.html` (2 onclick)
- `templates/events/organizer/waitlist_universal.html` (2 onclick)
- `templates/transport/dashboard/base_dashboard.html` (3 onclick)
- `templates/transport/dashboard/index.html` (3 onclick)
- `templates/transport/dashboard/keep.html` (3 onclick)
- `templates/transport/driver/base.html` (1 onclick)
- `templates/transport/drivers/index.html` (6 onclick, 3 onchange)
- `templates/transport/drivers/show.html` (1 onclick)
- `templates/transport/incidents/index.html` (2 onclick, 1 onsubmit)
- `templates/transport/settings/index.html` (2 onclick, 11 onchange)

**Priority 3 - Accommodation/Wallet/Profile (Booking/payment flows)**
- `templates/accommodation/explore.html` (22 onclick, 1 onchange)
- `templates/accommodation/moderate_property.html` (9 onclick)
- `templates/accommodation/moderate_review.html` (4 onclick)
- `templates/accommodation/my_accommodation.html` (2 onsubmit)
- `templates/accommodation/admin/properties.html` (7 onclick, 2 onchange, 5 onsubmit)
- `templates/accommodation/admin/verification.html` (2 onclick)
- `templates/accommodation/guest/amend.html` (1 onchange)
- `templates/accommodation/guest/pass.html` (1 onclick)
- `templates/accommodation/guest/review_form.html` (1 onclick)
- `templates/accommodation/guest/search.html` (1 onclick)
- `templates/accommodation/host/create_listing.html` (1 onload)
- `templates/accommodation/host/dashboard.html` (1 onclick, 1 onsubmit)
- `templates/accommodation/host/property_documents.html` (1 onsubmit)
- `templates/accommodation/host/property_manage.html` (1 onclick)
- `templates/accommodation/host/rooms.html` (2 onsubmit)

#### JS Modules Requiring Migration (Priority Order)
**Priority 1 - Transport/Driver/Transport Admin**
- `static/js/modules/transport/driver-dashboard.js` (23 innerHTML, 7 setTimeout, 3 setInterval)
- `static/js/modules/transport/rider_status_sync.js` (14 innerHTML, 2 setTimeout, 2 setInterval)
- `static/js/modules/transport/rider_matching.js` (2 innerHTML, 3 setTimeout)
- `static/js/modules/transport/driver_alerts.js` (2 setInterval)
- `static/js/modules/transport/driver_offer_poll.js` (1 setInterval)
- `static/js/modules/transport/driver-dashboard-map.js` (1 setTimeout)
- `static/js/modules/transport/driver-pickup-route.js` (1 setTimeout)
- `static/js/modules/transport/base.js` (5 innerHTML, 1 setTimeout)
- `static/js/modules/transport/dashboard.js` (4 innerHTML, 2 setTimeout, 1 setInterval)
- `static/js/modules/transport/accommodation_pane.js` (6 innerHTML)
- `static/js/modules/transport/dropoff-search.js` (2 innerHTML, 2 setTimeout)
- `static/js/modules/transport/pickup-search.js` (2 innerHTML, 2 setTimeout)
- `static/js/modules/transport/trips_panel.js` (5 innerHTML)
- `static/js/modules/transport/offers-poller.js` (1 setTimeout)
- `static/js/modules/transport/road-route-preview.js` (1 setTimeout)

**Priority 2 - Admin/Events/Accommodation Modules**
- `static/js/modules/admin/moderator_dashboard.js` (7 innerHTML, 6 setTimeout)
- `static/js/modules/admin/compliance-pdf-viewer.js` (1 innerHTML)
- `static/js/modules/events/event-create.js` (11 innerHTML)
- `static/js/modules/events/event-register.js` (7 innerHTML)
- `static/js/modules/events/guest-coordination.js` (1 innerHTML, 1 setTimeout)
- `static/js/modules/accommodation/checkout.js` (11 innerHTML, 1 setTimeout)
- `static/js/modules/accommodation/confirmation.js` (1 setTimeout)
- `static/js/modules/accommodation/detail.js` (5 innerHTML, 1 setTimeout)
- `static/js/modules/accommodation/explore.js` (3 innerHTML, 1 setTimeout)
- `static/js/modules/accommodation/guest_roster.js` (4 innerHTML)
- `static/js/modules/accommodation/host-dashboard-enhanced.js` (1 innerHTML, 2 setTimeout, 1 setInterval)
- `static/js/modules/accommodation/host-dashboard.js` (2 setTimeout)
- `static/js/modules/accommodation/search.js` (2 innerHTML, 1 setTimeout)
- `static/js/modules/admin/admin_moderation.js` (4 innerHTML, 6 setTimeout)
- `static/js/modules/owner/backups.js` (4 innerHTML, 2 setInterval)

**Priority 3 - User/Global/Theme Modules**
- `static/js/global/theme-manager.js` (4 innerHTML, 2 setTimeout)
- `static/js/global/media-manager.js` (12 innerHTML, 3 setTimeout)
- `static/js/global/frontend-console-tracker.js` (1 setTimeout)
- `static/js/global/notifications-store.js` (1 setTimeout)
- `static/js/modules/user/dashboard-shell.js` (6 innerHTML)
- `static/js/modules/user/events-calendar.js` (1 innerHTML, 2 setInterval)
- `static/js/modules/user/kyc-draft.js` (1 setTimeout)
- `static/js/modules/user/selfie-capture.js` (1 innerHTML, 1 setTimeout)
- `static/js/modules/user/user-dashboard.js` (3 innerHTML)

### Proposed Migration Strategy

#### Phase 1: Foundation (COMPLETED - 2026-12-16)
- [x] Create Trusted Types policies (`static/js/trusted-types.js`)
- [x] Load trusted-types.js before all other scripts in `base.html`
- [x] Document audit in `CSP_STRICT_AUDIT.md`
- [x] Create branch `feat/csp-strict-migration`

#### Phase 2: Template Migration (Inline Handlers → Delegated Listeners)
**Pattern:**
```html
<!-- BEFORE -->
<button onclick="saveSettings()">Save</button>

<!-- AFTER -->
<button data-action="save-settings">Save</button>
```

**JS Module (delegated listener):**
```javascript
document.addEventListener('click', e => {
  const action = e.target.closest('[data-action]');
  if (!action) return;
  switch (action.dataset.action) {
    case 'save-settings': saveSettings(); break;
    case 'toggle-section': toggleSection(action.dataset.target); break;
  }
});
```

**Priority Templates (start here):**
1. `templates/admin/settings.html` (28 onclick)
2. `templates/owner/wallet_settings.html` (24 onclick, 6 onchange)
3. `templates/owner/aggregator_settings.html` (15 onclick)
4. `templates/owner/compliance_settings.html` (18 onclick)
5. `templates/events/admin/events.html` (21 onclick)

#### Phase 3: JS Module Migration (innerHTML → Trusted Types)
**Pattern:**
```javascript
// BEFORE
element.innerHTML = `<div class="ride">${ride.name}</div>`;

// AFTER - Option A: Trusted Types
element.innerHTML = trustedTypes.html.createHTML(`<div class="ride">${ride.name}</div>`);

// AFTER - Option B: Safe DOM (preferred)
const div = document.createElement('div');
div.className = 'ride';
div.textContent = ride.name;
element.appendChild(div);
```

**Priority JS Modules:**
1. `static/js/modules/transport/driver-dashboard.js` (23 innerHTML)
2. `static/js/modules/transport/rider_status_sync.js` (14 innerHTML)
3. `static/js/modules/admin/moderator_dashboard.js` (7 innerHTML)
4. `static/js/modules/accommodation/checkout.js` (11 innerHTML)
5. `static/js/modules/events/event-create.js` (11 innerHTML)

#### Phase 4: Enable Strict Mode
```bash
# Via admin UI or SystemConfig
CSP_STRICT_ENFORCE=true
```

CSP will then include:
```
require-trusted-types-for 'script';
trusted-types html url style;
script-src-attr 'none';
style-src-attr 'none';
```

#### Phase 5: Test & Deploy
1. Enable in staging, monitor CSP violations at `/csp-report`
2. Fix remaining violations
3. Deploy to production with monitoring

### Security Considerations
- ⚠️ **Do NOT enable `CSP_STRICT_ENFORCE=true` until ALL violations are fixed** - will break app completely
- ⚠️ Report-only header MUST remain active throughout migration
- ⚠️ Trusted Types polyfill needed for older browsers (optional)
- ⚠️ Bootstrap modals/dropdowns/tooltips rely on inline handlers - must be migrated first
- ✅ Current report-only header logs violations - use to track progress
- ✅ Trusted Types policies created with minimal sanitization - extend as needed

### Related Backlog Items
- HTTP/2 enablement (Phase 5) - separate infrastructure task
- Bootstrap self-hosting (Phase 11) - COMPLETED
- Icon font subsetting (Phase 6) - COMPLETED
- Critical CSS inlining (Phase 7) - COMPLETED
- JS minification (Phase 8) - COMPLETED
- user-theme.css caching (Phase 10) - COMPLETED

### Dependencies
- Requires formal authorization per AGENTS.md §34, §48 (security controls)
- Must coordinate with any ongoing template/JS refactoring
- Bootstrap modal/dropdown/tooltip JS must be migrated before enforcement
- Third-party widgets (if any) must be audited

### Priority & Effort
- **Priority**: High (security hardening, eliminates CSP report-only warnings)
- **Estimated Effort**: Large (2-4 weeks for full migration)
  - Phase 2 (templates): ~1 week
  - Phase 3 (JS modules): ~1-2 weeks
  - Phase 4-5 (test/deploy): ~3-5 days
- **Dependencies**: Requires formal authorization per AGENTS.md §34, §48
- **Risk if deferred**: Continued CSP report-only warnings, no strict CSP protection

### Tracking Checklist
| Task | Status | Notes |
|------|--------|-------|
| Audit complete | ✅ | Documented in CSP_STRICT_AUDIT.md |
| Trusted Types policies | ✅ | static/js/trusted-types.js |
| trusted-types.js in base.html | ✅ | Loads before other scripts |
| Branch created | ✅ | feat/csp-strict-migration |
| Phase 2: Template migration | ⬜ | Start with admin/settings.html |
| Phase 3: JS module migration | ⬜ | Start with transport/driver-dashboard.js |
| Phase 4: Enable strict (staging) | ⬜ | After 0 violations |
| Phase 5: Production deploy | ⬜ | With monitoring |

### Related Issues
- CSP upgrade-insecure-requests in report-only (fixed in Phase 1 of perf branch)
- Bootstrap modal/dropdown/tooltip inline handlers
- Any third-party widgets using inline handlers

---

*Backlog entry created 2026-12-16 for CSP Strict Migration. All audit data captured above so future implementers need not re-audit.*

---

## Tourism Media authorization integration — deferred handoff

**Status:** Deferred / not implemented. **Owner:** Tourism implementation workstream. **Dependency:** PR #331's Media Storage Portability authorization seam and the approved Tourism Phase 0/Phase 1 domain model decision.

### Why this is tracked

PR #331 deliberately fails closed for Tourism because the repository does not yet provide a completed canonical Tourism resource/organisation permission path that can prove media ownership. This is intentional security behavior, not a missing role grant. Tourism media must connect to the shared Media module only after its own persisted resource and permission model are implemented.

### Where future implementers connect

After PR #331 is merged, connect the Tourism-owned resolver at the explicit Tourism branch in:

- `app/media/routes.py::_can_manage_entity_media()` — write/manage authorization (currently returns `False` for Tourism).
- `app/media/routes.py::_media_record_is_public()` — public-read authorization (currently returns `False` for Tourism).
- `app/config.py::MEDIA_MODULE_CONFIG["tourism"]` — remains `is_public = False` until domain-aware public-read authorization is implemented.

See Section 17, **Media storage integration handoff — intentionally deferred**, in `docs/tourism/tourism_module_contract.md` on `feature/tourism` for the implementation contract.

### Required work

1. Complete the approved Tourism domain-model selection; identify the canonical persisted media-owning resource and its stable public ID. Do not assume an unimplemented proposed class exists.
2. Implement a Tourism-owned authorization resolver in `app/tourism` that loads the real resource and derives current individual/organisation ownership from persisted Identity and provider-participation records.
3. Enforce active organisation membership and the exact scoped permission. A global `tourism_admin` role, arbitrary UUID, client-supplied organisation ID or historical uploader must not grant access.
4. Delegate the shared Media write/manage decision to that resolver.
5. Delegate the shared Media public-read decision to the real listing/publication/readiness state. Draft, suspended, unapproved, deleted or module-disabled resources remain inaccessible to the public.
6. Enforce `MODULE_FLAGS["tourism"]` on every Tourism-facing media path.
7. Add PostgreSQL tests for individual and organisation ownership, cross-operator denial, permission denial, forged references, publication visibility, deleted/suspended/unapproved states and module-disabled behavior. Re-run the shared Media and affected module regressions.

### Do not do

- Do not change Tourism's fail-closed return to `True` just to make uploads work.
- Do not make Tourism media public by flipping the configuration flag alone.
- Do not reuse KYC, Events, Accommodation or Transport ownership rules as a shortcut.
- Do not add Tourism schema/model assumptions, Wallet changes, payment activation or production changes under PR #331.

**Acceptance:** Tourism media is supported only when its canonical resource and permission service are implemented, both Media integration points are connected, and the PostgreSQL authorization/visibility regression suite passes. Until then, Tourism media remains explicitly unsupported and private.
