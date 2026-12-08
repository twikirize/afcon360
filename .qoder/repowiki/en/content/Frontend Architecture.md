# Frontend Architecture

<cite>
**Referenced Files in This Document**
- [app.py](file://app.py)
- [base.html](file://templates/base.html)
- [style.css](file://static/css/global/style.css)
- [theme-variables.css](file://static/css/global/theme-variables.css)
- [main.js](file://static/js/global/main.js)
- [theme-manager.js](file://static/js/global/theme-manager.js)
</cite>

## Table of Contents
1. [Introduction](#introduction)
2. [Project Structure](#project-structure)
3. [Core Components](#core-components)
4. [Architecture Overview](#architecture-overview)
5. [Detailed Component Analysis](#detailed-component-analysis)
6. [Dependency Analysis](#dependency-analysis)
7. [Performance Considerations](#performance-considerations)
8. [Troubleshooting Guide](#troubleshooting-guide)
9. [Conclusion](#conclusion)

## Introduction
This document explains the Pamoja platform’s frontend architecture with a focus on:
- Jinja2 template organization by domain modules (accommodation, transport, wallet, events, admin, user)
- Bootstrap 5 styling and global CSS architecture including theme variables and dark mode
- JavaScript module system for client-side logic, API integration, real-time communication, and progressive web app features
- Asset pipeline, static file organization, and CDN usage
- Guidelines for creating templates, adding components, implementing responsive layouts, accessibility, cross-browser compatibility, performance optimization, and debugging

## Project Structure
The frontend is organized into three primary layers:
- Templates (Jinja2): Domain-scoped pages under templates/ with shared base layout and reusable partials/macros
- Static assets: CSS under static/css/ grouped by global and module scopes; JS under static/js/ grouped by global and module scopes
- Application entry: Flask application bootstrap that wires Socket.IO and exposes template filters and context

```mermaid
graph TB
subgraph "Templates"
B["base.html"]
ACC["templates/accommodation/*"]
TRN["templates/transport/*"]
WAL["templates/wallet/*"]
EVT["templates/events/*"]
ADM["templates/admin/*"]
USR["templates/user/*"]
MAC["templates/macros/*"]
CMP["templates/components/*"]
end
subgraph "Static Assets"
CSSG["static/css/global/*"]
CSSM["static/css/modules/*"]
JSG["static/js/global/*"]
JSM["static/js/modules/*"]
MAN["static/manifest.json"]
SW["static/transport/sw.js"]
end
subgraph "App Entry"
APP["app.py"]
end
B --> ACC
B --> TRN
B --> WAL
B --> EVT
B --> ADM
B --> USR
B --> MAC
B --> CMP
B --> CSSG
B --> CSSM
B --> JSG
B --> JSM
B --> MAN
B --> SW
APP --> B
```

**Diagram sources**
- [base.html:1-80](file://templates/base.html#L1-L80)
- [style.css:1-120](file://static/css/global/style.css#L1-L120)
- [theme-variables.css:1-180](file://static/css/global/theme-variables.css#L1-L180)
- [main.js:1-81](file://static/js/global/main.js#L1-L81)
- [theme-manager.js:1-120](file://static/js/global/theme-manager.js#L1-L120)
- [app.py:32-58](file://app.py#L32-L58)

**Section sources**
- [base.html:1-80](file://templates/base.html#L1-L80)
- [app.py:32-58](file://app.py#L32-L58)

## Core Components
- Base layout and shell: The root template provides meta tags, CSRF token injection, social metadata, CDN links for Bootstrap and icons, theme variable stylesheets, global and module CSS, PWA manifest, and the main navigation header with desktop and mobile drawer. It also includes impersonation banner logic and flash message rendering.
- Global CSS: Defines typography, color tokens, header/nav/drawer/footer styles, responsive breakpoints, and dark-mode support.
- Theme variables: Centralized design tokens for brand colors, semantic colors, spacing, radius, shadows, transitions, z-index, and accessibility overrides. Includes dark/light modes and high-contrast presets.
- JavaScript modules:
  - Main UI: Mobile drawer toggle, accordion behavior, keyboard handling, and link interactions
  - Theme manager: User preference loading, live preview, persistence via API, dashboard theming, and accessibility controls

**Section sources**
- [base.html:1-80](file://templates/base.html#L1-L80)
- [style.css:1-120](file://static/css/global/style.css#L1-L120)
- [theme-variables.css:1-180](file://static/css/global/theme-variables.css#L1-L180)
- [main.js:1-81](file://static/js/global/main.js#L1-L81)
- [theme-manager.js:1-120](file://static/js/global/theme-manager.js#L1-L120)

## Architecture Overview
The frontend follows a server-rendered Jinja2 approach with Bootstrap 5 and modular CSS/JS:
- Template inheritance: Pages extend base.html to inherit head, scripts, navigation, and footer
- CSS layering: Bootstrap + theme variables + generated/global-theme + user/event themes + global style.css + module-specific CSS
- JS layering: Global utilities (drawer, theme manager) plus domain-specific modules under static/js/modules
- Real-time: Socket.IO is wired through the application entry point and can be used by domain modules
- PWA: Manifest and service worker are referenced from the base template

```mermaid
sequenceDiagram
participant Browser as "Browser"
participant Flask as "Flask App (app.py)"
participant Templates as "Jinja2 Templates"
participant Static as "Static Assets"
participant CDN as "CDN (Bootstrap/Icons)"
participant ThemeAPI as "Theme API"
Browser->>Flask : HTTP GET /page
Flask->>Templates : Render base.html + page template
Templates->>Static : Include CSS/JS via url_for()
Templates->>CDN : Load Bootstrap & Icons
Templates-->>Browser : HTML with <head>, <body>, nav, content
Browser->>Static : Request CSS/JS
Browser->>ThemeAPI : GET /theme/api/preferences
ThemeAPI-->>Browser : JSON preferences
Browser->>Browser : Apply ThemeManager (live preview)
Browser->>ThemeAPI : POST /theme/preferences/save
ThemeAPI-->>Browser : Success
```

**Diagram sources**
- [app.py:32-58](file://app.py#L32-L58)
- [base.html:18-78](file://templates/base.html#L18-L78)
- [theme-manager.js:49-96](file://static/js/global/theme-manager.js#L49-L96)
- [theme-manager.js:246-301](file://static/js/global/theme-manager.js#L246-L301)

## Detailed Component Analysis

### Jinja2 Template System
- Base template responsibilities:
  - Meta tags for SEO, CSRF, authentication state, correlation ID
  - Social media tags and favicon/PWA icons
  - Bootstrap and icon CDNs
  - Theme stylesheet cascade order (global, user, event)
  - Global and module CSS inclusion
  - Dark-mode override layer
  - Header with role-aware navigation and mobile drawer
  - Impersonation banner and timer logic
  - Flash messages and content blocks
- Domain modules:
  - Accommodation, Transport, Wallet, Events, Admin, User each have dedicated template directories
  - Reusable partials live under templates/components/
  - Macros live under templates/macros/ for form, UI, booking, and admin helpers
- Template inheritance pattern:
  - Extend base.html for consistent shell
  - Use block overrides for title, meta_description, extra_css, styles, head
  - Include partials for common UI elements like notification bell and message button

```mermaid
flowchart TD
Start(["Render Page"]) --> LoadBase["Load base.html"]
LoadBase --> InjectMeta["Inject CSRF, auth, OG tags"]
InjectMeta --> LoadCSS["Load Bootstrap, theme variables, global CSS"]
LoadCSS --> LoadModuleCSS["Load module-specific CSS"]
LoadModuleCSS --> RenderHeader["Render header/nav/drawer"]
RenderHeader --> RenderContent["Render page content block"]
RenderContent --> RenderFooter["Render footer"]
RenderFooter --> End(["Deliver HTML"])
```

**Diagram sources**
- [base.html:1-80](file://templates/base.html#L1-L80)
- [base.html:295-790](file://templates/base.html#L295-L790)

**Section sources**
- [base.html:1-80](file://templates/base.html#L1-L80)
- [base.html:295-790](file://templates/base.html#L295-L790)

### Bootstrap 5 Styling and Global CSS Architecture
- Bootstrap 5 is loaded via CDN for rapid baseline styling and components
- Global CSS defines:
  - Typography, buttons, banners, header, desktop nav, mobile drawer, footer
  - Responsive breakpoints for tablet/mobile
  - Focus indicators and accessibility-friendly touch targets
- Module CSS is scoped per feature area under static/css/modules/
- Dark mode is implemented via CSS variables and body class toggles

```mermaid
graph LR
A["Bootstrap CSS (CDN)"] --> B["Theme Variables"]
B --> C["Global Style.css"]
C --> D["Module CSS (per feature)"]
D --> E["Page Styles (block styles)"]
```

**Diagram sources**
- [base.html:18-60](file://templates/base.html#L18-L60)
- [style.css:1-120](file://static/css/global/style.css#L1-L120)

**Section sources**
- [base.html:18-60](file://templates/base.html#L18-L60)
- [style.css:1-120](file://static/css/global/style.css#L1-L120)

### Theme Variables, Dark Mode, and Accessibility
- Theme variables centralize brand colors, semantic tokens, spacing, radius, shadows, transitions, and z-index
- Dark mode:
  - System preference detection via prefers-color-scheme
  - Explicit light/dark classes applied by ThemeManager
- Accessibility:
  - High contrast presets
  - Dyslexic font mode
  - Reduced motion
  - Focus-visible outlines
  - Touch target sizing for mobile

```mermaid
classDiagram
class ThemeVariables {
+brand colors
+semantic colors
+spacing scale
+radius scale
+shadows
+transitions
+z-index stack
+accessibility overrides
}
class ThemeManager {
+loadUserPreferences()
+applyPreferences()
+applyDarkMode()
+saveUserPreferences()
+resetToDefaults()
+setupEventListeners()
}
ThemeManager --> ThemeVariables : "reads/writes CSS variables"
```

**Diagram sources**
- [theme-variables.css:1-180](file://static/css/global/theme-variables.css#L1-L180)
- [theme-variables.css:180-379](file://static/css/global/theme-variables.css#L180-L379)
- [theme-manager.js:1-120](file://static/js/global/theme-manager.js#L1-L120)
- [theme-manager.js:134-236](file://static/js/global/theme-manager.js#L134-L236)
- [theme-manager.js:246-301](file://static/js/global/theme-manager.js#L246-L301)

**Section sources**
- [theme-variables.css:1-180](file://static/css/global/theme-variables.css#L1-L180)
- [theme-variables.css:180-379](file://static/css/global/theme-variables.css#L180-L379)
- [theme-manager.js:1-120](file://static/js/global/theme-manager.js#L1-L120)
- [theme-manager.js:134-236](file://static/js/global/theme-manager.js#L134-L236)
- [theme-manager.js:246-301](file://static/js/global/theme-manager.js#L246-L301)

### JavaScript Module System
- Global UI:
  - Mobile drawer open/close, overlay click-to-close, Escape key handling
  - Accordion expand/collapse within drawer
  - Auto-close drawer on link click
- Theme Manager:
  - Loads user preferences via ThemeStore or direct fetch
  - Applies font scale, dyslexic font, high contrast, color blindness filter, dark/light mode, reduced motion, reading width, compact mode, custom accent
  - Live preview with manual save/reset
  - Dashboard color customization and preset application
  - Toast notifications using Bootstrap or fallback

```mermaid
sequenceDiagram
participant DOM as "DOM"
participant MainJS as "main.js"
participant ThemeMgr as "theme-manager.js"
participant API as "Theme API"
DOM->>MainJS : Click hamburger
MainJS->>DOM : Toggle drawer classes & aria attributes
DOM->>ThemeMgr : Initialize
ThemeMgr->>API : GET /theme/api/preferences
API-->>ThemeMgr : Preferences JSON
ThemeMgr->>DOM : Apply CSS variables & classes
DOM->>ThemeMgr : Change setting (e.g., dark mode)
ThemeMgr->>DOM : Live preview update
DOM->>ThemeMgr : Save settings
ThemeMgr->>API : POST /theme/preferences/save
API-->>ThemeMgr : Success
```

**Diagram sources**
- [main.js:1-81](file://static/js/global/main.js#L1-L81)
- [theme-manager.js:49-96](file://static/js/global/theme-manager.js#L49-L96)
- [theme-manager.js:134-236](file://static/js/global/theme-manager.js#L134-L236)
- [theme-manager.js:246-301](file://static/js/global/theme-manager.js#L246-L301)

**Section sources**
- [main.js:1-81](file://static/js/global/main.js#L1-L81)
- [theme-manager.js:1-120](file://static/js/global/theme-manager.js#L1-L120)
- [theme-manager.js:134-236](file://static/js/global/theme-manager.js#L134-L236)
- [theme-manager.js:246-301](file://static/js/global/theme-manager.js#L246-L301)

### Real-Time Communication (Socket.IO)
- The application entry point initializes Socket.IO and runs the Flask app with socketio.run
- Domain modules can connect to channels for live updates (e.g., transport tracking, accommodation bookings)
- Ensure CSP allows WebSocket connections where needed

```mermaid
sequenceDiagram
participant Client as "Browser JS"
participant SocketIO as "Socket.IO Server"
participant Module as "Domain Module"
Client->>SocketIO : Connect
SocketIO-->>Client : Connected
Module->>SocketIO : Emit event (e.g., location update)
SocketIO-->>Client : Broadcast event
Client->>Client : Update UI (maps, lists)
```

**Diagram sources**
- [app.py:156-168](file://app.py#L156-L168)

**Section sources**
- [app.py:156-168](file://app.py#L156-L168)

### Progressive Web App Features
- PWA manifest and iOS icons are linked in base.html
- Service worker is available under static/transport/sw.js
- Offline fallback page exists at static/offline.html

```mermaid
graph TB
Base["base.html"] --> Manifest["static/manifest.json"]
Base --> Icon["static/icons/icon-192.png"]
Base --> SW["static/transport/sw.js"]
SW --> Offline["static/offline.html"]
```

**Diagram sources**
- [base.html:66-78](file://templates/base.html#L66-L78)

**Section sources**
- [base.html:66-78](file://templates/base.html#L66-L78)

### Asset Pipeline and Static File Organization
- CSS:
  - Global styles under static/css/global/
  - Module styles under static/css/modules/<feature>/
  - Generated theme CSS referenced via url_for()
- JS:
  - Global utilities under static/js/global/
  - Feature modules under static/js/modules/<feature>/
- CDN:
  - Bootstrap CSS and Bootstrap Icons via jsdelivr
  - FontAwesome via cdnjs
- Static references:
  - All local assets referenced via url_for('static', filename=...) in templates

**Section sources**
- [base.html:18-60](file://templates/base.html#L18-L60)

## Dependency Analysis
- Template dependencies:
  - base.html depends on global CSS, theme variables, and module CSS
  - Domain templates depend on base.html and include partials/macros
- JS dependencies:
  - main.js handles core UI interactions
  - theme-manager.js depends on ThemeStore or direct API calls
- App entry dependencies:
  - app.py imports create_app, Config, and socketio
  - Exposes template filters and context processors

```mermaid
graph LR
Base["base.html"] --> CSSG["global/style.css"]
Base --> TV["theme-variables.css"]
Base --> ModCSS["modules/*"]
Base --> MainJS["global/main.js"]
Base --> ThemeMgr["global/theme-manager.js"]
App["app.py"] --> Base
App --> SocketIO["socketio.run"]
```

**Diagram sources**
- [base.html:18-60](file://templates/base.html#L18-L60)
- [app.py:32-58](file://app.py#L32-L58)
- [app.py:156-168](file://app.py#L156-L168)

**Section sources**
- [base.html:18-60](file://templates/base.html#L18-L60)
- [app.py:32-58](file://app.py#L32-L58)
- [app.py:156-168](file://app.py#L156-L168)

## Performance Considerations
- Minimize render-blocking resources:
  - Keep critical CSS inlined or minimal; defer non-critical module CSS
  - Use CDN for third-party libraries (already configured)
- Optimize images and icons:
  - Serve appropriate sizes; use SVG where possible
- Reduce reflows:
  - Avoid heavy DOM manipulation in hot paths; batch updates
- Theme switching:
  - Prefer CSS variables over inline styles; avoid frequent class toggles
- Network requests:
  - Cache theme preferences; debounce save operations
- Real-time:
  - Throttle Socket.IO events; coalesce updates for maps/lists

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Drawer not opening:
  - Verify hamburgerBtn, mobileDrawer, and drawerOverlay IDs exist
  - Check main.js event listeners and aria attributes
- Theme not applying:
  - Confirm theme-variables.css loads before other styles
  - Ensure ThemeManager initialization succeeds and preferences load
  - Validate CSRF token meta tag presence for save requests
- Dark mode issues:
  - Check body class toggles and prefers-color-scheme media queries
  - Inspect CSS variable overrides in browser devtools
- Socket.IO connectivity:
  - Confirm socketio.run is used in app.py
  - Check CORS and CSP policies for WebSocket connections
- PWA not installing:
  - Verify manifest.json is reachable and valid
  - Ensure service worker is registered and offline.html is served

**Section sources**
- [main.js:1-81](file://static/js/global/main.js#L1-L81)
- [theme-manager.js:49-96](file://static/js/global/theme-manager.js#L49-L96)
- [theme-manager.js:246-301](file://static/js/global/theme-manager.js#L246-L301)
- [app.py:156-168](file://app.py#L156-L168)

## Conclusion
Pamoja’s frontend combines a robust Jinja2 template system with Bootstrap 5 and a modular CSS/JS architecture. The base template standardizes the shell, while domain templates provide focused functionality. Theme variables and the ThemeManager deliver flexible theming and accessibility. Socket.IO enables real-time features, and PWA assets support offline capabilities. Following the guidelines here will help maintain consistency, performance, and accessibility across the platform.