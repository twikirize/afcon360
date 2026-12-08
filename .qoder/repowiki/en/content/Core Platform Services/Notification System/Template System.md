# Template System

<cite>
**Referenced Files in This Document**
- [template_loader.py](file://app/notiﬁcations/template_loader.py)
- [models.py](file://app/notiﬁcations/models.py)
- [services.py](file://app/notiﬁcations/services.py)
- [routes.py](file://app/notiﬁcations/routes.py)
- [email_transport.py](file://app/notiﬁcations/email_transport.py)
- [sms_service.py](file://app/notiﬁcations/sms_service.py)
- [_notification_implement.md](file://app/notiﬁcations/_notification_implement.md)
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
10. [Appendices](#appendices)

## Introduction
This document explains the notification template management system with a focus on dynamic template rendering and multi-format support. It covers how HTML email templates, plain text SMS templates, and push notification payloads are loaded, rendered, versioned, and delivered through a unified service layer. It also documents context variable injection, localization considerations, storage model, admin interface integration points, security controls, caching strategy, and migration procedures for template updates.

## Project Structure
The template system lives under the notifications package and integrates with Jinja2 file-based templates stored under `templates/notifications`. The key files are:

- Template loader and renderer: `app/notifications/template_loader.py`
- Storage models including reusable templates: `app/notifications/models.py`
- Delivery orchestration and channel handlers: `app/notifications/services.py`
- Admin and user-facing API routes: `app/notifications/routes.py`
- Email transport implementation: `app/notifications/email_transport.py`
- SMS adapter used by authentication flows: `app/notifications/sms_service.py`
- Implementation notes describing template layout and rendering behavior: `app/notifications/_notification_implement.md`

```mermaid
graph TB
A["NotificationService<br/>orchestrates delivery"] --> B["Channel Handlers<br/>email / sms / push / webhook"]
A --> C["Template Loader<br/>Jinja2 FileSystemLoader"]
C --> D["Filesystem Templates<br/>templates/notifications/{channel}/{type}.{ext}"]
A --> E["Models<br/>NotificationTemplate + Notification"]
E --> C
A --> F["Email Transport<br/>SMTP via settings"]
A --> G["SMS Adapter<br/>Twilio / Africa's Talking"]
H["Admin Routes<br/>settings & aggregators"] --> A
```

**Diagram sources**
- [services.py:61-152](file://app/notiﬁcations/services.py#L61-L152)
- [template_loader.py:8-27](file://app/notiﬁcations/template_loader.py#L8-L27)
- [models.py:357-377](file://app/notiﬁcations/models.py#L357-L377)
- [email_transport.py:35-104](file://app/notiﬁcations/email_transport.py#L35-L104)
- [sms_service.py:39-179](file://app/notiﬁcations/sms_service.py#L39-L179)
- [routes.py:316-438](file://app/notiﬁcations/routes.py#L316-L438)

**Section sources**
- [template_loader.py:1-27](file://app/notiﬁcations/template_loader.py#L1-L27)
- [models.py:357-377](file://app/notiﬁcations/models.py#L357-L377)
- [services.py:61-152](file://app/notiﬁcations/services.py#L61-L152)
- [routes.py:316-438](file://app/notiﬁcations/routes.py#L316-L438)
- [email_transport.py:35-104](file://app/notiﬁcations/email_transport.py#L35-L104)
- [sms_service.py:39-179](file://app/notiﬁcations/sms_service.py#L39-L179)
- [_notification_implement.md:1474-1486](file://app/notiﬁcations/_notification_implement.md#L1474-L1486)

## Core Components
- TemplateLoader: A lightweight Jinja2 wrapper that loads templates from the filesystem and renders them with a context dictionary. It autoescapes HTML/XML content and provides a safe fallback when a template is missing.
- NotificationTemplate: A database-backed reusable template record keyed by type and channel. Its render method delegates to TemplateLoader using a predictable path convention per channel.
- NotificationService: Central orchestrator that resolves channels, applies user preferences, builds recipients, persists notifications, and dispatches through channel handlers. It also exposes helpers for domain-specific notifications (wallet, booking, event).
- EmailTransport: Provider-neutral SMTP sender that reads Owner-managed configuration and sends multipart emails with optional HTML alternatives.
- SMSService: Backward-compatible SMS adapter that routes to Twilio or Africa’s Talking based on owner configuration and enforces message length limits.

Key responsibilities:
- Dynamic rendering: Context variables are injected into templates at delivery time.
- Multi-format support: Separate templates per channel; email uses `.html`, SMS uses `.txt`, and push payloads are constructed by handlers.
- Storage and versioning: Reusable templates are persisted as records with active flags and defaults.
- Security: Autoescaping, provider credential validation, and redaction of secrets in admin responses.

**Section sources**
- [template_loader.py:8-27](file://app/notiﬁcations/template_loader.py#L8-L27)
- [models.py:357-377](file://app/notiﬁcations/models.py#L357-L377)
- [services.py:61-152](file://app/notiﬁcations/services.py#L61-L152)
- [email_transport.py:35-104](file://app/notiﬁcations/email_transport.py#L35-L104)
- [sms_service.py:39-179](file://app/notiﬁcations/sms_service.py#L39-L179)

## Architecture Overview
The template system follows a layered architecture:

- Presentation layer: Filesystem templates under `templates/notifications/{channel}/{type}.{ext}`.
- Rendering layer: TemplateLoader wraps Jinja2 Environment with FileSystemLoader and autoescape.
- Model layer: NotificationTemplate stores reusable templates and delegates rendering to TemplateLoader.
- Service layer: NotificationService coordinates preference checks, recipient resolution, persistence, and channel dispatch.
- Transport layer: Channel handlers use EmailTransport for SMTP and SMSService/Twilio handlers for SMS/WhatsApp.

```mermaid
sequenceDiagram
participant Caller as "Domain Code"
participant Service as "NotificationService"
participant Model as "NotificationTemplate"
participant Loader as "TemplateLoader"
participant FS as "Filesystem Templates"
participant Handler as "Channel Handler"
participant Transport as "Email/SMS Transport"
Caller->>Service : send(user_id, type, title, message, context, channels)
Service->>Model : resolve template if needed
Model->>Loader : render_template(channel/type.ext, context)
Loader->>FS : get_template(path)
FS-->>Loader : template
Loader-->>Model : rendered string
Model-->>Service : rendered body/html
Service->>Handler : deliver(notification, recipient)
Handler->>Transport : send_smtp_email / send_sms
Transport-->>Handler : result
Handler-->>Service : delivery status
Service-->>Caller : Notification record
```

**Diagram sources**
- [services.py:281-527](file://app/notiﬁcations/services.py#L281-L527)
- [models.py:369-374](file://app/notiﬁcations/models.py#L369-L374)
- [template_loader.py:19-25](file://app/notiﬁcations/template_loader.py#L19-L25)
- [email_transport.py:35-104](file://app/notiﬁcations/email_transport.py#L35-L104)
- [sms_service.py:46-83](file://app/notiﬁcations/sms_service.py#L46-L83)

## Detailed Component Analysis

### TemplateLoader
TemplateLoader initializes a Jinja2 Environment with FileSystemLoader rooted at `templates/notifications`. It enables autoescape for HTML/XML and exposes a single render method that returns rendered output or a safe fallback string when a template is not found.

```mermaid
classDiagram
class TemplateLoader {
-env : Environment
+__init__(templates_dir)
+render_template(template_path, context) str
}
```

**Diagram sources**
- [template_loader.py:8-27](file://app/notiﬁcations/template_loader.py#L8-L27)

**Section sources**
- [template_loader.py:1-27](file://app/notiﬁcations/template_loader.py#L1-L27)

### NotificationTemplate and Storage Model
NotificationTemplate stores reusable templates per type and channel, with fields for subject, body template, HTML template, default priority, and active flag. Its render method constructs a channel-aware template path and delegates to TemplateLoader.

```mermaid
classDiagram
class NotificationTemplate {
+id
+type : String
+channel : String
+subject : String
+body_template : Text
+html_template : Text
+default_priority : String
+is_active : Boolean
+render(context) str
}
class TemplateLoader
NotificationTemplate --> TemplateLoader : "delegates rendering"
```

**Diagram sources**
- [models.py:357-377](file://app/notiﬁcations/models.py#L357-L377)
- [template_loader.py:8-27](file://app/notiﬁcations/template_loader.py#L8-L27)

**Section sources**
- [models.py:357-377](file://app/notiﬁcations/models.py#L357-L377)

### NotificationService Orchestration
NotificationService centralizes sending logic, channel resolution, preference enforcement, and handler dispatch. It supports dual delivery for internal users when explicitly requested, maps module attribution, and logs delivery outcomes.

```mermaid
flowchart TD
Start(["send() entry"]) --> ResolveChannels["_resolve_delivery_zone()"]
ResolveChannels --> CheckPrefs{"Preferences allow?"}
CheckPrefs --> |No| Suppress["Suppress and return None"]
CheckPrefs --> |Yes| Persist["Persist Notification row"]
Persist --> LoopChannels["Iterate channels"]
LoopChannels --> ValidateRecipient["Validate recipient per channel"]
ValidateRecipient --> Deliver["Handler.deliver(notification, recipient)"]
Deliver --> LogResult["Log delivery outcome"]
LogResult --> UpdateStatus["Update notification status"]
UpdateStatus --> End(["Return Notification"])
```

**Diagram sources**
- [services.py:204-279](file://app/notiﬁcations/services.py#L204-L279)
- [services.py:281-527](file://app/notiﬁcations/services.py#L281-L527)

**Section sources**
- [services.py:61-152](file://app/notiﬁcations/services.py#L61-L152)
- [services.py:204-279](file://app/notiﬁcations/services.py#L204-L279)
- [services.py:281-527](file://app/notiﬁcations/services.py#L281-L527)

### Email Transport
EmailDeliveryError encapsulates non-secret diagnostics. send_smtp_email validates configuration, builds a multipart message with optional HTML alternative, and sends via SMTP with TLS or SSL. It reads Owner-managed settings and never logs secrets.

```mermaid
flowchart TD
Entry(["send_smtp_email()"]) --> ReadConfig["Resolve email config"]
ReadConfig --> Validate["Validate host/port/tls_ssl/auth/recipients"]
Validate --> BuildMessage["Build EmailMessage with body/html"]
BuildMessage --> Connect["Connect via SMTP_SSL or STARTTLS"]
Connect --> Send["Send message"]
Send --> Result{"Refused?"}
Result --> |Yes| Error["Raise EmailDeliveryError"]
Result --> |No| ReturnProvider["Return provider name"]
```

**Diagram sources**
- [email_transport.py:35-104](file://app/notiﬁcations/email_transport.py#L35-L104)

**Section sources**
- [email_transport.py:1-104](file://app/notiﬁcations/email_transport.py#L1-L104)

### SMS Adapter
SMSService adapts older OTP flows to the current channel handlers. It enforces a global SMS delivery switch, truncates long messages, and routes to Twilio or Africa’s Talking based on owner configuration. Errors are logged without leaking provider details.

```mermaid
flowchart TD
Start(["send_message(phone, message)"]) --> Enabled{"SMS enabled?"}
Enabled --> |No| Disabled["Return disabled error"]
Enabled --> |Yes| Truncate["Truncate > 1600 chars"]
Truncate --> Route{"Provider?"}
Route --> |twilio| Twilio["Call TwilioSmsHandler.deliver"]
Route --> |africa_talking| AT["Initialize SDK and send"]
Route --> |other| Unsupported["Return unsupported error"]
Twilio --> Result["Map result to success/error"]
AT --> Result
Result --> End(["Return dict"])
```

**Diagram sources**
- [sms_service.py:39-179](file://app/notiﬁcations/sms_service.py#L39-L179)

**Section sources**
- [sms_service.py:1-179](file://app/notiﬁcations/sms_service.py#L1-L179)

### Admin Interface Integration Points
Admin endpoints manage communication providers and aggregators, test configurations, and expose read-only views of settings. They validate inputs, encrypt secrets, and redact sensitive values in responses.

```mermaid
sequenceDiagram
participant Admin as "Owner/Super Admin"
participant Routes as "Notifications API Routes"
participant Settings as "CommunicationSettingsService"
participant DB as "Database"
Admin->>Routes : GET /api/notifications/admin/settings
Routes->>Settings : upsert_setting(...)
Settings->>DB : persist encrypted config
DB-->>Settings : saved setting
Settings-->>Routes : serialized setting (redacted)
Routes-->>Admin : JSON response
```

**Diagram sources**
- [routes.py:316-438](file://app/notiﬁcations/routes.py#L316-L438)

**Section sources**
- [routes.py:316-438](file://app/notiﬁcations/routes.py#L316-L438)

### Template Inheritance, Context Variables, and Localization
- Inheritance: Templates are resolved by path convention per channel (`{channel}/{type}.html` for email, `{channel}/{type}.txt` for SMS). Base layouts can be organized under shared directories and included via Jinja2 includes/extends patterns supported by the FileSystemLoader.
- Context variables: The `context` dictionary passed to `render_template` becomes keyword arguments to the Jinja2 template engine, enabling dynamic substitution of user data, links, and localized strings.
- Localization: Because rendering uses standard Jinja2, locale-aware formatting can be achieved by injecting localized strings into the context or by registering custom filters and tests in the Environment setup.

Practical guidance:
- Keep channel-specific templates minimal and reuse common blocks via includes.
- Inject all user-facing strings into context to keep templates free of business logic.
- For localization, pass pre-formatted localized values or register i18n helpers in the Environment initialization.

**Section sources**
- [template_loader.py:8-27](file://app/notiﬁcations/template_loader.py#L8-L27)
- [models.py:369-374](file://app/notiﬁcations/models.py#L369-L374)
- [_notification_implement.md:1474-1486](file://app/notiﬁcations/_notification_implement.md#L1474-L1486)

### Template Storage Model and Versioning Strategy
- Storage: `NotificationTemplate` persists reusable templates with type, channel, subject, body_template, html_template, default_priority, and is_active.
- Versioning: Active templates are selected by type/channel combinations. To introduce changes, create a new template record or update the existing one while preserving history through audit tables and logs. The `is_active` flag allows toggling visibility without deleting prior versions.
- Rendering selection: When rendering, the model chooses the extension based on channel (`html` for email, `txt` otherwise), ensuring consistent file naming conventions.

Operational tips:
- Use descriptive type names aligned with `NotificationType` values.
- Maintain separate body_template and html_template entries where needed.
- Track changes via audit logs and prefer additive versioning for critical communications.

**Section sources**
- [models.py:357-377](file://app/notiﬁcations/models.py#L357-L377)

### Practical Examples
- Creating a custom template:
  - Add a new template file under `templates/notifications/{channel}/{type}.{ext}` following the naming convention.
  - Optionally create a corresponding `NotificationTemplate` record with matching type and channel.
  - Ensure context keys match template placeholders.
- Using context variables:
  - Pass a `context` dictionary to `NotificationService.send(...)` or call `NotificationTemplate.render(context)`.
  - Access variables directly in templates; autoescaping protects against XSS for HTML outputs.
- Testing template rendering:
  - Use the provided test suite under `tests/notifications` to verify rendering paths and channel behavior.
  - For standalone scripts, rely on TemplateLoader rather than Flask’s `render_template` to avoid request-context issues.

**Section sources**
- [_notification_implement.md:1474-1486](file://app/notiﬁcations/_notification_implement.md#L1474-L1486)
- [template_loader.py:19-25](file://app/notiﬁcations/template_loader.py#L19-L25)
- [services.py:281-527](file://app/notiﬁcations/services.py#L281-L527)

### Template Security Considerations
- Autoescaping: HTML/XML content is autoescaped by Jinja2 Environment configuration.
- Input validation: Recipient validation occurs per channel before delivery.
- Provider credentials: Owner-managed settings are encrypted at rest; admin endpoints redact secrets in responses.
- Error handling: Provider exceptions are sanitized to prevent leaking connection or auth material.

**Section sources**
- [template_loader.py:14-17](file://app/notiﬁcations/template_loader.py#L14-L17)
- [routes.py:316-438](file://app/notiﬁcations/routes.py#L316-L438)
- [email_transport.py:93-100](file://app/notiﬁcations/email_transport.py#L93-L100)
- [sms_service.py:71-83](file://app/notiﬁcations/sms_service.py#L71-L83)

### Caching Strategies for Performance
- Template loading: Jinja2 caches compiled templates within the Environment instance, reducing I/O overhead on repeated renders.
- Configuration caching: Owner-managed email settings are resolved from a single authoritative source; consider application-level caching for high-frequency reads if needed.
- Delivery optimization: Prefer batched sends and background tasks for bulk notifications to reduce synchronous latency.

[No sources needed since this section provides general guidance]

### Migration Procedures for Template Updates
- Additive changes: Create new template records or files and toggle `is_active` to roll out changes safely.
- Database migrations: Follow the project’s Alembic workflow to add schema changes for template-related fields if necessary.
- Validation: Run tests under `tests/notifications` to ensure rendering paths remain intact after updates.
- Rollback: Revert to previous active template records and restore original template files.

**Section sources**
- [models.py:357-377](file://app/notiﬁcations/models.py#L357-L377)

## Dependency Analysis
The template system depends on:
- Jinja2 for templating and autoescaping.
- SQLAlchemy models for template persistence and notification tracking.
- Flask extensions for mail and app configuration.
- External providers via SMTP and SMS adapters.

```mermaid
graph LR
TL["TemplateLoader"] --> J2["Jinja2 Environment"]
NT["NotificationTemplate"] --> TL
NS["NotificationService"] --> NT
NS --> EH["EmailHandler"]
NS --> SH["SmsHandler"]
NS --> PH["PushHandler"]
EH --> ET["EmailTransport"]
SH --> SS["SMSService"]
```

**Diagram sources**
- [template_loader.py:8-27](file://app/notiﬁcations/template_loader.py#L8-L27)
- [models.py:357-377](file://app/notiﬁcations/models.py#L357-L377)
- [services.py:61-152](file://app/notiﬁcations/services.py#L61-L152)
- [email_transport.py:35-104](file://app/notiﬁcations/email_transport.py#L35-L104)
- [sms_service.py:39-179](file://app/notiﬁcations/sms_service.py#L39-L179)

**Section sources**
- [services.py:61-152](file://app/notiﬁcations/services.py#L61-L152)
- [template_loader.py:8-27](file://app/notiﬁcations/template_loader.py#L8-L27)
- [models.py:357-377](file://app/notiﬁcations/models.py#L357-L377)

## Performance Considerations
- Compiled template cache: Jinja2 compiles templates once per Environment instance; reuse the singleton `template_loader` to benefit from caching.
- Minimal context: Keep context dictionaries small and precompute derived values before rendering to reduce template complexity.
- Background delivery: Offload external channel delivery to workers to avoid blocking request threads.
- Provider timeouts: Configure SMTP and SMS client timeouts appropriately to fail fast under load.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing template files: TemplateLoader falls back to a safe string; verify file paths and naming conventions.
- Request context errors: Do not use Flask’s `render_template` outside requests; use TemplateLoader instead.
- SMTP misconfiguration: Validate host, port, TLS/SSL settings, and authentication pair; check admin endpoints for encrypted settings.
- SMS disabled: Ensure the global SMS delivery switch is enabled and provider credentials are configured.

**Section sources**
- [template_loader.py:19-25](file://app/notiﬁcations/template_loader.py#L19-L25)
- [_notification_implement.md:1474-1486](file://app/notiﬁcations/_notification_implement.md#L1474-L1486)
- [routes.py:481-630](file://app/notiﬁcations/routes.py#L481-L630)
- [sms_service.py:18-29](file://app/notiﬁcations/sms_service.py#L18-L29)

## Conclusion
The notification template system provides a secure, extensible foundation for dynamic rendering across email, SMS, and push channels. By leveraging Jinja2, a clear storage model, and a centralized service layer, it supports multi-format templates, context-driven personalization, and robust delivery workflows. Admin interfaces enable safe configuration management, while strict validation and sanitization protect against security risks. With careful versioning and testing, teams can evolve templates confidently and maintain reliable cross-channel communication.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Appendix A: Template Path Convention
- Email: `templates/notifications/email/{type}.html`
- SMS: `templates/notifications/sms/{type}.txt`
- Push: Payloads are constructed by handlers; templates may reside under `templates/notifications/push/` for reference assets.

**Section sources**
- [models.py:369-374](file://app/notiﬁcations/models.py#L369-L374)
- [_notification_implement.md:1474-1486](file://app/notiﬁcations/_notification_implement.md#L1474-L1486)

### Appendix B: Admin Endpoints Summary
- Manage communication settings and aggregators.
- Test provider connectivity asynchronously.
- Inspect dead-letter queue and trigger retries.

**Section sources**
- [routes.py:316-438](file://app/notiﬁcations/routes.py#L316-L438)
- [routes.py:693-738](file://app/notiﬁcations/routes.py#L693-L738)