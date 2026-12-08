# Notification System

<cite>
**Referenced Files in This Document**
- [README.md](file://app/notiﬁcations/README.md)
- [models.py](file://app/notiﬁcations/models.py)
- [services.py](file://app/notiﬁcations/services.py)
- [dispatch.py](file://app/notiﬁcations/dispatch.py)
- [template_loader.py](file://app/notiﬁcations/template_loader.py)
- [preferences.py](file://app/notiﬁcations/preferences.py)
- [email_transport.py](file://app/notiﬁcations/email_transport.py)
- [sms_service.py](file://app/notiﬁcations/sms_service.py)
- [channel_handlers/__init__.py](file://app/notiﬁcations/channel_handlers/__init__.py)
- [channel_handlers/email.py](file://app/notiﬁcations/channel_handlers/email.py)
- [channel_handlers/sms.py](file://app/notiﬁcations/channel_handlers/sms.py)
- [channel_handlers/push.py](file://app/notiﬁcations/channel_handlers/push.py)
- [channel_handlers/in_app.py](file://app/notiﬁcations/channel_handlers/in_app.py)
- [channel_handlers/webhook.py](file://app/notiﬁcations/channel_handlers/webhook.py)
- [channel_handlers/twilio_sms.py](file://app/notiﬁcations/channel_handlers/twilio_sms.py)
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
The AFCON360 Notification System is a multi-channel communication platform that delivers notifications across email, SMS, push, and in-app messaging while supporting template management, user preferences, delivery tracking, retries, and event-driven publishing through a Redis Streams-based backbone with an outbox pattern. It integrates with external providers such as Twilio for SMS and SMTP/SendGrid-style transports for email, and provides fallback mechanisms to keep delivery resilient.

## Project Structure
The notification subsystem is organized into two cooperating layers:
- Event backbone under `app/notifications/events/` (documented in the module README): durable domain events, transactional outbox, Redis Streams bus, consumers, policy engine, partner webhooks, and replay.
- Delivery layer under `app/notifications/`: models, service orchestration, channel handlers, templates, preferences, tasks, and provider integrations.

```mermaid
graph TB
subgraph "Delivery Layer"
S["NotificationService<br/>services.py"]
M["Models<br/>models.py"]
P["Preferences<br/>preferences.py"]
T["Template Loader<br/>template_loader.py"]
D["Dispatch<br/>dispatch.py"]
E["Email Transport<br/>email_transport.py"]
SM["SMS Service<br/>sms_service.py"]
CH["Channel Handlers<br/>channel_handlers/*"]
end
subgraph "External Providers"
SMTP["SMTP / SendGrid-like transport"]
TWILIO["Twilio SMS / WhatsApp"]
FCM["Push Provider"]
end
S --> CH
S --> P
S --> M
CH --> E
CH --> SM
CH --> FCM
E --> SMTP
SM --> TWILIO
D --> S
```

**Diagram sources**
- [services.py:61-85](file://app/notiﬁcations/services.py#L61-L85)
- [models.py:202-535](file://app/notiﬁcations/models.py#L202-L535)
- [preferences.py:12-154](file://app/notiﬁcations/preferences.py#L12-L154)
- [template_loader.py:8-27](file://app/notiﬁcations/template_loader.py#L8-L27)
- [dispatch.py:36-66](file://app/notiﬁcations/dispatch.py#L36-L66)
- [email_transport.py:35-104](file://app/notiﬁcations/email_transport.py#L35-L104)
- [sms_service.py:39-179](file://app/notiﬁcations/sms_service.py#L39-L179)
- [channel_handlers/email.py:7-96](file://app/notiﬁcations/channel_handlers/email.py#L7-L96)
- [channel_handlers/twilio_sms.py:53-183](file://app/notiﬁcations/channel_handlers/twilio_sms.py#L53-L183)

**Section sources**
- [README.md:1-71](file://app/notiﬁcations/README.md#L1-L71)

## Core Components
- Models define the canonical data structures: `Notification`, `NotificationTemplate`, `UserNotificationPreference`, `NotificationLog`, `NotificationDelivery`, `CommunicationSettings`, `NotificationAggregator`, and `Message`.
- `NotificationService` centralizes sending, multi-channel fan-out, delivery-zone policy, module attribution, and per-channel handler dispatch.
- Channel handlers encapsulate validation and delivery for each channel: email, SMS, push, in-app, webhook, and Twilio-specific implementations.
- Preferences control opt-in/opt-out behavior per user, type, and channel.
- Template loader renders HTML emails and text payloads via Jinja2.
- Email transport sends messages over SMTP with TLS/SSL and owner-managed settings.
- SMS service adapts between Twilio and Africa’s Talking while enforcing feature flags.
- Dispatch chooses Celery when available or falls back to a background thread to avoid blocking request threads.

**Section sources**
- [models.py:202-535](file://app/notiﬁcations/models.py#L202-L535)
- [services.py:61-85](file://app/notiﬁcations/services.py#L61-L85)
- [preferences.py:12-154](file://app/notiﬁcations/preferences.py#L12-L154)
- [template_loader.py:8-27](file://app/notiﬁcations/template_loader.py#L8-L27)
- [email_transport.py:35-104](file://app/notiﬁcations/email_transport.py#L35-L104)
- [sms_service.py:39-179](file://app/notiﬁcations/sms_service.py#L39-L179)
- [dispatch.py:36-66](file://app/notiﬁcations/dispatch.py#L36-L66)

## Architecture Overview
The system separates “what happened” from “how we communicate it.” Domain services publish durable events; the event backbone persists them atomically with business changes, publishes to Redis Streams, and fans out to consumers including the notification pipeline. The delivery layer then applies policy, resolves channels, validates recipients, renders templates, and delegates to channel handlers with retry and fallback logic.

```mermaid
sequenceDiagram
participant Domain as "Domain Service"
participant Outbox as "Transactional Outbox"
participant Bus as "Redis Streams Bus"
participant Consumer as "Notification Consumer"
participant Service as "NotificationService"
participant Handler as "Channel Handler"
participant Provider as "Provider (SMTP/Twilio/FCM)"
Domain->>Outbox : emit_event(...)
Outbox-->>Bus : publish on tick
Bus-->>Consumer : consume + XACK
Consumer->>Service : send(...)
Service->>Service : resolve delivery zone & preferences
Service->>Handler : deliver(notification, recipient)
Handler->>Provider : send message
Provider-->>Handler : ack / error
Handler-->>Service : result
Service-->>Consumer : update delivery state
```

**Diagram sources**
- [README.md:111-129](file://app/notiﬁcations/README.md#L111-L129)
- [services.py:282-532](file://app/notiﬁcations/services.py#L282-L532)
- [channel_handlers/email.py:14-96](file://app/notiﬁcations/channel_handlers/email.py#L14-L96)
- [channel_handlers/twilio_sms.py:136-183](file://app/notiﬁcations/channel_handlers/twilio_sms.py#L136-L183)

## Detailed Component Analysis

### Event Backbone and Outbox Pattern
- Events are emitted inside the same database transaction as business changes, ensuring no phantom events on rollback and durability after commit.
- A relay task publishes outbox rows to Redis Streams; consumers process with idempotency records so redelivery is safe.
- Dead-letter queues and targeted replay allow recovery without re-sending real messages unless explicitly requested.

```mermaid
flowchart TD
Start(["emit_event()"]) --> WriteDB["Write domain_events + outbox_events"]
WriteDB --> Commit{"Commit?"}
Commit --> |No| Rollback["Rollback - no event published"]
Commit --> |Yes| Relay["OutboxRelay publishes to Redis Streams"]
Relay --> Consume["Consumers read + XACK"]
Consume --> Idempotent{"Already processed?"}
Idempotent --> |Yes| Skip["Skip (no-op)"]
Idempotent --> |No| Handle["Handle consumer (notification, audit, analytics, webhook)"]
Handle --> Done(["Done"])
```

**Diagram sources**
- [README.md:131-149](file://app/notiﬁcations/README.md#L131-L149)
- [README.md:210-243](file://app/notiﬁcations/README.md#L210-L243)

**Section sources**
- [README.md:111-149](file://app/notiﬁcations/README.md#L111-L149)
- [README.md:210-243](file://app/notiﬁcations/README.md#L210-L243)

### NotificationService and Delivery Zone Policy
- Central entry point for all notifications. Applies delivery-zone policy so internal users always see in-app messages, while external channels require explicit opt-in or dual-delivery intent.
- Supports single and multi-channel sending, module attribution, and rich context for domain helpers (wallet, booking, transport, event, review, KYC).
- Implements fallback chains (e.g., OCI email to SMTP) and logs per-attempt outcomes.

```mermaid
classDiagram
class NotificationService {
+send(user_id, notification_type, title, message, data, channels, link, priority, context, email, phone, force_external, module, existing_notification)
+send_multi_channel(...)
+send_wallet_notification(...)
+send_booking_notification(...)
+send_transport_notification(...)
+send_event_notification(...)
+send_review_notification(...)
+send_kyc_notification(...)
-_resolve_module(module, notification_type)
-_resolve_delivery_zone(user_id, channels, notification_type, force_external)
}
```

**Diagram sources**
- [services.py:61-85](file://app/notiﬁcations/services.py#L61-L85)
- [services.py:204-279](file://app/notiﬁcations/services.py#L204-L279)
- [services.py:282-532](file://app/notiﬁcations/services.py#L282-L532)

**Section sources**
- [services.py:204-279](file://app/notiﬁcations/services.py#L204-L279)
- [services.py:282-532](file://app/notiﬁcations/services.py#L282-L532)

### Channel Handlers
Each handler implements recipient validation and channel-specific delivery. Handlers are registered in the service registry and can be extended with custom channel keys.

```mermaid
classDiagram
class BaseChannelHandler
class EmailHandler {
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
class SmsHandler {
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
class PushHandler {
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
class InAppHandler {
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
class WebhookHandler {
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
class TwilioSmsHandler {
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
class TwilioWhatsAppHandler {
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
BaseChannelHandler <|-- EmailHandler
BaseChannelHandler <|-- SmsHandler
BaseChannelHandler <|-- PushHandler
BaseChannelHandler <|-- InAppHandler
BaseChannelHandler <|-- WebhookHandler
BaseChannelHandler <|-- TwilioSmsHandler
BaseChannelHandler <|-- TwilioWhatsAppHandler
```

**Diagram sources**
- [channel_handlers/email.py:7-96](file://app/notiﬁcations/channel_handlers/email.py#L7-L96)
- [channel_handlers/sms.py:7-24](file://app/notiﬁcations/channel_handlers/sms.py#L7-L24)
- [channel_handlers/push.py:7-23](file://app/notiﬁcations/channel_handlers/push.py#L7-L23)
- [channel_handlers/in_app.py:7-23](file://app/notiﬁcations/channel_handlers/in_app.py#L7-L23)
- [channel_handlers/webhook.py:7-22](file://app/notiﬁcations/channel_handlers/webhook.py#L7-L22)
- [channel_handlers/twilio_sms.py:53-183](file://app/notiﬁcations/channel_handlers/twilio_sms.py#L53-L183)
- [channel_handlers/twilio_sms.py:186-297](file://app/notiﬁcations/channel_handlers/twilio_sms.py#L186-L297)

**Section sources**
- [channel_handlers/email.py:7-96](file://app/notiﬁcations/channel_handlers/email.py#L7-L96)
- [channel_handlers/sms.py:7-24](file://app/notiﬁcations/channel_handlers/sms.py#L7-L24)
- [channel_handlers/push.py:7-23](file://app/notiﬁcations/channel_handlers/push.py#L7-L23)
- [channel_handlers/in_app.py:7-23](file://app/notiﬁcations/channel_handlers/in_app.py#L7-L23)
- [channel_handlers/webhook.py:7-22](file://app/notiﬁcations/channel_handlers/webhook.py#L7-L22)
- [channel_handlers/twilio_sms.py:53-183](file://app/notiﬁcations/channel_handlers/twilio_sms.py#L53-L183)
- [channel_handlers/twilio_sms.py:186-297](file://app/notiﬁcations/channel_handlers/twilio_sms.py#L186-L297)

### Email Transport and Fallbacks
- EmailHandler renders branded HTML templates and delegates to a shared SMTP transport that reads owner-managed settings.
- The transport validates configuration, supports TLS/SSL, and returns a non-secret diagnostic code on failure.
- NotificationService includes a fallback chain where OCI email can fall back to standard email if needed.

```mermaid
sequenceDiagram
participant Service as "NotificationService"
participant EmailH as "EmailHandler"
participant Tmpl as "TemplateLoader"
participant SMTP as "EmailDelivery"
participant Provider as "SMTP Server"
Service->>EmailH : deliver(notification, recipient)
EmailH->>Tmpl : render email/{type}.html
Tmpl-->>EmailH : html body
EmailH->>SMTP : send_smtp_email(recipient, subject, body, html)
SMTP->>Provider : connect + send
Provider-->>SMTP : accepted / refused
SMTP-->>EmailH : success or EmailDeliveryError
EmailH-->>Service : result with provider
```

**Diagram sources**
- [channel_handlers/email.py:14-96](file://app/notiﬁcations/channel_handlers/email.py#L14-L96)
- [email_transport.py:35-104](file://app/notiﬁcations/email_transport.py#L35-L104)
- [template_loader.py:8-27](file://app/notiﬁcations/template_loader.py#L8-L27)
- [services.py:450-516](file://app/notiﬁcations/services.py#L450-L516)

**Section sources**
- [channel_handlers/email.py:14-96](file://app/notiﬁcations/channel_handlers/email.py#L14-L96)
- [email_transport.py:35-104](file://app/notiﬁcations/email_transport.py#L35-L104)
- [services.py:450-516](file://app/notiﬁcations/services.py#L450-L516)

### SMS Integration with Twilio and Africa’s Talking
- `SMSService` adapts calls to either Twilio or Africa’s Talking based on owner configuration and feature flags.
- `TwilioSmsHandler` and `TwilioWhatsAppHandler` implement Twilio REST API usage with credential rotation, client caching, and length-limited bodies.
- Backward-compatible helpers route by country/provider and return boolean results for legacy callers.

```mermaid
flowchart TD
Call(["send_sms(to_number, message)"]) --> CheckFlag{"SMS_DELIVERY_ENABLED?"}
CheckFlag --> |No| ReturnFalse["Return False"]
CheckFlag --> |Yes| Resolve["Resolve provider from AuthConfiguration"]
Resolve --> Provider{"twilio | africa_talking"}
Provider --> |twilio| TwilioCall["TwilioSmsHandler.deliver(...)"]
Provider --> |africa_talking| ATCall["_send_africa_talking(...)"]
TwilioCall --> Result["success + message_sid"]
ATCall --> ResultAT["success + message_id"]
```

**Diagram sources**
- [sms_service.py:39-179](file://app/notiﬁcations/sms_service.py#L39-L179)
- [channel_handlers/twilio_sms.py:53-183](file://app/notiﬁcations/channel_handlers/twilio_sms.py#L53-L183)
- [channel_handlers/twilio_sms.py:186-297](file://app/notiﬁcations/channel_handlers/twilio_sms.py#L186-L297)

**Section sources**
- [sms_service.py:39-179](file://app/notiﬁcations/sms_service.py#L39-L179)
- [channel_handlers/twilio_sms.py:53-183](file://app/notiﬁcations/channel_handlers/twilio_sms.py#L53-L183)
- [channel_handlers/twilio_sms.py:186-297](file://app/notiﬁcations/channel_handlers/twilio_sms.py#L186-L297)

### Template Management
- `NotificationTemplate` stores reusable templates per type and channel.
- `TemplateLoader` uses Jinja2 with autoescape and provides a fallback rendering path.
- EmailHandler renders HTML templates using the shared environment, falling back to a default template when necessary.

```mermaid
flowchart TD
Load["Load NotificationTemplate"] --> Render["TemplateLoader.render_template(channel/type.ext)"]
Render --> Success{"Render OK?"}
Success --> |Yes| Use["Use rendered content"]
Success --> |No| Fallback["Fallback string interpolation"]
```

**Diagram sources**
- [models.py:357-378](file://app/notiﬁcations/models.py#L357-L378)
- [template_loader.py:8-27](file://app/notiﬁcations/template_loader.py#L8-L27)
- [channel_handlers/email.py:28-59](file://app/notiﬁcations/channel_handlers/email.py#L28-L59)

**Section sources**
- [models.py:357-378](file://app/notiﬁcations/models.py#L357-L378)
- [template_loader.py:8-27](file://app/notiﬁcations/template_loader.py#L8-L27)
- [channel_handlers/email.py:28-59](file://app/notiﬁcations/channel_handlers/email.py#L28-L59)

### User Preferences and Delivery Tracking
- `PreferenceService` manages per-user, per-type, per-channel opt-in/opt-out and bulk toggles.
- `NotificationDelivery` tracks per-channel lifecycle states independent of the parent `Notification`, enabling accurate status reporting and retries.
- `NotificationLog` provides append-only audit trails for each attempt.

```mermaid
erDiagram
NOTIFICATIONS {
bigint id PK
bigint user_id FK
string type
string module
string channel
json context
string subject
text body
string priority
string status
datetime scheduled_for
datetime sent_at
datetime delivered_at
bigint attempts
text last_error
string external_id
bigint parent_id
boolean is_read
datetime read_at
boolean is_important
text error_message
string link
boolean dead_letter
datetime last_attempt_at
}
USER_NOTIFICATION_PREFERENCES {
bigint id PK
bigint user_id FK
string notification_type
string channel
boolean enabled
}
NOTIFICATION_LOGS {
bigint id PK
bigint notification_id FK
string channel
string status
bigint response_code
text response_body
datetime attempted_at
}
NOTIFICATION_DELIVERIES {
bigint id PK
bigint notification_id FK
string channel
string status
string provider
string provider_message_id
string recipient
int attempts
int max_attempts
datetime next_retry_at
int response_code
text error
datetime queued_at
datetime sent_at
datetime delivered_at
datetime read_at
string correlation_id
}
NOTIFICATIONS ||--o{ NOTIFICATION_DELIVERIES : "has many per-channel"
NOTIFICATIONS ||--o{ NOTIFICATION_LOGS : "audit trail"
USER_NOTIFICATION_PREFERENCES ||--o{ NOTIFICATIONS : "governs delivery"
```

**Diagram sources**
- [models.py:202-535](file://app/notiﬁcations/models.py#L202-L535)
- [preferences.py:12-154](file://app/notiﬁcations/preferences.py#L12-L154)

**Section sources**
- [models.py:202-535](file://app/notiﬁcations/models.py#L202-L535)
- [preferences.py:12-154](file://app/notiﬁcations/preferences.py#L12-L154)

### Async Dispatch and Retry Logic
- `dispatch_notification` enqueues Celery tasks when a worker is available; otherwise runs delivery in a background thread to avoid blocking HTTP responses.
- Tests run inline for deterministic assertions.
- Retry and backoff are applied at the service and task levels, with dead-letter handling documented in the event backbone.

```mermaid
flowchart TD
Entry(["dispatch_notification(deliver, celery_task, **kwargs)"]) --> Test{"app.testing?"}
Test --> |Yes| Inline["Run deliver(**kwargs) inline"]
Test --> |No| Worker{"Celery worker available?"}
Worker --> |Yes| Enqueue["celery_task.delay(**kwargs)"]
Worker --> |No| Thread["_run_in_thread(deliver, app, kwargs)"]
```

**Diagram sources**
- [dispatch.py:36-66](file://app/notiﬁcations/dispatch.py#L36-L66)

**Section sources**
- [dispatch.py:36-66](file://app/notiﬁcations/dispatch.py#L36-L66)
- [README.md:341-355](file://app/notiﬁcations/README.md#L341-L355)

## Dependency Analysis
- `NotificationService` depends on channel handlers, preferences, templates, and models.
- EmailHandler depends on `TemplateLoader` and `EmailDelivery`.
- SMS adapters depend on `TwilioSmsHandler`/`TwilioWhatsAppHandler` and owner configuration.
- External providers are abstracted behind handlers and transports, allowing fallbacks and provider rotation.

```mermaid
graph LR
NS["NotificationService"] --> EH["EmailHandler"]
NS --> SH["SmsHandler"]
NS --> PH["PushHandler"]
NS --> IA["InAppHandler"]
NS --> WH["WebhookHandler"]
EH --> TL["TemplateLoader"]
EH --> ET["EmailDelivery"]
SH --> TS["TwilioSmsHandler"]
SH --> TWA["TwilioWhatsAppHandler"]
```

**Diagram sources**
- [services.py:61-85](file://app/notiﬁcations/services.py#L61-L85)
- [channel_handlers/email.py:7-96](file://app/notiﬁcations/channel_handlers/email.py#L7-L96)
- [channel_handlers/sms.py:7-24](file://app/notiﬁcations/channel_handlers/sms.py#L7-L24)
- [channel_handlers/push.py:7-23](file://app/notiﬁcations/channel_handlers/push.py#L7-L23)
- [channel_handlers/in_app.py:7-23](file://app/notiﬁcations/channel_handlers/in_app.py#L7-L23)
- [channel_handlers/webhook.py:7-22](file://app/notiﬁcations/channel_handlers/webhook.py#L7-L22)
- [channel_handlers/twilio_sms.py:53-183](file://app/notiﬁcations/channel_handlers/twilio_sms.py#L53-L183)

**Section sources**
- [services.py:61-85](file://app/notiﬁcations/services.py#L61-L85)
- [channel_handlers/email.py:7-96](file://app/notiﬁcations/channel_handlers/email.py#L7-L96)
- [channel_handlers/twilio_sms.py:53-183](file://app/notiﬁcations/channel_handlers/twilio_sms.py#L53-L183)

## Performance Considerations
- Asynchronous delivery: use Celery workers for heavy workloads; the dispatcher automatically falls back to background threads when no worker is available.
- Bulk operations: prefer `send_multi_channel` and Celery-backed tasks to avoid blocking request threads.
- Rate limiting and queue management: rely on Celery queues and beat schedules; monitor queue depth and DLQ counts via the event backbone health endpoints.
- Provider timeouts: SMTP transport uses bounded timeouts; Twilio clients are lazily initialized and refreshed on credential rotation.
- Template rendering: Jinja2 autoescape is enabled; fallback rendering prevents failures from missing templates.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Email delivery failures: check `EmailDeliveryError` codes returned by the SMTP transport and ensure owner-managed settings are configured.
- SMS disabled: verify `SMS_DELIVERY_ENABLED` and provider credentials; confirm Twilio/Africa’s Talking routing.
- Preference suppression: confirm `PreferenceService.is_allowed` returns True for the intended channels.
- Delivery tracking: inspect `NotificationDelivery` per-channel status and `NotificationLog` for attempt history.
- Event backbone issues: use `/api/events/health`, dead-letter endpoints, and targeted replay to recover missed deliveries.

**Section sources**
- [email_transport.py:35-104](file://app/notiﬁcations/email_transport.py#L35-L104)
- [sms_service.py:18-29](file://app/notiﬁcations/sms_service.py#L18-L29)
- [preferences.py:58-78](file://app/notiﬁcations/preferences.py#L58-L78)
- [models.py:397-535](file://app/notiﬁcations/models.py#L397-L535)
- [README.md:324-355](file://app/notiﬁcations/README.md#L324-L355)

## Conclusion
The AFCON360 Notification System provides a robust, extensible foundation for multi-channel delivery with strong guarantees around durability, idempotency, and observability. Its separation of concerns—event backbone, delivery policy, channel handlers, and provider integrations—enables reliable scaling, graceful degradation, and clear troubleshooting paths. By leveraging Redis Streams, the outbox pattern, and Celery-based dispatch, the platform ensures timely, traceable, and resilient communication across all modules.