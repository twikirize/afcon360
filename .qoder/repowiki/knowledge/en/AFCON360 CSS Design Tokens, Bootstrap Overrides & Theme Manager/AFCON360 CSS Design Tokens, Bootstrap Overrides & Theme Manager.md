---
kind: frontend_style
name: AFCON360 CSS Design Tokens, Bootstrap Overrides & Theme Manager
category: frontend_style
scope:
    - '**'
source_files:
    - static/css/global/theme-variables.css
    - static/css/global/style.css
    - static/css/global/dark-mode.css
    - static/css/global/theme-components.css
    - static/css/global/mobile-utilities.css
    - static/js/global/theme-manager.js
    - static/js/global/theme-store.js
    - static/css/modules/transport/base.css
    - static/css/modules/wallet/wallet.css
    - static/css/modules/events/base_events.css
    - static/css/modules/accommodation/host-dashboard.css
    - static/css/modules/admin/admin.css
---

## What system/approach is used

The frontend styling of the AFCON360 Pamoja Platform is a **hand-authored CSS + Bootstrap override** approach. There is no build step, no Tailwind, no Sass/SCSS compilation, and no component library beyond Bootstrap (loaded via CDN in templates). The visual identity is driven by a single design-token file (`static/css/global/theme-variables.css`) that defines brand colors, semantic tokens, typography, spacing, radius, shadows, transitions, z-index, and layout constants as CSS custom properties on `:root`. Component-level styles live in `static/css/global/theme-components.css` and per-module directories under `static/css/modules/{transport,wallet,events,accommodation,admin,user,onboarding,media}/`. Global page chrome lives in `static/css/global/style.css`, with dark-mode overrides in `static/css/global/dark-mode.css`.

A JavaScript runtime layer — `static/js/global/theme-manager.js` (class `ThemeManager`) plus `theme-store.js` — provides user preference persistence (font scale, dyslexic font, high contrast, color-blind filter, dark/light/system mode, reduced motion, reading width, compact mode, custom accent, dashboard color presets) and toggles `body.dark-mode` / `body.light-mode` classes so CSS can react to them.

Fonts are loaded directly from Google Fonts via `@import url(...)` inside `style.css` (Montserrat, Open Sans, DM Sans, DM Mono).

## Key files and packages

- `static/css/global/theme-variables.css` — central design tokens (`--brand-primary`, `--bg-surface`, `--space-*`, `--radius-*`, `--shadow-*`, `--color-primary`, etc.), light/dark defaults, accessibility overrides (`dyslexic-font`, `contrast-yellow-black`, `contrast-white-black`, `reduced-motion`, `user-preferences`).
- `static/css/global/style.css` — base global stylesheet: box-sizing reset, body, `.container`, banners, `.site-header`, hamburger, desktop nav, footer, typography, buttons; also re-declares a small legacy `:root` token set (`--green-dark`, `--gold`, `--header-h`).
- `static/css/global/dark-mode.css` — all rules scoped with `:where(body.dark-mode)` to zero specificity, converting hardcoded light surfaces to theme tokens for pages without `style.css` (auth, reset, KYC, wallet) and for Bootstrap widgets not yet tokenized.
- `static/css/global/theme-components.css` — Bootstrap class overrides (`.btn`, `.card`, `.list-group-item`, `.badge`, `.form-control`, `.table`, `.modal-content`, `.dropdown-menu`, `.alert`) mapped onto the token system.
- `static/css/global/mobile-utilities.css` — responsive helpers: 44px touch targets, `.stack-mobile`, `.hide-mobile`/`.show-mobile`, `.scroll-x-mobile`, safe-area insets, fluid typography/spacing via `clamp()`, image constraints.
- `static/css/global/home.css`, `kyc-ribbon.css`, `public-info-pages.css`, `workspace-context-switcher.css` — additional global modules.
- `static/css/modules/*` — per-domain CSS trees (e.g. `modules/transport/base.css`, `modules/wallet/wallet.css`, `modules/events/base_events.css`, `modules/accommodation/calendar.css`, `modules/admin/admin.css`, `modules/user/shell.css`).
- `static/js/global/theme-manager.js` — `ThemeManager` class: loads preferences from `/theme/api/preferences` or `window.ThemeStore`, applies them via `documentElement.style.setProperty` and `body` class toggles, listens for `prefers-color-scheme` changes, persists via POST to `/theme/preferences/save` and `/theme/reset`, exposes presets (default/dark/blue/purple), and integrates with Bootstrap toasts.
- `static/js/global/theme-store.js` — shared caching layer consumed by `ThemeManager`.
- `static/js/global/main.js`, `script.js` — other global JS.
- `static/manifest.json`, `static/offline.html`, `static/transport/sw.js`, `static/transport/manifest.json` — PWA assets.

