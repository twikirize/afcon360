# CSRF Protection & Token Management

<cite>
**Referenced Files in This Document**
- [app/__init__.py](file://app/__init__.py)
- [app/extensions.py](file://app/extensions.py)
- [app/utils/security.py](file://app/utils/security.py)
- [app/config.py](file://app/config.py)
- [templates/accommodation/admin/properties.html](file://templates/accommodation/admin/properties.html)
- [templates/accommodation/admin/booking_detail.html](file://templates/accommodation/admin/booking_detail.html)
- [tests/test_driver_location_csrf_refresh.py](file://tests/test_driver_location_csrf_refresh.py)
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
This document explains the CSRF protection strategy used across the application, focusing on token generation, validation, and security policies. It covers how tokens are created during form rendering, validated on submission, and automatically renewed for long-lived or AJAX-driven workflows. It also documents integration with Flask-WTF, token storage strategies, cross-site request forgery prevention techniques, and error handling for invalid or expired tokens. Finally, it addresses security considerations such as token expiration, same-site cookie policies, and mitigation approaches for different client types including web browsers, mobile apps, and third-party integrations.

## Project Structure
CSRF protection is implemented through a combination of:
- Application bootstrap that initializes Flask-WTF’s CSRFProtect and registers global context processors to inject tokens into templates.
- Configuration options controlling CSRF behavior, headers, fields, time limits, and strictness.
- A dedicated endpoint to issue fresh tokens without rotating session state.
- A custom error handler that distinguishes between missing, invalid, and expired tokens for JSON clients.
- Utility helpers to validate tokens from multiple sources (form, header, cookie).
- Templates embedding CSRF tokens in forms and JavaScript payloads.

```mermaid
graph TB
A["Flask App<br/>create_app()"] --> B["extensions.py<br/>CSRFProtect init"]
A --> C["app/__init__.py<br/>Context processor injects csrf_token"]
A --> D["app/__init__.py<br/>/api/csrf-token endpoint"]
A --> E["app/__init__.py<br/>CSRFError handler"]
F["app/config.py<br/>WTF_CSRF_* settings"] --> B
G["Templates<br/>hidden inputs + JS headers"] --> H["Flask-WTF CSRF middleware"]
I["Mobile API Blueprint<br/>csrf.exempt(mobile_api_bp)"] --> J["Bearer-only endpoints"]
K["app/utils/security.py<br/>validate_csrf() helper"] --> H
```

**Diagram sources**
- [app/__init__.py:2324-2339](file://app/__init__.py#L2324-L2339)
- [app/__init__.py:3010-3049](file://app/__init__.py#L3010-L3049)
- [app/extensions.py:23-24](file://app/extensions.py#L23-L24)
- [app/config.py:470-477](file://app/config.py#L470-L477)
- [app/utils/security.py:370-397](file://app/utils/security.py#L370-L397)

**Section sources**
- [app/__init__.py:2324-2339](file://app/__init__.py#L2324-L2339)
- [app/__init__.py:3010-3049](file://app/__init__.py#L3010-L3049)
- [app/extensions.py:23-24](file://app/extensions.py#L23-L24)
- [app/config.py:470-477](file://app/config.py#L470-L477)
- [app/utils/security.py:370-397](file://app/utils/security.py#L370-L397)

## Core Components
- Flask-WTF CSRFProtect initialization and configuration via extensions and config modules.
- Global context processor injecting both raw token string and callable token function into templates.
- Dedicated /api/csrf-token endpoint returning a fresh signed token without rotating session secrets.
- Custom CSRFError handler providing structured JSON responses for JSON clients and redirecting browser clients.
- Utility validate_csrf helper supporting form, header, and cookie token extraction.
- Template patterns embedding CSRF tokens in hidden fields and attaching them to AJAX requests.

**Section sources**
- [app/extensions.py:23-24](file://app/extensions.py#L23-L24)
- [app/config.py:470-477](file://app/config.py#L470-L477)
- [app/__init__.py:2324-2339](file://app/__init__.py#L2324-L2339)
- [app/__init__.py:3010-3049](file://app/__init__.py#L3010-L3049)
- [app/utils/security.py:370-397](file://app/utils/security.py#L370-L397)

## Architecture Overview
The CSRF architecture integrates Flask-WTF middleware with application-level token injection and renewal mechanisms. Browser-based forms embed tokens; AJAX clients can refresh tokens via a protected endpoint; mobile APIs bypass CSRF by design using bearer tokens.

```mermaid
sequenceDiagram
participant Client as "Browser Client"
participant Template as "Jinja Template"
participant Context as "Context Processor"
participant FlaskWTF as "Flask-WTF CSRF Middleware"
participant Endpoint as "Protected Route"
participant Refresh as "/api/csrf-token"
Client->>Template : GET page
Template->>Context : render template
Context-->>Template : inject raw_csrf_token + csrf_token()
Template-->>Client : HTML with hidden csrf_token
Client->>Endpoint : POST with csrf_token
Endpoint->>FlaskWTF : validate_csrf(token)
FlaskWTF-->>Endpoint : valid or raise CSRFError
Endpoint-->>Client : success response
Note over Client,Refresh : For AJAX or long sessions
Client->>Refresh : GET /api/csrf-token (auth required)
Refresh-->>Client : {csrf_token}
Client->>Endpoint : POST with refreshed token
Endpoint->>FlaskWTF : validate_csrf(refreshed_token)
FlaskWTF-->>Endpoint : valid
Endpoint-->>Client : success response
```

**Diagram sources**
- [app/__init__.py:2324-2339](file://app/__init__.py#L2324-L2339)
- [app/__init__.py:3010-3049](file://app/__init__.py#L3010-L3049)
- [app/utils/security.py:370-397](file://app/utils/security.py#L370-L397)

## Detailed Component Analysis

### CSRF Initialization and Configuration
- CSRFProtect is instantiated in extensions and initialized in create_app.
- Configuration controls enablement, secret key, time limit, SSL strictness, accepted headers, field name, default checks, and HTTP methods.

Key behaviors:
- Default enabled with configurable time window.
- Accepts tokens from configured headers and form fields.
- Applies to specified HTTP methods by default.

**Section sources**
- [app/extensions.py:23-24](file://app/extensions.py#L23-L24)
- [app/config.py:470-477](file://app/config.py#L470-L477)

### Token Injection into Templates
- A context processor generates a single signed token per request and exposes both a raw string and a callable function.
- Templates use either the raw token for meta tags and JavaScript or the callable for hidden input fields.

Benefits:
- Avoids double-encoding issues by injecting a plain string.
- Ensures consistent token usage across forms and scripts.

**Section sources**
- [app/__init__.py:2324-2339](file://app/__init__.py#L2324-L2339)

### Token Renewal Endpoint
- The /api/csrf-token endpoint returns a fresh signed token without rotating the session-bound secret.
- Response includes cache-control and vary headers to prevent caching and ensure cookie-scoped freshness.

Use cases:
- Long-lived pages refreshing tokens before expiry.
- AJAX flows obtaining new tokens when previous ones expire.

**Section sources**
- [app/__init__.py:3010-3049](file://app/__init__.py#L3010-L3049)

### CSRF Error Handling
- A custom error handler inspects the CSRFError description to distinguish expired, missing, and invalid tokens.
- JSON clients receive a structured error with a code and refresh URL.
- Browser clients clear the session and redirect to login.

Client differentiation:
- Expired tokens trigger a refresh-and-replay flow.
- Missing or invalid tokens do not auto-retry to avoid amplification.

**Section sources**
- [app/__init__.py:3028-3049](file://app/__init__.py#L3028-L3049)

### Validation Helper
- The validate_csrf utility reads tokens from form data, headers, or cookies for mutating requests.
- Delegates to Flask-WTF’s validator and logs failures.

Integration points:
- Useful for custom decorators or service-layer validations outside standard route handlers.

**Section sources**
- [app/utils/security.py:370-397](file://app/utils/security.py#L370-L397)

### Form Rendering and Submission Patterns
- Admin property moderation forms include hidden csrf_token fields.
- Bulk actions dynamically create hidden inputs and submit forms programmatically.
- Booking detail forms embed tokens for override actions.

Best practices:
- Always include csrf_token in hidden fields for server-rendered forms.
- Attach X-CSRF-Token header for AJAX requests.

**Section sources**
- [templates/accommodation/admin/properties.html:440-502](file://templates/accommodation/admin/properties.html#L440-L502)
- [templates/accommodation/admin/properties.html:552-629](file://templates/accommodation/admin/properties.html#L552-L629)
- [templates/accommodation/admin/booking_detail.html:144-153](file://templates/accommodation/admin/booking_detail.html#L144-L153)

### Mobile API Exemption Strategy
- The mobile API blueprint is explicitly exempted from CSRF because it authenticates via bearer tokens and does not rely on browser cookies.
- This separation ensures cookie-based CSRF remains the boundary for browser clients while native clients use token-based auth.

Security rationale:
- Prevents CSRF from being a false sense of security for bearer-only endpoints.
- Keeps CSRF enforcement focused on browser sessions where it matters most.

**Section sources**
- [app/__init__.py:1822-1831](file://app/__init__.py#L1822-L1831)

### Token Lifecycle Flowchart
```mermaid
flowchart TD
Start(["Request Received"]) --> CheckMethod{"HTTP Method?"}
CheckMethod --> |GET/HEAD/OPTIONS| SkipValidation["Skip CSRF check"]
CheckMethod --> |POST/PUT/PATCH/DELETE| ExtractToken["Extract token from form/header/cookie"]
ExtractToken --> HasToken{"Token present?"}
HasToken --> |No| RaiseMissing["Raise CSRFError (missing)"]
HasToken --> |Yes| Validate["Validate via Flask-WTF"]
Validate --> Valid{"Valid?"}
Valid --> |Yes| Proceed["Proceed to handler"]
Valid --> |No| RaiseInvalid["Raise CSRFError (invalid/expired)"]
RaiseMissing --> HandleError["Custom CSRFError handler"]
RaiseInvalid --> HandleError
HandleError --> |JSON| ReturnJson["Return structured error with refresh_url"]
HandleError --> |HTML| RedirectLogin["Clear session and redirect to login"]
Proceed --> End(["Response Sent"])
ReturnJson --> End
RedirectLogin --> End
```

**Diagram sources**
- [app/__init__.py:3028-3049](file://app/__init__.py#L3028-L3049)
- [app/utils/security.py:370-397](file://app/utils/security.py#L370-L397)

## Dependency Analysis
CSRF protection depends on:
- Flask-WTF CSRFProtect extension.
- Application configuration for CSRF behavior.
- Context processors for token injection.
- Templates embedding tokens.
- Custom error handling for structured JSON responses.
- Mobile API exemption for bearer-only flows.

```mermaid
graph LR
Config["app/config.py<br/>WTF_CSRF_*"] --> Extensions["app/extensions.py<br/>CSRFProtect"]
Extensions --> AppInit["app/__init__.py<br/>create_app()"]
AppInit --> ContextProc["Context Processor<br/>inject_csrf_token"]
AppInit --> RefreshEP["/api/csrf-token"]
AppInit --> ErrorHandler["CSRFError Handler"]
Templates["Templates<br/>hidden inputs + JS"] --> Middleware["Flask-WTF Middleware"]
Utils["app/utils/security.py<br/>validate_csrf()"] --> Middleware
MobileBP["mobile_api_bp<br/>csrf.exempt"] --> BearerOnly["Bearer-only endpoints"]
```

**Diagram sources**
- [app/config.py:470-477](file://app/config.py#L470-L477)
- [app/extensions.py:23-24](file://app/extensions.py#L23-L24)
- [app/__init__.py:2324-2339](file://app/__init__.py#L2324-L2339)
- [app/__init__.py:3010-3049](file://app/__init__.py#L3010-L3049)
- [app/utils/security.py:370-397](file://app/utils/security.py#L370-L397)

**Section sources**
- [app/config.py:470-477](file://app/config.py#L470-L477)
- [app/extensions.py:23-24](file://app/extensions.py#L23-L24)
- [app/__init__.py:2324-2339](file://app/__init__.py#L2324-L2339)
- [app/__init__.py:3010-3049](file://app/__init__.py#L3010-L3049)
- [app/utils/security.py:370-397](file://app/utils/security.py#L370-L397)

## Performance Considerations
- Token generation is lightweight and cached per request via the context processor.
- Avoid excessive calls to generate_csrf(); reuse the injected token.
- Use the /api/csrf-token endpoint sparingly; it should be called only when tokens expire or for long-lived AJAX sessions.
- Ensure CSRF validation occurs early in the request pipeline to fail fast on invalid submissions.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Expired token errors:
  - Clients should call /api/csrf-token to obtain a fresh token and retry once.
  - Verify WTF_CSRF_TIME_LIMIT aligns with expected session lifetimes.
- Missing token errors:
  - Confirm hidden csrf_token fields are rendered and submitted.
  - For AJAX, ensure X-CSRF-Token header is included.
- Invalid token errors:
  - Check for token tampering or mismatched secrets.
  - Ensure the same session context generated and validated the token.
- Mobile API rejections:
  - Confirm bearer tokens are valid and not revoked.
  - Remember mobile endpoints are CSRF-exempt by design.

Diagnostic references:
- Tests demonstrate backdated token behavior and validation branches for expired vs missing tokens.

**Section sources**
- [tests/test_driver_location_csrf_refresh.py:34-52](file://tests/test_driver_location_csrf_refresh.py#L34-L52)
- [tests/test_driver_location_csrf_refresh.py:81-116](file://tests/test_driver_location_csrf_refresh.py#L81-L116)

## Conclusion
The application implements robust CSRF protection using Flask-WTF with careful attention to token lifecycle management, secure defaults, and client-specific strategies. Tokens are injected consistently into templates, validated across multiple sources, and renewed safely without disrupting concurrent sessions. JSON clients receive actionable error responses, while browser clients are guided back to authentication on session loss. Mobile APIs remain exempt due to their bearer-token model, ensuring CSRF boundaries are applied appropriately across all client types.

[No sources needed since this section summarizes without analyzing specific files]