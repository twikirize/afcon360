# Email Channel Handlers

<cite>
**Referenced Files in This Document**
- [email.py](file://app/notiﬁcations/channel_handlers/email.py)
- [oci_email.py](file://app/notiﬁcations/channel_handlers/oci_email.py)
- [__init__.py](file://app/notiﬁcations/channel_handlers/__init__.py)
- [email_transport.py](file://app/notiﬁcations/email_transport.py)
- [settings.py](file://app/notiﬁcations/settings.py)
- [template_loader.py](file://app/notiﬁcations/template_loader.py)
- [models.py](file://app/notiﬁcations/models.py)
- [routes.py](file://app/notiﬁcations/routes.py)
- [verification.html](file://templates/email/verification.html)
- [organizer_message.html](file://templates/email/organizer_message.html)
- [default.html](file://templates/notifications/email/default.html)
- [test_shared_email_configuration.py](file://tests/notiﬁcations/test_shared_email_configuration.py)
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
This document explains the email channel handlers responsible for validating recipients, rendering templates, and delivering emails through SMTP providers or OCI Email. It covers:
- The `EmailHandler` implementation, including recipient validation and delivery flow.
- Template rendering with Jinja2, HTML body generation, and fallback to default templates.
- Configuration requirements for SMTP settings, SendGrid integration context, and OCI Email service.
- Practical examples for configuring providers, handling delivery failures, and implementing custom templates.
- Security considerations for content sanitization and provider-specific error handling.

## Project Structure
The email delivery path is implemented under the notifications module:
- Channel handlers define per-provider delivery logic.
- A shared SMTP transport abstracts connection details.
- Settings resolve Owner-managed SMTP configuration from the database or environment.
- Templates are rendered by a centralized Jinja2 loader.
- Models define notification records, delivery state, and communication settings.

```mermaid
graph TB
subgraph "Notifications"
EH["EmailHandler<br/>channel_handlers/email.py"]
OEH["OCIEmailHandler<br/>channel_handlers/oci_email.py"]
ST["SMTP Transport<br/>email_transport.py"]
CFG["CommunicationSettingsService<br/>settings.py"]
TL["TemplateLoader<br/>template_loader.py"]
MOD["Notification models<br/>models.py"]
end
subgraph "Templates"
T1["email/verification.html"]
T2["email/organizer_message.html"]
T3["notifications/email/default.html"]
end
EH --> TL
EH --> ST
OEH --> ST
ST --> CFG
TL --> T1
TL --> T2
TL --> T3
EH --> MOD
OEH --> MOD
```

**Diagram sources**
- [email.py:1-96](file://app/notiﬁcations/channel_handlers/email.py#L1-L96)
- [oci_email.py:1-214](file://app/notiﬁcations/channel_handlers/oci_email.py#L1-L214)
- [email_transport.py:1-105](file://app/notiﬁcations/email_transport.py#L1-L105)
- [settings.py:176-225](file://app/notiﬁcations/settings.py#L176-L225)
- [template_loader.py:1-28](file://app/notiﬁcations/template_loader.py#L1-L28)
- [models.py:202-375](file://app/notiﬁcations/models.py#L202-L375)
- [verification.html:1-95](file://templates/email/verification.html#L1-L95)
- [organizer_message.html:1-22](file://templates/email/organizer_message.html#L1-L22)
- [default.html:1-200](file://templates/notifications/email/default.html#L1-L200)

**Section sources**
- [email.py:1-96](file://app/notiﬁcations/channel_handlers/email.py#L1-L96)
- [oci_email.py:1-214](file://app/notiﬁcations/channel_handlers/oci_email.py#L1-L214)
- [email_transport.py:1-105](file://app/notiﬁcations/email_transport.py#L1-L105)
- [settings.py:176-225](file://app/notiﬁcations/settings.py#L176-L225)
- [template_loader.py:1-28](file://app/notiﬁcations/template_loader.py#L1-L28)
- [models.py:202-375](file://app/notiﬁcations/models.py#L202-L375)

## Core Components
- BaseChannelHandler defines the contract for all channels, requiring `validate_recipient()` and `deliver()`.
- EmailHandler implements email delivery via SMTP using the shared transport and renders Jinja2 templates with fallback.
- OCIEmailHandler delivers through OCI Email REST API with instance-principal or config-file authentication.
- CommunicationSettingsService resolves Owner-managed SMTP settings from the database with environment fallback.
- TemplateLoader provides a single Jinja2 Environment with autoescaping and template resolution.
- Notification models define notification records, delivery state, and communication settings.

Key responsibilities:
- Recipient validation ensures an email address is present and syntactically plausible before delivery.
- Template rendering builds branded HTML bodies and falls back to a default template when type-specific templates are missing.
- SMTP transport validates configuration, establishes TLS/SSL connections, and returns safe error codes without leaking secrets.
- OCI handler signs requests and maps provider errors to structured responses.

**Section sources**
- [__init__.py:1-35](file://app/notiﬁcations/channel_handlers/__init__.py#L1-L35)
- [email.py:1-96](file://app/notiﬁcations/channel_handlers/email.py#L1-L96)
- [oci_email.py:1-214](file://app/notiﬁcations/channel_handlers/oci_email.py#L1-L214)
- [settings.py:176-225](file://app/notiﬁcations/settings.py#L176-L225)
- [template_loader.py:1-28](file://app/notiﬁcations/template_loader.py#L1-L28)
- [models.py:202-375](file://app/notiﬁcations/models.py#L202-L375)

## Architecture Overview
The email delivery architecture separates concerns across handlers, transport, settings, and templates:

```mermaid
sequenceDiagram
participant Caller as "Caller"
participant EH as "EmailHandler"
participant TL as "TemplateLoader"
participant ST as "SMTP Transport"
participant CFG as "CommunicationSettingsService"
participant Provider as "SMTP Provider"
Caller->>EH : deliver(notification, recipient)
EH->>TL : render(type-specific or default template)
TL-->>EH : html_body
EH->>ST : send_smtp_email(recipient, subject, body, html)
ST->>CFG : resolve_email_transport_config()
CFG-->>ST : smtp_host, port, tls/ssl, credentials
ST->>Provider : connect + send message
Provider-->>ST : accepted or error
ST-->>EH : success or EmailDeliveryError
EH-->>Caller : {success, external_id, response_code, provider}
```

**Diagram sources**
- [email.py:14-96](file://app/notiﬁcations/channel_handlers/email.py#L14-L96)
- [template_loader.py:19-27](file://app/notiﬁcations/template_loader.py#L19-L27)
- [email_transport.py:35-105](file://app/notiﬁcations/email_transport.py#L35-L105)
- [settings.py:176-225](file://app/notiﬁcations/settings.py#L176-L225)

## Detailed Component Analysis

### EmailHandler
- Validates recipients by checking for an email field containing “@”.
- Resolves subject, text body, and optional HTML body.
- Renders a type-specific Jinja2 template; if unavailable, falls back to a default template.
- Delegates sending to the shared SMTP transport and returns a standardized result dictionary.
- Logs only safe diagnostic information; never logs recipient, subject, or message content.

```mermaid
flowchart TD
Start(["deliver() entry"]) --> ValidateRecipient["Validate recipient email"]
ValidateRecipient --> HasRecipient{"Has valid email?"}
HasRecipient --> |No| FailInvalid["Return invalid_recipient failure"]
HasRecipient --> |Yes| ResolveSubject["Resolve subject/body/notification fields"]
ResolveSubject --> RenderType["Render type-specific template"]
RenderType --> TypeOK{"Template exists?"}
TypeOK --> |No| RenderDefault["Render default.html"]
TypeOK --> |Yes| BuildContext["Build context dict"]
RenderDefault --> BuildContext
BuildContext --> SendSMTP["Call send_smtp_email()"]
SendSMTP --> SMTPResult{"Success?"}
SMTPResult --> |Yes| ReturnSuccess["Return success with provider"]
SMTPResult --> |No| ReturnFailure["Return safe error code"]
ReturnSuccess --> End(["Exit"])
ReturnFailure --> End
FailInvalid --> End
```

**Diagram sources**
- [email.py:10-96](file://app/notiﬁcations/channel_handlers/email.py#L10-L96)

**Section sources**
- [email.py:1-96](file://app/notiﬁcations/channel_handlers/email.py#L1-L96)

### OCIEmailHandler
- Reads region, compartment ID, sender, and suppression list from SystemConfig or environment variables.
- Lazily initializes the OCI client using Instance Principals on Oracle Cloud or falls back to config file authentication.
- Validates recipient and required configuration before attempting delivery.
- Builds JSON payload and signs the request using OCI signer; sends via REST endpoint.
- Maps provider exceptions to structured failure responses without exposing secrets.

```mermaid
classDiagram
class BaseChannelHandler {
<<abstract>>
+channel_name : str
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
class EmailHandler {
+channel_name : str
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
class OCIEmailHandler {
+channel_name : str
-region : str
-compartment_id : str
-sender : str
-use_suppression : bool
-_email_client
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
-_get_config(key, default, value_type) any
-_init_client() void
-_check_oracle_metadata() bool
+email_client
}
BaseChannelHandler <|-- EmailHandler
BaseChannelHandler <|-- OCIEmailHandler
```

**Diagram sources**
- [__init__.py:1-35](file://app/notiﬁcations/channel_handlers/__init__.py#L1-L35)
- [email.py:1-96](file://app/notiﬁcations/channel_handlers/email.py#L1-L96)
- [oci_email.py:1-214](file://app/notiﬁcations/channel_handlers/oci_email.py#L1-L214)

**Section sources**
- [oci_email.py:1-214](file://app/notiﬁcations/channel_handlers/oci_email.py#L1-L214)

### SMTP Transport and Configuration Resolution
- `send_smtp_email()` reads Owner-managed SMTP settings from `CommunicationSettingsService`, falling back to environment variables when no database row exists.
- Validates host, port, TLS/SSL flags, authentication completeness, and recipient format.
- Constructs an `EmailMessage` with plain-text body and optional HTML alternative.
- Establishes SSL or STARTTLS connections, authenticates when configured, and raises a safe `EmailDeliveryError` with non-secret codes.
- Returns the provider name used for logging and tracking.

```mermaid
flowchart TD
Entry(["send_smtp_email()"]) --> ResolveCfg["resolve_email_transport_config()"]
ResolveCfg --> ValidateHost["Validate host/port/TLS/SSL/auth/recipients"]
ValidateHost --> Valid{"Valid?"}
Valid --> |No| RaiseSafe["Raise EmailDeliveryError(code)"]
Valid --> |Yes| BuildMsg["Build EmailMessage (text + optional html)"]
BuildMsg --> Connect["Connect via SMTP_SSL or SMTP+STARTTLS"]
Connect --> Auth{"Auth required?"}
Auth --> |Yes| Login["login(username, password)"]
Auth --> |No| SkipLogin["Skip login"]
Login --> Send["send_message(message)"]
SkipLogin --> Send
Send --> Refused{"Refused recipients?"}
Refused --> |Yes| RaiseRefused["Raise recipient_refused"]
Refused --> |No| ReturnProvider["Return provider name"]
```

**Diagram sources**
- [email_transport.py:35-105](file://app/notiﬁcations/email_transport.py#L35-L105)
- [settings.py:176-225](file://app/notiﬁcations/settings.py#L176-L225)

**Section sources**
- [email_transport.py:1-105](file://app/notiﬁcations/email_transport.py#L1-L105)
- [settings.py:176-225](file://app/notiﬁcations/settings.py#L176-L225)

### Template Rendering and Fallback
- `TemplateLoader` creates a Jinja2 Environment with autoescaping enabled for HTML/XML.
- `EmailHandler` attempts to render a type-specific template named after the notification type; if that fails, it renders `default.html`.
- Existing email templates include verification and organizer message templates.
- Context includes title, message, notification object, data, link, and user_id.

```mermaid
flowchart TD
Start(["Render template"]) --> TryType["Try 'email/{type}.html'"]
TryType --> Found{"Found?"}
Found --> |Yes| RenderType["Render with context"]
Found --> |No| RenderDefault["Render 'email/default.html'"]
RenderType --> Done(["HTML body"])
RenderDefault --> Done
```

**Diagram sources**
- [template_loader.py:1-28](file://app/notiﬁcations/template_loader.py#L1-L28)
- [email.py:28-60](file://app/notiﬁcations/channel_handlers/email.py#L28-L60)
- [verification.html:1-95](file://templates/email/verification.html#L1-L95)
- [organizer_message.html:1-22](file://templates/email/organizer_message.html#L1-L22)
- [default.html:1-200](file://templates/notifications/email/default.html#L1-L200)

**Section sources**
- [template_loader.py:1-28](file://app/notiﬁcations/template_loader.py#L1-L28)
- [email.py:28-60](file://app/notiﬁcations/channel_handlers/email.py#L28-L60)
- [verification.html:1-95](file://templates/email/verification.html#L1-L95)
- [organizer_message.html:1-22](file://templates/email/organizer_message.html#L1-L22)
- [default.html:1-200](file://templates/notifications/email/default.html#L1-L200)

### Data Models and Delivery State
- `Notification` stores core message metadata, including type, module, channel, subject, body, and status.
- `NotificationDelivery` tracks per-channel lifecycle states such as queued, sending, accepted, delivered, bounced, failed, suppressed, and read.
- `CommunicationSettings` holds encrypted provider configuration for channels like email.
- `NotificationTemplate` supports reusable templates per type and channel.

**Section sources**
- [models.py:202-375](file://app/notiﬁcations/models.py#L202-L375)
- [models.py:433-521](file://app/notiﬁcations/models.py#L433-L521)
- [models.py:537-559](file://app/notiﬁcations/models.py#L537-L559)

## Dependency Analysis
- Channel handlers depend on the base contract and delegate transport work to shared services.
- SMTP transport depends on configuration resolution and standard library SMTP clients.
- Template rendering depends on Jinja2 and filesystem-based templates.
- OCI handler depends on OCI SDK and HTTP signing utilities.

```mermaid
graph LR
Base["BaseChannelHandler"] --> Email["EmailHandler"]
Base --> OCI["OCIEmailHandler"]
Email --> Transport["SMTP Transport"]
Email --> Templates["TemplateLoader"]
OCI --> Transport
Transport --> Settings["CommunicationSettingsService"]
Templates --> Filesystem["Jinja2 FileSystemLoader"]
```

**Diagram sources**
- [__init__.py:1-35](file://app/notiﬁcations/channel_handlers/__init__.py#L1-L35)
- [email.py:1-96](file://app/notiﬁcations/channel_handlers/email.py#L1-L96)
- [oci_email.py:1-214](file://app/notiﬁcations/channel_handlers/oci_email.py#L1-L214)
- [email_transport.py:1-105](file://app/notiﬁcations/email_transport.py#L1-L105)
- [settings.py:176-225](file://app/notiﬁcations/settings.py#L176-L225)
- [template_loader.py:1-28](file://app/notiﬁcations/template_loader.py#L1-L28)

**Section sources**
- [__init__.py:1-35](file://app/notiﬁcations/channel_handlers/__init__.py#L1-L35)
- [email.py:1-96](file://app/notiﬁcations/channel_handlers/email.py#L1-L96)
- [oci_email.py:1-214](file://app/notiﬁcations/channel_handlers/oci_email.py#L1-L214)
- [email_transport.py:1-105](file://app/notiﬁcations/email_transport.py#L1-L105)
- [settings.py:176-225](file://app/notiﬁcations/settings.py#L176-L225)
- [template_loader.py:1-28](file://app/notiﬁcations/template_loader.py#L1-L28)

## Performance Considerations
- Lazy initialization of OCI client avoids blocking startup on non-OCI hosts or tests without OCI configuration.
- Shared SMTP transport uses short timeouts and reuses configuration resolution to minimize overhead.
- Template rendering catches exceptions early and falls back to default templates to avoid delivery delays.
- Logging is kept minimal and safe to reduce I/O and prevent sensitive data exposure.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing SMTP host or invalid port: ensure `smtp_host` and `smtp_port` are set in Owner-managed settings or environment fallback.
- TLS/SSL conflict: do not enable both TLS and SSL simultaneously.
- Incomplete authentication: provide both username and password together, or leave both blank to preserve existing credentials.
- Invalid recipient: verify the recipient contains an email address with “@”.
- Template rendering failures: confirm type-specific templates exist; otherwise, default template will be used.
- OCI Email client not initialized: ensure compartment ID and authentication are configured; check instance metadata or config file.

Provider-specific error patterns:
- SMTP transport raises `EmailDeliveryError` with safe codes such as `missing_smtp_host`, `invalid_smtp_port`, `tls_ssl_conflict`, `incomplete_smtp_authentication`, `invalid_recipient`, `recipient_refused`, or `smtp_<exception_class>`.
- OCI handler maps `ServiceError` to structured responses with provider status and message, and wraps unexpected errors with a 500 response.

Logging safety:
- Handlers log only safe diagnostics such as notification ID and error code.
- Recipient, subject, and message content are never logged.
- Secret values registered via redaction helpers are masked in logs.

Configuration UI behavior:
- Admin routes expose only non-secret fields for SMTP settings.
- First-time save requires explicit re-entry of environment credentials to make them authoritative.

**Section sources**
- [email_transport.py:35-105](file://app/notiﬁcations/email_transport.py#L35-L105)
- [email.py:82-96](file://app/notiﬁcations/channel_handlers/email.py#L82-L96)
- [oci_email.py:121-214](file://app/notiﬁcations/channel_handlers/oci_email.py#L121-L214)
- [routes.py:497-525](file://app/notiﬁcations/routes.py#L497-L525)
- [test_shared_email_configuration.py:260-303](file://tests/notiﬁcations/test_shared_email_configuration.py#L260-L303)
- [test_shared_email_configuration.py:658-743](file://tests/notiﬁcations/test_shared_email_configuration.py#L658-L743)

## Conclusion
The email channel handlers provide a secure, configurable, and resilient delivery pipeline:
- `EmailHandler` validates recipients, renders Jinja2 templates with fallback, and delegates to a shared SMTP transport.
- `OCIEmailHandler` integrates with OCI Email using robust authentication and signed REST calls.
- Configuration is centralized and encrypted at rest, with environment fallback during migration.
- Error handling is safe and provider-aware, avoiding leakage of sensitive data.
- Templates are modular and extensible, enabling branded messages while maintaining reliability.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Practical Examples

- Configure Owner-managed SMTP:
  - Set `smtp_host`, `smtp_port`, `smtp_user`, `smtp_pass`, `use_tls`, `use_ssl`, and `default_sender` in the email provider settings.
  - Ensure both username and password are provided together, or explicitly clear authentication.
  - Verify the resolved configuration source is “database” once saved.

- Use environment fallback:
  - If no Owner-managed row exists, the system reads `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_USE_TLS`, `MAIL_USE_SSL`, and `MAIL_DEFAULT_SENDER`.
  - This mode is temporary until the first Owner-managed save.

- Integrate SendGrid context:
  - SendGrid-related fields appear in historical audit reports and auth configuration hydration, but the current SMTP transport is the supported email path.
  - For SendGrid API usage, extend the aggregator or handler layer following the same security and configuration patterns.

- Implement custom email templates:
  - Add a Jinja2 template under the email templates directory matching the notification type.
  - Ensure context keys such as title, message, notification, data, link, and user_id are available.
  - Default template remains the fallback when type-specific templates are missing.

- Handle delivery failures:
  - Inspect safe error codes returned by handlers and transport.
  - Avoid logging recipient, subject, or message content.
  - Use admin routes to review non-secret configuration and test delivery outcomes.

**Section sources**
- [settings.py:176-225](file://app/notiﬁcations/settings.py#L176-L225)
- [routes.py:497-525](file://app/notiﬁcations/routes.py#L497-L525)
- [email.py:28-60](file://app/notiﬁcations/channel_handlers/email.py#L28-L60)
- [test_shared_email_configuration.py:115-195](file://tests/notiﬁcations/test_shared_email_configuration.py#L115-L195)
- [test_shared_email_configuration.py:539-600](file://tests/notiﬁcations/test_shared_email_configuration.py#L539-L600)