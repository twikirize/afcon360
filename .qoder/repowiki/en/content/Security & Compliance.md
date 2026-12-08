# Security & Compliance

<cite>
**Referenced Files in This Document**
- [AML_COMPLIANCE_GUIDE.md](file://Readme's/AML_COMPLIANCE_GUIDE.md)
- [security_policy.py](file://app/auth/security_policy.py)
- [password_policy.py](file://app/auth/password_policy.py)
- [sessions.py](file://app/auth/sessions.py)
- [routes.py](file://app/auth/routes.py)
- [decorators.py](file://app/auth/decorators.py)
- [tokens.py](file://app/auth/tokens.py)
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [services.py](file://app/kyc/services.py)
- [aml_service.py](file://app/compliance/aml_service.py)
- [aml_regulatory_models.py](file://app/compliance/aml_regulatory_models.py)
- [models.py](file://app/admin/compliance/models.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [forensic_audit.py](file://app/audit/forensic_audit.py)
- [crypto.py](file://app/utils/crypto.py)
- [security.py](file://app/utils/security.py)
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
This document provides comprehensive security and compliance documentation for the Pamoja platform. It covers authentication security, authorization controls, data protection, AML/KYC workflows, audit trails, privacy controls, monitoring, incident response, vulnerability management, secure coding practices, and compliance auditing procedures. The goal is to help developers, operators, auditors, and regulators understand how sensitive data is protected and how regulatory obligations are implemented.

## Project Structure
Security and compliance functionality spans several modules:
- Authentication and session handling live under `app/auth`.
- Authorization decorators and permission checks live under `app/auth/decorators.py` and related helpers.
- KYC/KYB and tiered access logic live under `app/auth/kyc_compliance.py` and `app/kyc/services.py`.
- AML screening, transaction monitoring, and regulatory reporting models live under `app/compliance`.
- Audit logging and forensic tracking live under `app/audit`.
- Encryption and input sanitization utilities live under `app/utils`.

```mermaid
graph TB
Auth["Authentication<br/>Routes, MFA, Tokens"] --> Sessions["Session Management<br/>Server & Device Sessions"]
Auth --> Policy["Security Policy<br/>Owner MFA, TOTP Proof"]
Auth --> Decorators["Authorization<br/>Role, Permission, Org Scope"]
Auth --> KYC["KYC/KYB Tiering<br/>Limits & Requirements"]
KYC --> AML["AML Screening<br/>Sanctions, PEP, Risk"]
AML --> Regulatory["Regulatory Reporting<br/>STR/SAR, CTR, IWTR, TFR"]
Sessions --> Audit["Audit & Forensics<br/>Financial, API, Data Access, Security Events"]
KYC --> Audit
AML --> Audit
Utils["Encryption & Sanitization<br/>Fernet, PBKDF2, CSRF"] --> Auth
Utils --> Audit
```

**Diagram sources**
- [routes.py](file://app/auth/routes.py)
- [sessions.py](file://app/auth/sessions.py)
- [security_policy.py](file://app/auth/security_policy.py)
- [decorators.py](file://app/auth/decorators.py)
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [services.py](file://app/kyc/services.py)
- [aml_service.py](file://app/compliance/aml_service.py)
- [aml_regulatory_models.py](file://app/compliance/aml_regulatory_models.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [forensic_audit.py](file://app/audit/forensic_audit.py)
- [crypto.py](file://app/utils/crypto.py)
- [security.py](file://app/utils/security.py)

**Section sources**
- [routes.py](file://app/auth/routes.py)
- [sessions.py](file://app/auth/sessions.py)
- [security_policy.py](file://app/auth/security_policy.py)
- [decorators.py](file://app/auth/decorators.py)
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [services.py](file://app/kyc/services.py)
- [aml_service.py](file://app/compliance/aml_service.py)
- [aml_regulatory_models.py](file://app/compliance/aml_regulatory_models.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [forensic_audit.py](file://app/audit/forensic_audit.py)
- [crypto.py](file://app/utils/crypto.py)
- [security.py](file://app/utils/security.py)

## Core Components
- Authentication security: password policy enforcement, MFA with TOTP and backup codes, session fixation prevention, token generation and verification, and owner MFA policy resolution.
- Authorization controls: role-based access control, org-scoped roles, permission decorators, wallet access gating, and audit access restrictions.
- Data protection: Fernet envelope encryption for JSON-backed credentials, PBKDF2 hashing for fields, CSRF validation, input sanitization, and redaction of secrets in logs.
- AML compliance: sanctions and PEP screening, risk scoring, transaction monitoring, CTR/structuring detection, terminated-entity registry, jurisdiction profiles, SLA timers, and goAML-style payloads.
- KYC/KYB: tiered identity verification, activity-tier requirements, limits enforcement, KYB steps mapping, and profile backfill from approved evidence.
- Audit trails: financial audit logs, API call logs, data access logs, security event logs, data change logs, and forensic attempt/completion tracking.
- Privacy and retention: GDPR data subject request model, retention policies, and per-resource retention configuration.

**Section sources**
- [security_policy.py](file://app/auth/security_policy.py)
- [password_policy.py](file://app/auth/password_policy.py)
- [sessions.py](file://app/auth/sessions.py)
- [routes.py](file://app/auth/routes.py)
- [decorators.py](file://app/auth/decorators.py)
- [tokens.py](file://app/auth/tokens.py)
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [services.py](file://app/kyc/services.py)
- [aml_service.py](file://app/compliance/aml_service.py)
- [aml_regulatory_models.py](file://app/compliance/aml_regulatory_models.py)
- [models.py](file://app/admin/compliance/models.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [forensic_audit.py](file://app/audit/forensic_audit.py)
- [crypto.py](file://app/utils/crypto.py)
- [security.py](file://app/utils/security.py)

## Architecture Overview
The platform implements a layered security architecture:
- Authentication layer validates identities, enforces MFA, rotates sessions, and issues purpose-bound tokens.
- Authorization layer enforces global roles, org-scoped roles, permissions, and feature gates (e.g., wallet).
- KYC/KYB layer computes tiers, applies limits, and integrates with KYB steps for corporate accounts.
- AML layer screens users and transactions, generates alerts, and prepares regulatory filings with SLAs.
- Audit layer records financial transactions, API calls, data access, security events, and data changes; forensic service tracks attempt vs completion.
- Utilities provide encryption, hashing, CSRF validation, and input sanitization.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Auth as "Auth Routes"
participant Session as "Sessions"
participant Policy as "Security Policy"
participant KYC as "KYC/Tiering"
participant AML as "AML Service"
participant Audit as "Audit/Forensics"
participant Utils as "Crypto/Security Utils"
Client->>Auth : Login / Register
Auth->>Policy : Check owner MFA policy
Auth->>Session : Start server/device session
Auth->>Utils : Generate CSRF token
Auth-->>Client : Redirect to dashboard or MFA step
Client->>Auth : Sensitive operation
Auth->>Policy : Require recent TOTP proof
Auth->>KYC : Calculate tier & limits
KYC-->>Auth : Allowed or blocked
Auth->>AML : Screen user/transaction
AML-->>Auth : Risk level/alerts
Auth->>Audit : Log security event
Auth-->>Client : Response with outcome
```

**Diagram sources**
- [routes.py](file://app/auth/routes.py)
- [security_policy.py](file://app/auth/security_policy.py)
- [sessions.py](file://app/auth/sessions.py)
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [aml_service.py](file://app/compliance/aml_service.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [forensic_audit.py](file://app/audit/forensic_audit.py)
- [security.py](file://app/utils/security.py)

## Detailed Component Analysis

### Authentication Security
- Password policy enforces minimum length, complexity, forbidden patterns, and expiration guidance via a decorator that redirects expired users.
- MFA supports TOTP and backup codes; successful TOTP verification records a time-bound proof bound to the exact secret fingerprint. Owner MFA policy reads persisted system config and fails closed in production if unavailable.
- Session management includes server sessions and device sessions with revocation, sliding expiry caps, and audit logging for creation/revocation.
- Token handling uses purpose-bound signed tokens with max age and nonce support for email verification and password reset.

```mermaid
flowchart TD
Start(["Login Request"]) --> Validate["Validate Credentials"]
Validate --> MFARequired{"Owner MFA Required?"}
MFARequired --> |Yes| TotpCheck["Verify TOTP or Backup Code"]
TotpCheck --> ProofRecord["Record TOTP Proof Bound to Secret"]
TotpCheck --> SessionStart["Start Server/Device Session"]
MFARequired --> |No| SessionStart
SessionStart --> RotateSID["Rotate Session ID"]
RotateSID --> AuditLog["Audit Session Creation"]
AuditLog --> End(["Authenticated"])
```

**Diagram sources**
- [security_policy.py](file://app/auth/security_policy.py)
- [routes.py](file://app/auth/routes.py)
- [sessions.py](file://app/auth/sessions.py)
- [tokens.py](file://app/auth/tokens.py)

**Section sources**
- [password_policy.py](file://app/auth/password_policy.py)
- [security_policy.py](file://app/auth/security_policy.py)
- [sessions.py](file://app/auth/sessions.py)
- [routes.py](file://app/auth/routes.py)
- [tokens.py](file://app/auth/tokens.py)

### Authorization Controls
- Role-based access control uses decorators to enforce global roles, org-scoped roles, and granular permissions.
- Wallet access requires module enabled and explicit permission.
- Audit access restricts log viewing to auditor, compliance officer, super admin, or owner roles.
- Dynamic transport permissions can act as fallback when traditional role checks fail, but owner/super admin bypass all checks.

```mermaid
classDiagram
class AuthDecorators {
+require_role(*roles)
+require_org_role(*roles)
+require_permission(permission, org_scoped=False)
+admin_required()
+owner_only()
+require_wallet_access()
+require_audit_access(required_permission="audit.view")
}
class TransportPermission {
+get_active_by_user(user_id)
}
class Policy {
+can(user, permission, org_id=None)
}
AuthDecorators --> Policy : "uses"
AuthDecorators --> TransportPermission : "fallback check"
```

**Diagram sources**
- [decorators.py](file://app/auth/decorators.py)

**Section sources**
- [decorators.py](file://app/auth/decorators.py)

### Data Protection Measures
- Encryption at rest: JSON-backed integration credentials are stored in a versioned Fernet envelope; decryption failures raise runtime errors rather than leaking ciphertext.
- Hashing: PBKDF2-HMAC-SHA512 with OWASP-recommended iterations used for field hashing; password hashing utilities generate salted hashes and verify using constant-time comparison.
- Input validation and output sanitization: helper functions remove null bytes, control characters, HTML tags, and basic SQL injection patterns; allowed-character filtering is supported.
- CSRF validation: integrates with Flask-WTF to validate tokens from form, header, or cookie.

```mermaid
flowchart TD
Ingest["Incoming Data"] --> Sanitize["Sanitize Input"]
Sanitize --> Encrypt["Encrypt Sensitive Fields"]
Encrypt --> Store["Persist Encrypted Envelope"]
Store --> Decrypt["Decrypt on Read"]
Decrypt --> Use["Use Decrypted Value"]
Ingest --> CSRF["Validate CSRF Token"]
CSRF --> Proceed["Proceed if Valid"]
```

**Diagram sources**
- [crypto.py](file://app/utils/crypto.py)
- [security.py](file://app/utils/security.py)

**Section sources**
- [crypto.py](file://app/utils/crypto.py)
- [security.py](file://app/utils/security.py)

### AML Compliance Workflows
- Screening: user and transaction screening compute risk scores, flags, and alerts based on amount thresholds, rounding, geography, and simulated sanctions/PEP lists.
- Transaction monitoring: aggregates daily/weekly/monthly statistics, detects high frequency, large amounts, and structuring patterns.
- Regulatory reporting: jurisdiction-aware profiles define thresholds, SLAs, report types, identifiers, and retention; reports include structured payload and XML content ready for FIU submission.
- Terminated entities: registry supports MATCH/VMSS equivalent screening before onboarding.
- Program governance: monitoring scenarios, back-testing, training records, attestations, and retention policies.

```mermaid
flowchart TD
UserTx["User Transaction"] --> Screen["Screen User & Transaction"]
Screen --> RiskCalc["Calculate Risk Score & Level"]
RiskCalc --> Alerts{"Alerts Generated?"}
Alerts --> |Yes| Queue["Triage in AML Queue"]
Alerts --> |No| Continue["Continue Processing"]
Queue --> SAR["Create SAR/STR Report"]
SAR --> Jurisdiction["Apply Jurisdiction Profile"]
Jurisdiction --> SLA["Compute Due Date (SLA Timer)"]
SLA --> File["Generate goAML Payload/XML"]
File --> Submit["File to FIU Portal"]
```

**Diagram sources**
- [aml_service.py](file://app/compliance/aml_service.py)
- [aml_regulatory_models.py](file://app/compliance/aml_regulatory_models.py)
- [AML_COMPLIANCE_GUIDE.md](file://Readme's/AML_COMPLIANCE_GUIDE.md)

**Section sources**
- [aml_service.py](file://app/compliance/aml_service.py)
- [aml_regulatory_models.py](file://app/compliance/aml_regulatory_models.py)
- [AML_COMPLIANCE_GUIDE.md](file://Readme's/AML_COMPLIANCE_GUIDE.md)

### KYC/KYB Verification Processes
- Tier calculation considers phone verification, national ID, selfie/biometric, address, tax, financial evidence, and KYB steps for corporate accounts.
- Activity-tier requirements gate features; limits are enforced per tier with daily/monthly usage tracking.
- Approved KYC records can backfill missing canonical profile facts without overwriting verified values.
- Rejection and reversion flows update profile status and emit notifications.

```mermaid
flowchart TD
Submit["Submit KYC Evidence"] --> Approve["Approve/Reject Record"]
Approve --> Backfill["Backfill Missing Profile Facts"]
Backfill --> TierCalc["Calculate KYC Tier"]
TierCalc --> Limits["Apply Daily/Monthly Limits"]
Limits --> Gate["Gate Activities by Tier"]
Approve --> Notify["Emit Notification Signals"]
```

**Diagram sources**
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [services.py](file://app/kyc/services.py)

**Section sources**
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [services.py](file://app/kyc/services.py)

### Audit Trail Implementation
- Financial audit logs capture immutable transaction details, balances before/after, fees, external references, risk flags, and context.
- API audit logs track third-party integrations with sanitized payloads and headers.
- Data access logs record who accessed what, why, and legal basis.
- Security event logs capture severity-tagged events with optional alerting for critical severity.
- Data change logs sanitize sensitive fields and record old/new values with actor/effective identity.
- Forensic audit service pairs attempt and completion records, supports blocked attempts, pending reviews, and timeline queries.

```mermaid
classDiagram
class FinancialAuditLog {
+log_transaction(...)
}
class APIAuditLog {
+log_api_call(...)
}
class DataAccessLog {
+log_access(...)
}
class SecurityEventLog {
+log_event(...)
}
class DataChangeLog {
+log_change(...)
}
class ForensicAuditService {
+log_attempt(...)
+log_completion(...)
+log_blocked(...)
+log_action(...)
}
ForensicAuditService --> DataChangeLog : "writes attempt/completion/blocked"
ForensicAuditService --> SecurityEventLog : "logs high-risk events"
```

**Diagram sources**
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [forensic_audit.py](file://app/audit/forensic_audit.py)

**Section sources**
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [forensic_audit.py](file://app/audit/forensic_audit.py)

### Privacy Controls, Data Retention, and GDPR
- Data subject request model supports access, deletion, rectification, portability, and objection requests with verification, assignment, SLA tracking, and legal basis recording.
- Retention policies define per-resource-type retention years, auto-purge flags, review history, and notes.
- KYC scope aggregation ensures only verified, non-expired evidence contributes to tier advancement.

**Section sources**
- [models.py](file://app/admin/compliance/models.py)
- [aml_regulatory_models.py](file://app/compliance/aml_regulatory_models.py)
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)

### Security Monitoring, Threat Detection, Incident Response, and Vulnerability Management
- Security event logging captures intrusion indicators, brute-force attempts, and other anomalies with severity tagging.
- AML queue triages suspicious activity and supports SAR filing with SLA timers.
- Forensic audit provides timelines and pending reviews for rapid investigation.
- Operational runbook in the AML guide outlines daily, monthly, quarterly tasks including scenario calibration, back-testing, training, attestations, and retention reviews.

**Section sources**
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [aml_service.py](file://app/compliance/aml_service.py)
- [forensic_audit.py](file://app/audit/forensic_audit.py)
- [AML_COMPLIANCE_GUIDE.md](file://Readme's/AML_COMPLIANCE_GUIDE.md)

### Security Testing, Penetration Testing Guidelines, and Compliance Auditing Procedures
- Tests exist across auth, KYC, transport, wallet, and audit domains; they cover MFA security, policy enforcement, permission contracts, and audit serialization.
- Penetration testing should focus on authentication flows, session fixation, CSRF, input sanitization, encryption envelopes, and AML screening boundaries.
- Compliance auditing should verify jurisdiction profiles, SLA timers, report payloads, terminated-entity screening, training records, attestations, and retention policies.

**Section sources**
- [routes.py](file://app/auth/routes.py)
- [security_policy.py](file://app/auth/security_policy.py)
- [decorators.py](file://app/auth/decorators.py)
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [aml_regulatory_models.py](file://app/compliance/aml_regulatory_models.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)

### Secure Coding Practices, Code Review Requirements, and Security Training
- Centralized security utilities enforce consistent hashing, encryption, CSRF validation, and input sanitization.
- Authorization decorators standardize role/permission checks and deny-with-audit behavior.
- AML program governance includes staff training records and MLRO attestations; periodic calibration and back-testing ensure monitoring effectiveness.

**Section sources**
- [security.py](file://app/utils/security.py)
- [decorators.py](file://app/auth/decorators.py)
- [aml_regulatory_models.py](file://app/compliance/aml_regulatory_models.py)
- [AML_COMPLIANCE_GUIDE.md](file://Readme's/AML_COMPLIANCE_GUIDE.md)

## Dependency Analysis
Key dependency relationships:
- Auth routes depend on security policy, sessions, tokens, and decorators.
- KYC tiering depends on profile models, individual verification, and organisation KYB services.
- AML service depends on user/transaction models and writes to screening and monitoring tables.
- Audit subsystem depends on base models and enums; forensic service composes attempt/completion records and security events.
- Utilities provide shared encryption/hashing/CSRF functions consumed across modules.

```mermaid
graph LR
Routes["Auth Routes"] --> Policy["Security Policy"]
Routes --> Sessions["Sessions"]
Routes --> Tokens["Tokens"]
Routes --> Decorators["Decorators"]
Decorators --> Policy
KYC["KYC Tiering"] --> Profiles["Profile Models"]
KYC --> KYB["Org KYB Services"]
AML["AML Service"] --> Users["User Model"]
AML --> Tx["Transaction Model"]
Audit["Audit Subsystem"] --> Base["BaseModel"]
Forensic["Forensic Service"] --> Audit
Utils["Crypto/Security Utils"] --> Routes
Utils --> Audit
```

**Diagram sources**
- [routes.py](file://app/auth/routes.py)
- [security_policy.py](file://app/auth/security_policy.py)
- [sessions.py](file://app/auth/sessions.py)
- [tokens.py](file://app/auth/tokens.py)
- [decorators.py](file://app/auth/decorators.py)
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [aml_service.py](file://app/compliance/aml_service.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [forensic_audit.py](file://app/audit/forensic_audit.py)
- [crypto.py](file://app/utils/crypto.py)
- [security.py](file://app/utils/security.py)

**Section sources**
- [routes.py](file://app/auth/routes.py)
- [security_policy.py](file://app/auth/security_policy.py)
- [sessions.py](file://app/auth/sessions.py)
- [tokens.py](file://app/auth/tokens.py)
- [decorators.py](file://app/auth/decorators.py)
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [aml_service.py](file://app/compliance/aml_service.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [forensic_audit.py](file://app/audit/forensic_audit.py)
- [crypto.py](file://app/utils/crypto.py)
- [security.py](file://app/utils/security.py)

## Performance Considerations
- Session touch operations throttle updates to avoid excessive writes; sliding expiry respects absolute caps.
- KYC tier calculation uses request-scoped memoization to reduce redundant DB queries within a single request.
- Audit logging uses direct connection execution for security events to avoid autoflush warnings during flush events.
- AML monitoring aggregates transactions efficiently and flags high-frequency/large-amount patterns with configurable thresholds.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- If owner MFA policy cannot be read in production, login fails closed to prevent privilege downgrade.
- If Redis or database URLs are missing in deployed environments, startup raises runtime errors to prevent silent degradation.
- If ENCRYPTION_KEY is missing or placeholder, startup raises runtime errors; do not replace without re-encrypting stored secrets.
- If CSRF validation fails, requests are rejected; ensure tokens are present in forms, headers, or cookies.
- If KYC tier calculation fails due to calendar/configuration/database issues, limits fail closed to avoid widening regulated allowances.

**Section sources**
- [security_policy.py](file://app/auth/security_policy.py)
- [security.py](file://app/utils/security.py)
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)

## Conclusion
The Pamoja platform implements a robust security and compliance posture: strong authentication with MFA and session hardening, fine-grained authorization, encrypted storage and hashed fields, comprehensive AML/KYC workflows with jurisdiction-aware reporting, extensive audit trails, and privacy controls with retention policies. Continuous calibration, training, attestations, and operational runbooks ensure ongoing regulatory alignment.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices
- AML compliance guide provides an end-to-end view of pillars, third-party requirements, jurisdiction profiles, scorecards, gaps, and roadmap items.
- Compliance case and data subject request models support case management and GDPR workflows.
- Forensic audit service offers timelines, pending reviews, and blocked attempts for investigations.

**Section sources**
- [AML_COMPLIANCE_GUIDE.md](file://Readme's/AML_COMPLIANCE_GUIDE.md)
- [models.py](file://app/admin/compliance/models.py)
- [forensic_audit.py](file://app/audit/forensic_audit.py)