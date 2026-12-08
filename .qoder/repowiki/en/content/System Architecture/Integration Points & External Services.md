# Integration Points & External Services

<cite>
**Referenced Files in This Document**
- [config.py](file://app/config.py)
- [base.py](file://app/geo/providers/base.py)
- [geoapify.py](file://app/geo/providers/geoapify.py)
- [photon.py](file://app/geo/providers/photon.py)
- [valhalla.py](file://app/geo/providers/valhalla.py)
- [flutterwave.py](file://app/wallet/payments/flutterwave.py)
- [mobile_money.py](file://app/wallet/payments/mobile_money.py)
- [paypal.py](file://app/wallet/payments/paypal.py)
- [email.py](file://app/notifications/channel_handlers/email.py)
- [oci_email.py](file://app/notifications/channel_handlers/oci_email.py)
- [twilio_sms.py](file://app/notifications/channel_handlers/twilio_sms.py)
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
This document explains how the Pamoja platform integrates with external systems and third-party providers. It focuses on geospatial services (Geoapify, Photon, Valhalla), payment gateways (Flutterwave, Mobile Money operators, PayPal), notification channels (SMTP email, OCI Email, Twilio SMS/WhatsApp), and media storage backends (local and Oracle Cloud Infrastructure). It also documents provider abstraction patterns, failover behavior, configuration management, rate limiting, error handling, and monitoring for resilient operations.

## Project Structure
External integrations are organized by domain:
- Geospatial adapters live under app/geo/providers and implement provider-neutral interfaces for geocoding and routing.
- Payment integrations live under app/wallet/payments and encapsulate provider-specific flows while auditing every step.
- Notification channel handlers live under app/notifications/channel_handlers and normalize delivery across SMTP, OCI Email, and Twilio.
- Media storage backends are configured through environment variables and can target local filesystem or OCI Object Storage.

```mermaid
graph TB
subgraph "Geospatial"
GBase["BaseProvider"]
Geoapify["GeoapifyGeocoder"]
Photon["PhotonGeocoder"]
Valhalla["ValhallaRouter"]
end
subgraph "Payments"
FW["FlutterwaveService"]
MM["MobileMoneyService"]
PP["PayPalService"]
end
subgraph "Notifications"
Email["EmailHandler"]
OCIE["OCIEmailHandler"]
Twilio["TwilioSmsHandler / TwilioWhatsAppHandler"]
end
subgraph "Storage"
Local["Local Storage"]
OCI["OCI Object Storage"]
end
Config["Config Layer"] --> GBase
Config --> FW
Config --> MM
Config --> PP
Config --> Email
Config --> OCIE
Config --> Twilio
Config --> Local
Config --> OCI
GBase --> Geoapify
GBase --> Photon
GBase --> Valhalla
```

**Diagram sources**
- [base.py:1-48](file://app/geo/providers/base.py#L1-L48)
- [geoapify.py:1-269](file://app/geo/providers/geoapify.py#L1-L269)
- [photon.py:1-154](file://app/geo/providers/photon.py#L1-L154)
- [valhalla.py:1-283](file://app/geo/providers/valhalla.py#L1-L283)
- [flutterwave.py:1-508](file://app/wallet/payments/flutterwave.py#L1-L508)
- [mobile_money.py:1-714](file://app/wallet/payments/mobile_money.py#L1-L714)
- [paypal.py:1-357](file://app/wallet/payments/paypal.py#L1-L357)
- [email.py:1-96](file://app/notifications/channel_handlers/email.py#L1-L96)
- [oci_email.py:1-214](file://app/notifications/channel_handlers/oci_email.py#L1-L214)
- [twilio_sms.py:1-297](file://app/notifications/channel_handlers/twilio_sms.py#L1-L297)
- [config.py:498-559](file://app/config.py#L498-L559)

**Section sources**
- [config.py:498-559](file://app/config.py#L498-L559)

## Core Components
- Geospatial providers: BaseProvider defines health and failure semantics; Geoapify and Photon provide geocoding; Valhalla provides routing and matrix calculations.
- Payment providers: Flutterwave, Mobile Money operators, and PayPal integrate with a consistent audit-first flow and idempotent wallet crediting.
- Notification handlers: EmailHandler uses SMTP transport; OCIEmailHandler uses OCI Email REST API; Twilio handlers support SMS and WhatsApp.
- Storage backends: Local and OCI storage are selected via STORAGE_TYPE and related environment variables.

Key responsibilities:
- Provider adapters never leak SDK objects to callers; they return canonical value objects.
- Providers report availability without network I/O; failures are explicit and trigger fallbacks where applicable.
- Payment flows create pending audits before calling providers and update them after ledger changes.
- Notification handlers validate recipients, render templates safely, and log only non-sensitive metadata.

**Section sources**
- [base.py:1-48](file://app/geo/providers/base.py#L1-L48)
- [geoapify.py:1-269](file://app/geo/providers/geoapify.py#L1-L269)
- [photon.py:1-154](file://app/geo/providers/photon.py#L1-L154)
- [valhalla.py:1-283](file://app/geo/providers/valhalla.py#L1-L283)
- [flutterwave.py:1-508](file://app/wallet/payments/flutterwave.py#L1-L508)
- [mobile_money.py:1-714](file://app/wallet/payments/mobile_money.py#L1-L714)
- [paypal.py:1-357](file://app/wallet/payments/paypal.py#L1-L357)
- [email.py:1-96](file://app/notifications/channel_handlers/email.py#L1-L96)
- [oci_email.py:1-214](file://app/notifications/channel_handlers/oci_email.py#L1-L214)
- [twilio_sms.py:1-297](file://app/notifications/channel_handlers/twilio_sms.py#L1-L297)

## Architecture Overview
The integration architecture separates concerns into provider adapters, service orchestration, and configuration. Adapters implement stable interfaces so business logic remains independent of vendor specifics. Configuration is layered and validated at startup, ensuring required secrets exist in production.

```mermaid
classDiagram
class BaseProvider {
+name
+is_available() bool
+health() ProviderHealth
}
class GeocodingProvider {
+geocode(query, limit) GeocodeResult[]
+reverse(point) GeocodeResult
}
class RoutingProvider {
+route(origin, destination, profile) RouteResult
+matrix(origins, destinations) List[]RouteResult~~
}
class GeoapifyGeocoder {
+name = "geoapify"
+is_available() bool
+geocode(...)
+reverse(...)
}
class PhotonGeocoder {
+name = "photon"
+is_available() bool
+geocode(...)
+reverse(...)
}
class ValhallaRouter {
+name = "valhalla"
+is_available() bool
+route(...)
+matrix(...)
}
BaseProvider <|-- GeoapifyGeocoder
BaseProvider <|-- PhotonGeocoder
BaseProvider <|-- ValhallaRouter
GeocodingProvider <|.. GeoapifyGeocoder
GeocodingProvider <|.. PhotonGeocoder
RoutingProvider <|.. ValhallaRouter
```

**Diagram sources**
- [base.py:1-48](file://app/geo/providers/base.py#L1-L48)
- [geoapify.py:1-269](file://app/geo/providers/geoapify.py#L1-L269)
- [photon.py:1-154](file://app/geo/providers/photon.py#L1-L154)
- [valhalla.py:1-283](file://app/geo/providers/valhalla.py#L1-L283)

## Detailed Component Analysis

### Geospatial Service Providers
- Geoapify: Primary geocoding adapter. Validates inputs, calls the provider, maps features to canonical results, and returns unresolved results on operational failures. Health checks are configuration-driven and do not perform network I/O.
- Photon: Self-hosted geocoding fallback. Returns truthful misses when disabled or unreachable. No retries; failures are logged and converted to empty or unresolved results.
- Valhalla: Road routing engine. Normalizes distances to meters and durations to seconds. Supports single route and distance/duration matrices. Unresolved pairs remain None rather than faking values.

```mermaid
flowchart TD
Start(["Geocoding Request"]) --> Validate["Validate query or point"]
Validate --> Available{"Provider available?"}
Available -- "No" --> Unresolved["Return unresolved or empty"]
Available -- "Yes" --> CallAPI["Call provider endpoint"]
CallAPI --> Success{"HTTP 2xx and valid shape?"}
Success -- "No" --> Fallback["Raise ProviderFailure or return unresolved"]
Success -- "Yes" --> Map["Map features to canonical results"]
Map --> Results["Return resolved results"]
```

**Diagram sources**
- [geoapify.py:152-269](file://app/geo/providers/geoapify.py#L152-L269)
- [photon.py:77-154](file://app/geo/providers/photon.py#L77-L154)
- [base.py:26-48](file://app/geo/providers/base.py#L26-L48)

**Section sources**
- [geoapify.py:1-269](file://app/geo/providers/geoapify.py#L1-L269)
- [photon.py:1-154](file://app/geo/providers/photon.py#L1-L154)
- [valhalla.py:1-283](file://app/geo/providers/valhalla.py#L1-L283)
- [base.py:1-48](file://app/geo/providers/base.py#L1-L48)

### Payment Gateway Integrations
- Flutterwave: Creates pending audit records before calling the provider, updates audit on success/failure, and credits the wallet only after successful verification. Includes async checkout initiation and idempotent verification.
- Mobile Money: Supports multiple operators and countries. Initiates push/STK requests, persists deposit intents, verifies webhooks with HMAC signature validation, and credits the ledger only upon confirmed webhook status.
- PayPal: Authenticates via client credentials, creates payments, captures approval URLs, executes approved payments, and updates audit trails consistently.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Wallet as "WalletService"
participant Audit as "AuditService"
participant Provider as "Payment Provider"
Client->>Wallet : Initiate deposit
Wallet->>Audit : Create pending financial audit
Wallet->>Provider : Call provider API
alt Provider success
Provider-->>Wallet : Success reference
Wallet->>Wallet : Credit ledger (idempotent)
Wallet->>Audit : Update audit completed
Wallet-->>Client : Success response
else Provider failure
Provider-->>Wallet : Error
Wallet->>Audit : Update audit failed
Wallet-->>Client : Failure response
end
```

**Diagram sources**
- [flutterwave.py:29-243](file://app/wallet/payments/flutterwave.py#L29-L243)
- [mobile_money.py:35-214](file://app/wallet/payments/mobile_money.py#L35-L214)
- [paypal.py:32-228](file://app/wallet/payments/paypal.py#L32-L228)

**Section sources**
- [flutterwave.py:1-508](file://app/wallet/payments/flutterwave.py#L1-L508)
- [mobile_money.py:1-714](file://app/wallet/payments/mobile_money.py#L1-L714)
- [paypal.py:1-357](file://app/wallet/payments/paypal.py#L1-L357)

### Notification Channel Handlers
- EmailHandler: Validates recipient, renders template safely, delegates to SMTP transport, and logs only non-sensitive outcome metadata.
- OCIEmailHandler: Resolves configuration from SystemConfig and environment, supports Instance Principals or config file authentication, and sends via OCI Email REST API with signed requests.
- TwilioSmsHandler and TwilioWhatsAppHandler: Read owner-managed settings, lazily initialize clients, enforce global SMS kill switch, and deliver SMS/WhatsApp messages with structured responses.

```mermaid
flowchart TD
NStart(["Notification Delivery"]) --> Validate["Validate recipient"]
Validate --> Render["Render template (safe fallback)"]
Render --> Transport{"Channel type"}
Transport -- "email" --> SMTP["SMTP transport"]
Transport -- "oci_email" --> OCISend["OCI Email REST API"]
Transport -- "twilio_sms" --> TwilioSMS["Twilio SMS"]
Transport -- "twilio_whatsapp" --> TwilioWA["Twilio WhatsApp"]
SMTP --> Result["Log outcome (no sensitive data)"]
OCISend --> Result
TwilioSMS --> Result
TwilioWA --> Result
```

**Diagram sources**
- [email.py:7-96](file://app/notifications/channel_handlers/email.py#L7-L96)
- [oci_email.py:16-214](file://app/notifications/channel_handlers/oci_email.py#L16-L214)
- [twilio_sms.py:53-297](file://app/notifications/channel_handlers/twilio_sms.py#L53-L297)

**Section sources**
- [email.py:1-96](file://app/notifications/channel_handlers/email.py#L1-L96)
- [oci_email.py:1-214](file://app/notifications/channel_handlers/oci_email.py#L1-L214)
- [twilio_sms.py:1-297](file://app/notifications/channel_handlers/twilio_sms.py#L1-L297)

### Media Storage Backends
- Local storage: Used in development; configurable path and URL prefix.
- OCI Object Storage: Production backend with namespace, bucket, region, access keys, and optional CDN base URL. Upload limits, quotas, and security toggles are configurable.

Configuration highlights:
- STORAGE_TYPE selects backend.
- OCI_* variables configure namespace, bucket, region, endpoints, and credentials.
- MEDIA_* variables control size limits, quotas, virus scanning, content moderation, perceptual hashing, and module permissions.

**Section sources**
- [config.py:498-559](file://app/config.py#L498-L559)

### Authentication Providers, KYC, and Compliance
- Authentication and KYC flows use system configuration and owner-managed settings. OTP, email verification, and phone verification are governed by flags and thresholds.
- KYC compliance integrates with regulatory services and stores evidence securely. The configuration layer enforces required secrets and validates production readiness.

Operational notes:
- REQUIRE_EMAIL_VERIFICATION and related flags act as fallbacks when owner-managed settings cannot be read.
- KYC_DEFAULT_JURISDICTION_CODE and AML_APPROVED_WORKING_CALENDARS influence compliance workflows.

**Section sources**
- [config.py:414-468](file://app/config.py#L414-L468)
- [config.py:380-413](file://app/config.py#L380-L413)

### Provider Abstraction Patterns and Failover
- BaseProvider standardizes name, availability, and health reporting.
- Geocoding adapters return canonical GeocodeResult objects and never fake coordinates; ProviderFailure signals operational issues that should trigger fallbacks.
- Photon acts as a best-effort fallback for geocoding; Valhalla returns unresolved measurements instead of invalid values.

Resilience principles:
- No retries inside adapters; failures are explicit and handled by higher layers.
- Availability checks are network-free; real I/O occurs only during request methods.

**Section sources**
- [base.py:1-48](file://app/geo/providers/base.py#L1-L48)
- [geoapify.py:1-269](file://app/geo/providers/geoapify.py#L1-L269)
- [photon.py:1-154](file://app/geo/providers/photon.py#L1-L154)
- [valhalla.py:1-283](file://app/geo/providers/valhalla.py#L1-L283)

### API Versioning, Rate Limiting, Error Handling, and Monitoring
- Rate limiting: Global defaults and Redis-backed storage are configured; headers enabled; swallowing errors disabled for visibility.
- Observability: Sentry DSN and OpenTelemetry exporter endpoint are configurable; audit services record financial and API call events with correlation IDs.
- Error handling: Providers raise explicit exceptions or return unresolved results; notification handlers log non-sensitive error codes; payment flows update audit records on all outcomes.

**Section sources**
- [config.py:333-339](file://app/config.py#L333-L339)
- [config.py:490-494](file://app/config.py#L490-L494)
- [flutterwave.py:110-127](file://app/wallet/payments/flutterwave.py#L110-L127)
- [email.py:82-95](file://app/notifications/channel_handlers/email.py#L82-L95)
- [twilio_sms.py:174-183](file://app/notifications/channel_handlers/twilio_sms.py#L174-L183)

### Configuration Management and Secret Rotation
- Layered environment loading: Base .env plus .env.{APP_ENV}, with external process/container variables always winning over files.
- Production validation: Hard-fails if critical secrets are missing or placeholders remain; requires independent refund policy signing key.
- Owner-managed settings: Notification and payment providers can read encrypted settings from SystemConfig; Twilio refreshes credentials on rotation and invalidates cached clients.

Rotation procedures:
- Rotate provider secrets in SystemConfig or environment; handlers refresh configuration and recreate clients as needed.
- For OCI Email, ensure compartment ID and authentication method are updated; instance metadata detection avoids unnecessary probing.

**Section sources**
- [config.py:138-210](file://app/config.py#L138-L210)
- [config.py:607-679](file://app/config.py#L607-L679)
- [twilio_sms.py:91-130](file://app/notifications/channel_handlers/twilio_sms.py#L91-L130)
- [oci_email.py:30-78](file://app/notifications/channel_handlers/oci_email.py#L30-L78)

## Dependency Analysis
External dependencies are isolated behind adapters and handlers:
- Geospatial adapters depend on HTTP clients and validators; they expose provider-neutral interfaces.
- Payment services depend on provider APIs and internal wallet/audit services; they maintain idempotency and audit trails.
- Notification handlers depend on SMTP, OCI Email, and Twilio clients; they validate recipients and sanitize logs.

```mermaid
graph LR
App["Application Modules"] --> GeoAdapters["Geospatial Adapters"]
App --> PayServices["Payment Services"]
App --> NotifHandlers["Notification Handlers"]
App --> StorageCfg["Storage Configuration"]
GeoAdapters --> Geoapify["Geoapify"]
GeoAdapters --> Photon["Photon"]
GeoAdapters --> Valhalla["Valhalla"]
PayServices --> Flutterwave["Flutterwave"]
PayServices --> MobileMoney["Mobile Money Operators"]
PayServices --> PayPal["PayPal"]
NotifHandlers --> SMTP["SMTP"]
NotifHandlers --> OCIE["OCI Email"]
NotifHandlers --> Twilio["Twilio"]
StorageCfg --> Local["Local FS"]
StorageCfg --> OCI["OCI Object Storage"]
```

**Diagram sources**
- [geoapify.py:1-269](file://app/geo/providers/geoapify.py#L1-L269)
- [photon.py:1-154](file://app/geo/providers/photon.py#L1-L154)
- [valhalla.py:1-283](file://app/geo/providers/valhalla.py#L1-L283)
- [flutterwave.py:1-508](file://app/wallet/payments/flutterwave.py#L1-L508)
- [mobile_money.py:1-714](file://app/wallet/payments/mobile_money.py#L1-L714)
- [paypal.py:1-357](file://app/wallet/payments/paypal.py#L1-L357)
- [email.py:1-96](file://app/notifications/channel_handlers/email.py#L1-L96)
- [oci_email.py:1-214](file://app/notifications/channel_handlers/oci_email.py#L1-L214)
- [twilio_sms.py:1-297](file://app/notifications/channel_handlers/twilio_sms.py#L1-L297)
- [config.py:498-559](file://app/config.py#L498-L559)

**Section sources**
- [config.py:498-559](file://app/config.py#L498-L559)

## Performance Considerations
- Geospatial adapters avoid retries and perform minimal validation before I/O; timeouts are configurable per provider.
- Payment services capture response times and update audit records efficiently; idempotency prevents duplicate credits.
- Notification handlers keep template rendering safe and avoid logging sensitive payloads; lazy client initialization reduces startup cost.
- Storage configuration allows tuning upload limits, quotas, and image quality to balance performance and compliance.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Geocoding returns no results: Check provider availability flags and configuration; verify input coordinates and query strings; inspect logs for ProviderFailure or malformed responses.
- Payment deposits fail: Ensure pending audit records exist; confirm provider credentials and sandbox vs production endpoints; review audit transaction IDs and provider references.
- Email delivery fails: Validate recipient format; check SMTP or OCI Email configuration; inspect error codes without exposing sensitive message content.
- SMS/WhatsApp delivery fails: Confirm global SMS kill switch and provider enablement; verify from_number or messaging_service_sid; check credential presence and client initialization logs.
- Storage uploads fail: Verify STORAGE_TYPE and OCI credentials; check quota and size limits; ensure CDN_BASE_URL is set if required.

**Section sources**
- [geoapify.py:213-236](file://app/geo/providers/geoapify.py#L213-L236)
- [photon.py:113-154](file://app/geo/providers/photon.py#L113-L154)
- [flutterwave.py:110-127](file://app/wallet/payments/flutterwave.py#L110-L127)
- [mobile_money.py:534-556](file://app/wallet/payments/mobile_money.py#L534-L556)
- [email.py:82-95](file://app/notifications/channel_handlers/email.py#L82-L95)
- [oci_email.py:121-138](file://app/notifications/channel_handlers/oci_email.py#L121-L138)
- [twilio_sms.py:107-130](file://app/notifications/channel_handlers/twilio_sms.py#L107-L130)
- [config.py:498-559](file://app/config.py#L498-L559)

## Conclusion
Pamoja’s integration architecture isolates external dependencies behind clear provider abstractions, enforces strict configuration and validation, and ensures resilience through explicit failure handling, idempotent operations, and comprehensive auditing. Geospatial, payment, notification, and storage components follow consistent patterns that make them easy to operate, monitor, and rotate credentials for without disrupting core application logic.