## Architecture and conventions

1. **Token-first, then components.** All colors, spacing, radii, shadows, fonts, and z-index values flow through CSS variables declared in `theme-variables.css`. Component CSS (`theme-components.css`, module CSS) references these variables rather than hard-coded hex values. This is the primary mechanism for keeping the UI visually consistent across modules.

2. **Bootstrap as a base, overridden locally.** The project imports Bootstrap (via CDN in templates) and then redefines its utility classes (`.btn`, `.card`, `.form-control`, `.table`, `.modal-content`, `.dropdown-menu`, `.badge`, `.list-group-item`) in `theme-components.css` to apply the AFCON brand palette and spacing. Dark-mode variants for Bootstrap widgets are added in `dark-mode.css` using `:where(body.dark-mode)` selectors.

3. **Dark mode via body class + CSS variables.** `theme-manager.js` sets `body.dark-mode` or `body.light-mode` based on the user's `dark_mode` preference (`system`, `light`, `dark`). `theme-variables.css` contains both `@media (prefers-color-scheme: dark)` blocks and explicit `body.dark-mode` / `body.light-mode` blocks that redefine the same tokens. `dark-mode.css` then maps any remaining hardcoded light-only surfaces to those tokens. The comment in `dark-mode.css` explicitly states every rule uses `:where(body.dark-mode)` for zero specificity so light mode is provably untouched and per-page/module CSS still wins where it disagrees.

4. **Accessibility as first-class tokens.** `theme-variables.css` ships built-in modes: `body.dyslexic-font`, `body.contrast-yellow-black`, `body.contrast-white-black`, `body.reduced-motion`, and `body.user-preferences` (which reads `--user-font-scale`, `--user-font-family`, `--user-line-height`, `--user-letter-spacing`, `--user-word-spacing`, `--user-contrast-filter`). Focus indicators use `:focus-visible` with `--brand-primary` outline.

5. **Responsive strategy is media-query + clamp-based.** Breakpoints are ad-hoc: `max-width: 768px` (mobile stack/hide/show), `min-width: 768px and max-width: 1024px` (tablet refinements), `max-width: 1024px` (touch target sizing). Fluid typography and spacing use `clamp()` in `mobile-utilities.css`. Safe-area insets (`env(safe-area-inset-*)`) support notched phones.

6. **Per-module CSS organization.** Each domain has its own directory under `static/css/modules/<domain>/` with one CSS file per page/view (e.g. `modules/transport/dashboard.css`, `modules/wallet/deposit.css`, `modules/events/forms.css`, `modules/accommodation/host-dashboard.css`). Module CSS typically `@import`s a base file (e.g. `wallet/send.css` → `@import url('wallet.css')`).

7. **User preferences are persisted server-side.** `ThemeManager` fetches from `/theme/api/preferences`, posts to `/theme/preferences/save` and `/theme/reset` with CSRF tokens, and falls back to `window.ThemeStore` when available. A `data-theme-disabled` attribute on `<html>` disables the manager entirely for pages that opt out.

## Conventions and constraints observed

- Brand colors are defined once in `theme-variables.css` (`--brand-primary: #2d5a2d`, `--brand-accent: #ffcc00`, `--brand-primary-dark`, `--brand-primary-light`, `--brand-primary-hover`) and referenced everywhere else via `var(--brand-primary)` etc. New colors should be added as tokens there.
- Spacing follows an 8px base scale (`--space-1` = 4px … `--space-12` = 96px); radii follow `--radius-sm/md/lg/xl/2xl/full`; shadows follow `--shadow-xs` … `--shadow-2xl`.
- Typography tokens (`--font-size-xs` … `--font-size-4xl`, `--font-weight-*`, `--line-height-*`) are preferred over raw `font-size`/`font-weight` values.
- Dark-mode overrides must be written against `:where(body.dark-mode)` (zero specificity) so they never break light mode and always lose to per-page CSS, as documented in `dark-mode.css`.
- Touch targets on interactive elements are sized to at least 44×44px on screens ≤1024px (see `style.css` hamburger/media query and `mobile-utilities.css` `.touch-target`).
- Accessibility hooks (`dyslexic-font`, `contrast-yellow-black`, `contrast-white-black`, `reduced-motion`, `user-preferences`) are applied by toggling `body` classes from `ThemeManager`; new features should consume these classes rather than adding separate branches.
- Fonts are loaded via Google Fonts `@import` statements inside CSS files (no bundler); new fonts should be added there.
- No SCSS/Sass/Tailwind configuration exists anywhere in the repo — the style system is pure CSS + vanilla JS.