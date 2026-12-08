# Channel Handlers

<cite>
**Referenced Files in This Document**
- [channel_handlers/__init__.py](file://app/notifications/channel_handlers/__init__.py)
- [email.py](file://app/notifications/channel_handlers/email.py)
- [sms.py](file://app/notifications/channel_handlers/sms.py)
- [push.py](file://app/notifications/channel_handlers/push.py)
- [in_app.py](file://app/notifications/channel_handlers/in_app.py)
- [webhook.py](file://app/notifications/channel_handlers/webhook.py)
- [twilio_sms.py](file://app/notifications/channel_handlers/twilio_sms.py)
- [oci_email.py](file://app/notifications/channel_handlers/oci_email.py)
- [services.py](file://app/notifications/services.py)
- [email_transport.py](file://app/notifications/email_transport.py)
- [README.md](file://app/notificatons/README.md)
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
This document explains the multi-channel notification delivery architecture with a focus on channel handlers. It covers the shared handler interface, validation and recipient processing patterns, error handling conventions, provider-specific configuration, fallback behavior, and performance considerations for each delivery method. The goal is to help developers implement custom channels, configure providers safely, and reason about failures without leaking sensitive data into logs.

## Project Structure
The channel handlers live under `app/notifications/channel_handlers`. Each handler implements a common abstract base that exposes recipient validation and delivery. The central service wires handlers together, applies delivery-zone policy, resolves recipients, and manages fallbacks and logging.

```mermaid
graph TB
subgraph "Notification Service"
NS["NotificationService<br/>send(), send_multi_channel()"]
POL["Delivery Zone Policy<br/>_resolve_delivery_zone()"]
end
subgraph "Channel Handlers"
EH["EmailHandler"]
SMH["SmsHandler"]
PH["PushHandler"]
IH["InAppHandler"]
WH["WebhookHandler"]
OEH["OCIEmailHandler"]
TSMH["TwilioSmsHandler"]
TWH["TwilioWhatsAppHandler"]
end
subgraph "External Providers"
SMTP["SMTP Transport"]
TWILIO["Twilio REST API"]
FCM["Firebase Cloud Messaging"]
OCI["OCI Email Delivery"]
end
NS --> POL
NS --> EH
NS --> SMH
NS --> PH
NS --> IH
NS --> WH
NS --> OEH
NS --> TSMH
NS --> TWH
EH --> SMTP
OEH --> OCI
TSMH --> TWILIO
TWH --> TWILIO
PH --> FCM
```

**Diagram sources**
- [services.py:61-77](file://app/notifications/services.py#L61-L77)
- [email.py:7-96](file://app/notifications/channel_handlers/email.py#L7-L96)
- [sms.py:7-24](file://app/notifications/channel_handlers/sms.py#L7-L24)
- [push.py:7-23](file://app/notifications/channel_handlers/push.py#L7-L23)
- [in_app.py:7-23](file://app/notifications/channel_handlers/in_app.py#L7-L23)
- [webhook.py:7-22](file://app/notifications/channel_handlers/webhook.py#L7-L22)
- [twilio_sms.py:53-183](file://app/notifications/channel_handlers/twilio_sms.py#L53-L183)
- [twilio_sms.py:186-297](file://app/notifications/channel_handlers/twilio_sms.py#L186-L297)
- [oci_email.py:16-214](file://app/notifications/channel_handlers/oci_email.py#L16-L214)
- [email_transport.py:35-105](file://app/notifications/email_transport.py#L35-L105)

**Section sources**
- [channel_handlers/__init__.py:1-35](file://app/notifications/channel_handlers/__init__.py#L1-L35)
- [services.py:61-77](file://app/notifications/services.py#L61-L77)

## Core Components
- BaseChannelHandler defines the contract every channel must implement:
  - validate_recipient(recipient): returns boolean indicating whether the recipient is valid for this channel.
  - deliver(notification, recipient): performs delivery and returns a result dictionary with success, response_code, response_body, optional external_id, and optional error_code.
- NotificationService maintains a HANDLERS registry mapping channel keys to handler instances, including both enum-backed channels and custom string keys such as `oci_email` and `twilio_sms`.
- Delivery zone policy determines which channels actually run for a given user and notification type, enforcing opt-in rules and dual delivery when requested.

Key responsibilities:
- Recipient resolution from user profile or explicit overrides.
- Preference checks before delivery.
- Per-channel validation and delivery with consistent result shapes.
- Fallback logic (for example, OCI email falls back to standard email).
- Robust logging that avoids leaking sensitive content.

**Section sources**
- [channel_handlers/__init__.py:1-35](file://app/notifications/channel_handlers/__init__.py#L1-L35)
- [services.py:61-77](file://app/notifications/services.py#L61-L77)
- [services.py:204-279](file://app/notifications/services.py#L204-L279)
- [services.py:281-532](file://app/notifications/services.py#L281-L532)

## Architecture Overview
The delivery flow starts at NotificationService.send(). It normalizes inputs, resolves the final channel list through delivery zone policy, validates recipients per channel, invokes handlers, records outcomes, and updates notification state. External providers are reached via dedicated transports or SDKs inside each handler.

```mermaid
sequenceDiagram
participant Caller as "Caller"
participant Service as "NotificationService"
participant Policy as "Delivery Zone Policy"
participant Handler as "Channel Handler"
participant Provider as "Provider Transport"
Caller->>Service : send(user_id, type, title, message, channels, ...)
Service->>Policy : _resolve_delivery_zone(...)
Policy-->>Service : effective channels
Service->>Service : resolve user, preferences, recipients
loop For each channel
Service->>Handler : validate_recipient(recipient)
alt Valid
Service->>Handler : deliver(notification, recipient)
Handler->>Provider : send message
Provider-->>Handler : result
Handler-->>Service : {success, response_code, ...}
Service->>Service : log delivery, update status
else Invalid
Service->>Service : skip channel, mark failure
end
end
Service-->>Caller : Notification or None
```

**Diagram sources**
- [services.py:281-532](file://app/notifications/services.py#L281-L532)
- [services.py:204-279](file://app/notifications/services.py#L204-L279)

## Detailed Component Analysis

### BaseChannelHandler Interface
All handlers inherit from BaseChannelHandler and implement:
- channel_name: stable identifier used by the service registry.
- validate_recipient(recipient): fast pre-check using fields like email, phone, or user_id.
- deliver(notification, recipient): perform provider call and return a standardized result dict.

Result dictionary conventions:
- success: boolean.
- response_code: numeric code returned by the provider or local validation.
- response_body: human-readable or machine-friendly status text.
- external_id: provider-side identifier when available.
- error_code: short, safe diagnostic code; never include secrets or full exception strings.

```mermaid
classDiagram
class BaseChannelHandler {
+string channel_name
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
class EmailHandler
class SmsHandler
class PushHandler
class InAppHandler
class WebhookHandler
class TwilioSmsHandler
class TwilioWhatsAppHandler
class OCIEmailHandler
BaseChannelHandler <|-- EmailHandler
BaseChannelHandler <|-- SmsHandler
BaseChannelHandler <|-- PushHandler
BaseChannelHandler <|-- InAppHandler
BaseChannelHandler <|-- WebhookHandler
BaseChannelHandler <|-- TwilioSmsHandler
BaseChannelHandler <|-- TwilioWhatsAppHandler
BaseChannelHandler <|-- OCIEmailHandler
```

**Diagram sources**
- [channel_handlers/__init__.py:1-35](file://app/notifications/channel_handlers/__init__.py#L1-L35)

**Section sources**
- [channel_handlers/__init__.py:1-35](file://app/notifications/channel_handlers/__init__.py#L1-L35)

### EmailHandler
Purpose:
- Single email sender for transactional mail.
- Validates email presence and basic format.
- Renders branded HTML body using the template loader, falling back to a default template if rendering fails.
- Delegates actual sending to the shared SMTP transport.

Recipient processing:
- Requires an email field containing “@”.

Error handling:
- Template rendering errors are logged without sensitive context.
- Provider failures raise a safe error code and return a failure result without exposing credentials or raw messages.

Provider integration:
- Uses the shared SMTP transport which reads Owner-managed settings from the database and environment variables.

```mermaid
flowchart TD
Start(["EmailHandler.deliver"]) --> Validate["Validate recipient.email"]
Validate --> |Invalid| FailRecip["Return invalid_recipient failure"]
Validate --> |Valid| Render["Render email template<br/>fallback to default"]
Render --> Send["Call SMTP transport"]
Send --> Success{"Provider accepted?"}
Success --> |Yes| ReturnOk["Return success with provider name"]
Success --> |No| LogFail["Log safe error code"]
LogFail --> ReturnFail["Return delivery_failed failure"]
```

**Diagram sources**
- [email.py:7-96](file://app/notifications/channel_handlers/email.py#L7-L96)
- [email_transport.py:35-105](file://app/notifications/email_transport.py#L35-L105)

**Section sources**
- [email.py:7-96](file://app/notifications/channel_handlers/email.py#L7-L96)
- [email_transport.py:35-105](file://app/notifications/email_transport.py#L35-L105)

### SmsHandler
Purpose:
- Placeholder SMS handler implementing the base interface.
- Validates phone length.
- Returns a success result for testing and future wiring.

Recipient processing:
- Requires a phone number with minimum length.

Error handling:
- No provider calls yet; intended as a stub until integrated with the SMS aggregator.

**Section sources**
- [sms.py:7-24](file://app/notifications/channel_handlers/sms.py#L7-L24)

### PushHandler
Purpose:
- Placeholder push notification handler.
- Validates user_id presence.
- Returns a success result for testing and future Firebase Cloud Messaging wiring.

Recipient processing:
- Requires a user_id.

Error handling:
- No provider calls yet; intended as a stub until integrated with the push aggregator.

**Section sources**
- [push.py:7-23](file://app/notifications/channel_handlers/push.py#L7-L23)

### InAppHandler
Purpose:
- Stores notifications in the persistent in-app inbox.
- Validates user_id presence.
- Returns a success result indicating storage.

Recipient processing:
- Requires a user_id.

Error handling:
- No external provider calls; persistence errors should be surfaced by the caller layer.

**Section sources**
- [in_app.py:7-23](file://app/notifications/channel_handlers/in_app.py#L7-L23)

### WebhookHandler
Purpose:
- Accepts all recipients and returns a success acknowledgement.
- Intended for generic webhook integrations where the caller supplies the endpoint.

Recipient processing:
- Always considered valid; endpoint selection is handled elsewhere.

Error handling:
- No provider calls here; HTTP delivery and retries belong to the webhook consumer/dispatcher.

**Section sources**
- [webhook.py:7-22](file://app/notifications/channel_handlers/webhook.py#L7-L22)

### TwilioSmsHandler
Purpose:
- Sends SMS via Twilio REST API.
- Supports messaging service SID or from_number routing.
- Resolves credentials from owner-managed system settings first, then auth config, then environment variables.
- Honors a global SMS delivery flag.

Configuration resolution:
- Owner-managed SystemConfig values take precedence.
- Environment variable fallbacks are supported for backward compatibility.
- Client is lazily initialized and refreshed after credential rotation.

Recipient processing:
- Requires a phone number with minimum length.

Delivery logic:
- Truncates long bodies to avoid provider limits.
- Uses messaging_service_sid when configured; otherwise requires from_number.
- Returns provider SID on success.

Error handling:
- Logs only exception types and safe codes.
- Returns structured failure results with appropriate response codes.

```mermaid
flowchart TD
Start(["TwilioSmsHandler.deliver"]) --> CheckPhone["Check recipient.phone"]
CheckPhone --> |Missing| FailPhone["Return 400 no recipient"]
CheckPhone --> |Present| GetClient["_get_client()<br/>check flags, config, env"]
GetClient --> |None| FailClient["Return 500 client not configured"]
GetClient --> BuildParams["Build params<br/>messaging_service_sid or from_"]
BuildParams --> |Missing| FailFrom["Return 500 missing from/messaging_service_sid"]
BuildParams --> CallAPI["client.messages.create(...)"]
CallAPI --> Ok{"Success?"}
Ok --> |Yes| ReturnOk["Return success with provider SID"]
Ok --> |No| LogErr["Log exception type"]
LogErr --> ReturnFail["Return 502 delivery failed"]
```

**Diagram sources**
- [twilio_sms.py:53-183](file://app/notifications/channel_handlers/twilio_sms.py#L53-L183)

**Section sources**
- [twilio_sms.py:53-183](file://app/notifications/channel_handlers/twilio_sms.py#L53-L183)

### TwilioWhatsAppHandler
Purpose:
- Sends WhatsApp messages via Twilio’s WhatsApp Business API.
- Normalizes recipient numbers to whatsapp:+... format.
- Reuses the same owner-managed configuration pattern as SMS.

Configuration resolution:
- Owner-managed SystemConfig values take precedence.
- Environment variable fallbacks are supported.
- Client is lazily initialized and refreshed after credential rotation.

Recipient processing:
- Requires a phone number with minimum length.

Delivery logic:
- Ensures whatsapp: prefix.
- Requires a configured WhatsApp sender address.
- Returns provider SID on success.

Error handling:
- Logs only exception types and safe codes.
- Returns structured failure results with appropriate response codes.

**Section sources**
- [twilio_sms.py:186-297](file://app/notifications/channel_handlers/twilio_sms.py#L186-L297)

### OCIEmailHandler
Purpose:
- Sends emails via Oracle Cloud Infrastructure Email Delivery REST API.
- Supports Instance Principals authentication on OCI VMs and config file authentication as a fallback.
- Reads region, compartment ID, sender address, and suppression list preference from owner-managed settings or environment variables.

Configuration resolution:
- Owner-managed SystemConfig values take precedence.
- Environment variable fallbacks are supported with typed parsing.
- Client initialization is lazy and guarded by compartment ID presence.

Recipient processing:
- Requires an email field containing “@”.

Delivery logic:
- Builds JSON payload with subject, bodyText, and bodyHtml.
- Signs requests using OCI signer (Instance Principals or config file).
- Returns provider response details on failure.

Error handling:
- Distinguishes OCI service errors from unexpected exceptions.
- Returns structured failure results with provider-specific codes.

```mermaid
flowchart TD
Start(["OCIEmailHandler.deliver"]) --> CheckEmail["Check recipient.email"]
CheckEmail --> |Missing| FailEmail["Return 400 no recipient"]
CheckEmail --> CheckCompartment["Check compartment_id"]
CheckCompartment --> |Missing| FailComp["Return 500 compartment not configured"]
CheckCompartment --> InitClient["Lazy init client<br/>Instance Principals or config file"]
InitClient --> |None| FailInit["Return 500 client not initialized"]
InitClient --> BuildPayload["Build JSON payload"]
BuildPayload --> SignSend["Sign request and send"]
SignSend --> Ok{"Success?"}
Ok --> |Yes| ReturnOk["Return success with provider info"]
Ok --> |ServiceError| ReturnSvc["Return service error code/message"]
Ok --> |Unexpected| ReturnErr["Return 500 unexpected error"]
```

**Diagram sources**
- [oci_email.py:16-214](file://app/notifications/channel_handlers/oci_email.py#L16-L214)

**Section sources**
- [oci_email.py:16-214](file://app/notifications/channel_handlers/oci_email.py#L16-L214)

### Channel Selection Logic and Fallback Mechanisms
- Delivery zone policy enforces:
  - in_app is always honored for known internal users.
  - External channels require explicit opt-in or dual delivery intent.
  - Webhook is treated as always external.
- Fallback behavior:
  - If oci_email fails, the service automatically tries the standard email channel.
  - Unknown channels are skipped and logged.
  - All failures are recorded per channel with safe error codes.

```mermaid
flowchart TD
A["Start send()"] --> B["Resolve effective channels"]
B --> C["For each channel"]
C --> D{"Handler exists?"}
D --> |No| E["Log warning, skip"]
D --> |Yes| F{"validate_recipient()"}
F --> |No| G["Mark channel failure"]
F --> |Yes| H["deliver()"]
H --> I{"success?"}
I --> |Yes| J["Log success, break fallback chain"]
I --> |No| K["Log failure, try fallback if any"]
K --> L{"Fallback available?"}
L --> |Yes| H
L --> |No| M["Mark channel failure"]
J --> N["Update notification status"]
M --> N
E --> N
G --> N
```

**Diagram sources**
- [services.py:204-279](file://app/notifications/services.py#L204-L279)
- [services.py:421-527](file://app/notifications/services.py#L421-L527)

**Section sources**
- [services.py:204-279](file://app/notifications/services.py#L204-L279)
- [services.py:421-527](file://app/notifications/services.py#L421-L527)

## Dependency Analysis
- NotificationService imports and instantiates all channel handlers in its HANDLERS registry.
- EmailHandler depends on the shared SMTP transport for actual delivery.
- Twilio handlers depend on the Twilio SDK and owner-managed configuration.
- OCIEmailHandler depends on the OCI SDK and signed HTTP requests.
- Services apply delivery zone policy and preference checks before invoking handlers.

```mermaid
graph LR
NS["NotificationService"] --> EH["EmailHandler"]
NS --> SMH["SmsHandler"]
NS --> PH["PushHandler"]
NS --> IH["InAppHandler"]
NS --> WH["WebhookHandler"]
NS --> OEH["OCIEmailHandler"]
NS --> TSMH["TwilioSmsHandler"]
NS --> TWH["TwilioWhatsAppHandler"]
EH --> ET["SMTP Transport"]
OEH --> OCI["OCI Email REST"]
TSMH --> TW["Twilio REST"]
TWH --> TW
PH --> FCM["FCM"]
```

**Diagram sources**
- [services.py:61-77](file://app/notifications/services.py#L61-L77)
- [email.py:7-96](file://app/notifications/channel_handlers/email.py#L7-L96)
- [twilio_sms.py:53-183](file://app/notifications/channel_handlers/twilio_sms.py#L53-L183)
- [twilio_sms.py:186-297](file://app/notifications/channel_handlers/twilio_sms.py#L186-L297)
- [oci_email.py:16-214](file://app/notifications/channel_handlers/oci_email.py#L16-L214)
- [email_transport.py:35-105](file://app/notifications/email_transport.py#L35-L105)

**Section sources**
- [services.py:61-77](file://app/notifications/services.py#L61-L77)

## Performance Considerations
- Lazy provider client initialization:
  - Twilio and OCI handlers initialize clients lazily and refresh them on credential changes to minimize startup cost and network I/O.
- Template rendering isolation:
  - EmailHandler isolates template rendering failures and falls back to a default template without logging sensitive content.
- Safe logging:
  - Handlers and services log exception types and short error codes rather than full exception strings or recipient payloads.
- Preference checks early:
  - PreferenceService.is_allowed is called before creating or delivering notifications to avoid unnecessary work.
- Fallback chains:
  - Short-circuit on success; only attempt fallbacks when necessary to reduce provider calls.
- Bulk operations:
  - Use send_multi_channel for parallel dispatch across channels while preserving per-channel results.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing recipient:
  - Email and OCI email require an email with “@”; SMS and Twilio handlers require a phone with sufficient length; push and in-app require user_id.
- Provider configuration:
  - Ensure owner-managed system settings exist for Twilio and OCI; environment variables are fallbacks.
  - For SMTP, ensure host, port, TLS/SSL, and authentication are correctly set.
- Delivery blocked by flags:
  - Global SMS delivery flag can block Twilio handlers; check the SMS delivery setting.
- Fallback behavior:
  - If OCI email fails, the service attempts standard email; verify both channels’ configurations.
- Error codes:
  - Inspect response_code and error_code in handler results; they are designed to be safe and informative without leaking secrets.

**Section sources**
- [email.py:7-96](file://app/notifications/channel_handlers/email.py#L7-L96)
- [email_transport.py:35-105](file://app/notifications/email_transport.py#L35-L105)
- [twilio_sms.py:53-183](file://app/notifications/channel_handlers/twilio_sms.py#L53-L183)
- [twilio_sms.py:186-297](file://app/notifications/channel_handlers/twilio_sms.py#L186-L297)
- [oci_email.py:16-214](file://app/notifications/channel_handlers/oci_email.py#L16-L214)
- [services.py:421-527](file://app/notifications/services.py#L421-L527)

## Conclusion
The channel handler architecture provides a consistent, extensible foundation for multi-channel notification delivery. Each handler implements a clear interface for validation and delivery, integrates with provider-specific transports, and adheres to safe error handling and logging practices. NotificationService coordinates channel selection, preference enforcement, fallbacks, and outcome recording. Developers can add new channels by implementing BaseChannelHandler, registering it in the service registry, and following the established validation and result conventions.

[No sources needed since this section summarizes without analyzing specific files]