# KYC & Compliance System

<cite>
**Referenced Files in This Document**
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [models.py](file://app/kyc/models.py)
- [services.py](file://app/kyc/services.py)
- [routes.py](file://app/kyc/routes.py)
- [nira_verification.py](file://app/kyc/nira_verification.py)
- [selfie_pair.py](file://app/kyc/selfie_pair.py)
- [aml_service.py](file://app/compliance/aml_service.py)
- [aml_regulatory_models.py](file://app/compliance/aml_regulatory_models.py)
- [aml_regulatory_service.py](file://app/compliance/aml_regulatory_service.py)
- [regulatory_reporting.py](file://app/wallet/services/regulatory_reporting.py)
- [AML_COMPLIANCE_GUIDE.md](file://Readme's/AML_COMPLIANCE_GUIDE.md)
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
This document explains the KYC and compliance system for identity verification tiers, document processing, selfie pairing, address verification, NIRA integration, AML screening, transaction monitoring, regulatory reporting, audit trails, and data privacy considerations. It is written to be accessible to both technical and non-technical readers while providing precise references to the codebase.

The system implements a six-tier KYC model from TIER_0_UNREGISTERED through TIER_5_CORPORATE, enforces per-tier limits, integrates with external verification services (NIRA), and provides AML/CFT controls including suspicious activity detection, transaction monitoring, and regulatory reporting.

## Project Structure
The KYC and compliance functionality spans several modules:
- KYC tier engine and requirements live under app/auth/kyc_compliance.py.
- KYC records, models, and service layer are under app/kyc/.
- NIRA verification logic is under app/kyc/nira_verification.py.
- Cross-device selfie pairing is under app/kyc/selfie_pair.py.
- AML screening and monitoring are under app/compliance/aml_service.py.
- Regulatory reporting models and services are under app/compliance/aml_regulatory_models.py and app/compliance/aml_regulatory_service.py.
- Wallet-side regulatory reporting helpers are under app/wallet/services/regulatory_reporting.py.

```mermaid
graph TB
subgraph "KYC Core"
KCM["KYC Tier Engine<br/>app/auth/kyc_compliance.py"]
KMR["KYC Models<br/>app/kyc/models.py"]
KSV["KYC Services<br/>app/kyc/services.py"]
KRT["KYC Routes<br/>app/kyc/routes.py"]
end
subgraph "Verification Integrations"
NIRA["NIRA Verification<br/>app/kyc/nira_verification.py"]
SELFIE["Selfie Pairing<br/>app/kyc/selfie_pair.py"]
end
subgraph "Compliance & AML"
AMS["AML Service<br/>app/compliance/aml_service.py"]
ARS["Regulatory Service<br/>app/compliance/aml_regulatory_service.py"]
ARM["Regulatory Models<br/>app/compliance/aml_regulatory_models.py"]
WRR["Wallet Regulatory Reporting<br/>app/wallet/services/regulatory_reporting.py"]
end
KRT --> KSV
KSV --> KMR
KRT --> KCM
KRT --> NIRA
KRT --> SELFIE
KCM --> KSV
KSV --> AMS
AMS --> ARS
ARS --> ARM
WRR --> ARS
```

**Diagram sources**
- [kyc_compliance.py:105-146](file://app/auth/kyc_compliance.py#L105-L146)
- [models.py:11-89](file://app/kyc/models.py#L11-L89)
- [services.py:29-131](file://app/kyc/services.py#L29-L131)
- [routes.py:25-41](file://app/kyc/routes.py#L25-L41)
- [nira_verification.py:14-136](file://app/kyc/nira_verification.py#L14-L136)
- [selfie_pair.py:1-39](file://app/kyc/selfie_pair.py#L1-L39)
- [aml_service.py:102-231](file://app/compliance/aml_service.py#L102-L231)
- [aml_regulatory_service.py:306-327](file://app/compliance/aml_regulatory_service.py#L306-L327)
- [aml_regulatory_models.py:54-79](file://app/compliance/aml_regulatory_models.py#L54-L79)
- [regulatory_reporting.py:46-83](file://app/wallet/services/regulatory_reporting.py#L46-L83)

**Section sources**
- [kyc_compliance.py:105-146](file://app/auth/kyc_compliance.py#L105-L146)
- [models.py:11-89](file://app/kyc/models.py#L11-L89)
- [services.py:29-131](file://app/kyc/services.py#L29-L131)
- [routes.py:25-41](file://app/kyc/routes.py#L25-L41)
- [nira_verification.py:14-136](file://app/kyc/nira_verification.py#L14-L136)
- [selfie_pair.py:1-39](file://app/kyc/selfie_pair.py#L1-L39)
- [aml_service.py:102-231](file://app/compliance/aml_service.py#L102-L231)
- [aml_regulatory_service.py:306-327](file://app/compliance/aml_regulatory_service.py#L306-L327)
- [aml_regulatory_models.py:54-79](file://app/compliance/aml_regulatory_models.py#L54-L79)
- [regulatory_reporting.py:46-83](file://app/wallet/services/regulatory_reporting.py#L46-L83)

## Core Components
- Six-tier KYC engine: TIER_0_UNREGISTERED through TIER_5_CORPORATE, with owner-configurable requirements and limits.
- KYC record model: stores evidence, status, risk scores, compliance flags, and scope.
- KYC service layer: submission, approval, rejection, reversion, compliance referral, and cache invalidation.
- NIRA integration: format validation, watchlist checks, auto-verify toggle, and report generation.
- Selfie pairing: cross-device capture with signed tokens, Redis-backed state, and single-use consumption.
- AML service: user screening, transaction screening, pattern detection, and SAR eligibility.
- Regulatory reporting: STR/SAR/CTR/IWTR/TFR filing records, SLA computation, and goAML-style serialization.

Key responsibilities:
- Tier calculation and limit enforcement.
- Evidence aggregation across multiple KYC records.
- Canonical profile backfill from approved KYC evidence.
- Audit logging and compliance decision logging.
- External integrations (NIRA, media storage).

**Section sources**
- [kyc_compliance.py:105-146](file://app/auth/kyc_compliance.py#L105-L146)
- [kyc_compliance.py:233-376](file://app/auth/kyc_compliance.py#L233-L376)
- [kyc_compliance.py:410-486](file://app/auth/kyc_compliance.py#L410-L486)
- [models.py:11-163](file://app/kyc/models.py#L11-L163)
- [services.py:29-131](file://app/kyc/services.py#L29-L131)
- [services.py:289-367](file://app/kyc/services.py#L289-L367)
- [services.py:692-737](file://app/kyc/services.py#L692-L737)
- [nira_verification.py:14-136](file://app/kyc/nira_verification.py#L14-L136)
- [selfie_pair.py:85-115](file://app/kyc/selfie_pair.py#L85-L115)
- [aml_service.py:102-231](file://app/compliance/aml_service.py#L102-L231)
- [aml_regulatory_service.py:306-327](file://app/compliance/aml_regulatory_service.py#L306-L327)

## Architecture Overview
The KYC and compliance architecture centers on a canonical tier authority that computes the effective KYC tier at read time, aggregates evidence across all KYC records, and enforces limits. Submission routes orchestrate NIRA verification, watchlist checks, canonical identity writes, and KYC record creation. The AML service screens users and transactions, detects patterns, and generates alerts. Regulatory reporting creates structured filings with SLAs and goAML-style payloads.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "KYC Routes"
participant NIRA as "NIRA Verification"
participant Watch as "Watchlist Check"
participant Profile as "Canonical Profile"
participant KYC as "KycService"
participant DB as "Database"
participant AML as "AML Service"
participant Reg as "Regulatory Service"
Client->>Routes : Submit National ID
Routes->>NIRA : verify_national_id(...)
NIRA-->>Routes : result (format, manual_review, id_number_masked)
Routes->>Watch : check_id_against_watchlist(id_number)
Watch-->>Routes : watchlist (risk_score, recommended_action)
alt kyc_first or DOB missing
Routes->>Profile : _write_canonical_identity_from_kyc(...)
Profile-->>Routes : success/fail
end
Routes->>DB : Create KycRecord (status=pending/manual_review/verified)
Routes->>Reg : generate_nira_report(...)
Note over Routes,DB : Record persists; compliance report generated
Client->>KYC : Approve/Reject/Revert
KYC->>DB : Update KycRecord + Profile
KYC->>AML : Optional flag/report thresholds
KYC-->>Client : Decision + notifications
```

**Diagram sources**
- [routes.py:593-790](file://app/kyc/routes.py#L593-L790)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)
- [services.py:289-367](file://app/kyc/services.py#L289-L367)
- [aml_regulatory_service.py:306-327](file://app/compliance/aml_regulatory_service.py#L306-L327)

## Detailed Component Analysis

### Six-Tier KYC Model and Requirements
- Tiers:
  - TIER_0_UNREGISTERED: No transactions permitted.
  - TIER_1_BASIC: Phone verified + full name; limited daily/monthly limits.
  - TIER_2_STANDARD: National ID verified; standard limits.
  - TIER_3_ENHANCED: Proof of address; TIN configurable for individuals.
  - TIER_4_PREMIUM: Income source + bank reference; higher limits.
  - TIER_5_CORPORATE: KYB + license; custom limits via organisation KYB.
- Requirements are owner-configurable and enforced via TIER_REQUIREMENTS and related proxies.
- Fulfillment percentage maps achieved tier to UI progress.
- Activity restrictions are derived from ACTIVITY_TIER_REQUIREMENTS.

```mermaid
flowchart TD
Start(["Calculate KYC Tier"]) --> LoadUser["Load User by internal ID or public_id"]
LoadUser --> PhoneCheck{"Phone verified?"}
PhoneCheck --> |No| Tier0["Tier 0 Unregistered"]
PhoneCheck --> |Yes| ScopeEval["Aggregate KYC scope across records"]
ScopeEval --> Tier2["Evaluate Tier 2 Standard"]
Tier2 --> Tier3["Evaluate Tier 3 Enhanced"]
Tier3 --> Tier4["Evaluate Tier 4 Premium"]
Tier4 --> Tier5["Evaluate Tier 5 Corporate via KYB"]
Tier5 --> BuildResponse["Build response with limits and missing requirements"]
BuildResponse --> End(["Return tier info"])
```

**Diagram sources**
- [kyc_compliance.py:233-376](file://app/auth/kyc_compliance.py#L233-L376)
- [kyc_compliance.py:410-486](file://app/auth/kyc_compliance.py#L410-L486)

**Section sources**
- [kyc_compliance.py:105-146](file://app/auth/kyc_compliance.py#L105-L146)
- [kyc_compliance.py:233-376](file://app/auth/kyc_compliance.py#L233-L376)
- [kyc_compliance.py:410-486](file://app/auth/kyc_compliance.py#L410-L486)

### KYC Records and Status Tracking
- KycRecord stores evidence, status, provider, risk scores, compliance flags, and scope.
- Statuses include pending, approved, rejected, expired, and manual_review variants.
- Enhanced risk calculation considers age, country, and verification score.
- Expiry tracking supports warning windows configured via KYC settings.
- get_kyc_tier_requirements maps record types to tier requirements.

```mermaid
classDiagram
class KycRecord {
+BigInteger user_id
+String record_type
+String document_type
+String id_type
+String id_number
+String id_number_masked
+String document_url
+String selfie_url
+String address_line1
+String address_line2
+String city
+String state
+String postal_code
+String country
+String status
+String provider
+String checked_by
+DateTime verified_at
+String rejection_reason
+String verification_id
+String document_number
+BigInteger verified_by_id
+String reference_code
+String front_image_url
+String back_image_url
+String verification_method
+Integer verification_score
+Integer risk_score
+JSON scope
+JSON raw_response
+Integer compliance_case_id
+String compliance_status
+Text compliance_notes
+DateTime compliance_reviewed_at
+BigInteger compliance_reviewed_by
+Boolean referred_to_compliance
+DateTime referred_at
+BigInteger referred_by
+DateTime expiry_date
+Float enhanced_risk_score
+JSON risk_factors
+Boolean aml_screened
+Boolean pep_screened
+Boolean sanctions_screened
+calculate_enhanced_risk() Dict
+is_expiring_soon(days) bool
+get_kyc_tier_requirements() Dict
}
```

**Diagram sources**
- [models.py:11-163](file://app/kyc/models.py#L11-L163)

**Section sources**
- [models.py:11-163](file://app/kyc/models.py#L11-L163)

### KYC Submission, Approval, Rejection, and Reversion
- submit_kyc creates a KycRecord with masked ID number, provider tag, and audit logs.
- approve_kyc sets status to approved, backfills canonical profile facts, updates profile verification status, syncs legacy kyc_level snapshot, emits signals, and logs decisions.
- reject_kyc sets status to rejected, updates profile, and logs decisions.
- revert_kyc resets an approved record to rejected, revokes profile verification, and logs decisions.
- refer_to_compliance creates a compliance case and links it to the KYC record.

```mermaid
sequenceDiagram
participant Admin as "Admin/Reviewer"
participant KYC as "KycService"
participant DB as "Database"
participant Profile as "UserProfile"
participant Signals as "Notification Signals"
Admin->>KYC : approve_kyc(record_id, reviewer_id, kyc_level)
KYC->>DB : Update KycRecord (approved, verified_at, checked_by)
KYC->>Profile : Backfill missing canonical facts
KYC->>DB : Commit changes
KYC->>Signals : Emit kyc_approved
KYC-->>Admin : Approved record
```

**Diagram sources**
- [services.py:289-367](file://app/kyc/services.py#L289-L367)

**Section sources**
- [services.py:29-131](file://app/kyc/services.py#L29-L131)
- [services.py:289-367](file://app/kyc/services.py#L289-L367)
- [services.py:369-421](file://app/kyc/services.py#L369-L421)
- [services.py:423-497](file://app/kyc/services.py#L423-L497)
- [services.py:692-737](file://app/kyc/services.py#L692-L737)

### Document Upload and Verification Workflow
- Address verification route accepts document URL and address fields, validates presence, and submits via KycService with record_type "address_verification".
- National ID verification flow:
  - Validates NIN format.
  - Checks watchlist.
  - Optionally writes canonical identity facts if missing.
  - Creates KycRecord with appropriate status based on auto-verify/manual review.
  - Generates NIRA compliance report.

```mermaid
flowchart TD
A["Submit Address Verification"] --> B["Validate fields"]
B --> C["Call KycService.submit_kyc(address_verification)"]
C --> D["Persist KycRecord (pending)"]
E["Submit National ID"] --> F["Validate NIN format"]
F --> G["Watchlist check"]
G --> H{"Auto-verify enabled?"}
H --> |Yes| I["Create KycRecord (verified)"]
H --> |No| J["Create KycRecord (manual_review/pending)"]
I --> K["Generate NIRA report"]
J --> K
```

**Diagram sources**
- [routes.py:418-457](file://app/kyc/routes.py#L418-L457)
- [routes.py:593-790](file://app/kyc/routes.py#L593-L790)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)

**Section sources**
- [routes.py:418-457](file://app/kyc/routes.py#L418-L457)
- [routes.py:593-790](file://app/kyc/routes.py#L593-L790)

### Selfie Pairing and Biometric Evidence
- Cross-device pairing uses a signed token carrying nonce and owner_public_id with short TTL.
- Redis-backed session tracks pending -> ready -> consumed states.
- Companion page renders minimal capture UI without login; upload endpoint is rate-limited and CSRF-exempt.
- Media persistence uses MediaService; pairing state is bound to the owner’s user id.
- Single-use consumption ensures one capture per token; new pairing invalidates previous.

```mermaid
sequenceDiagram
participant Desktop as "Desktop Browser"
participant API as "KYC Routes"
participant Redis as "Redis Store"
participant Phone as "Phone Companion"
participant Media as "MediaService"
Desktop->>API : POST /kyc/selfie/pair
API->>Redis : create_pair_session(user_id, owner_public_id, nonce)
API-->>Desktop : token, qr_svg_data_uri, expires_in
Desktop->>Phone : Scan QR / open companion URL
Phone->>API : POST /kyc/selfie/companion/upload (token, selfie_data_url)
API->>Media : upload_photo(module="kyc", entity_id=owner_public_id)
Media-->>API : media_url
API->>Redis : mark_pair_ready(nonce, media_url)
Desktop->>API : GET /kyc/selfie/companion/status
API->>Redis : get_pair_session(nonce)
API-->>Desktop : status=ready
Desktop->>API : Consume pairing during KYC submission
API->>Redis : consume_pair(nonce, user_id)
```

**Diagram sources**
- [selfie_pair.py:85-115](file://app/kyc/selfie_pair.py#L85-L115)
- [selfie_pair.py:134-229](file://app/kyc/selfie_pair.py#L134-L229)
- [selfie_pair.py:248-302](file://app/kyc/selfie_pair.py#L248-L302)
- [selfie_pair.py:314-435](file://app/kyc/selfie_pair.py#L314-L435)

**Section sources**
- [selfie_pair.py:1-39](file://app/kyc/selfie_pair.py#L1-L39)
- [selfie_pair.py:85-115](file://app/kyc/selfie_pair.py#L85-L115)
- [selfie_pair.py:134-229](file://app/kyc/selfie_pair.py#L134-L229)
- [selfie_pair.py:248-302](file://app/kyc/selfie_pair.py#L248-L302)
- [selfie_pair.py:314-435](file://app/kyc/selfie_pair.py#L314-L435)

### NIRA Integration
- validate_nin_format enforces Ugandan NIN structure and logs unusual citizenship codes.
- verify_national_id performs format validation, audits attempts, supports auto-verify toggle, and returns masked ID plus verification metadata.
- check_id_against_watchlist computes risk score and recommended action based on patterns.
- generate_nira_report produces a compliance record with validity window and status.

```mermaid
flowchart TD
V["validate_nin_format(nin)"] --> P{"Pattern matches?"}
P --> |No| E["Return invalid format error"]
P --> |Yes| A["Audit attempt logged"]
A --> T{"Auto-verify enabled?"}
T --> |Yes| R["Return verified + auto_verified"]
T --> |No| M["Return manual_review_required"]
```

**Diagram sources**
- [nira_verification.py:14-136](file://app/kyc/nira_verification.py#L14-L136)

**Section sources**
- [nira_verification.py:14-136](file://app/kyc/nira_verification.py#L14-L136)
- [nira_verification.py:139-193](file://app/kyc/nira_verification.py#L139-L193)
- [nira_verification.py:196-226](file://app/kyc/nira_verification.py#L196-L226)

### AML Compliance Service
- AMLRiskLevel and AMLAlertType classify risk and alert categories.
- AMLScreeningResult stores user/transaction screening results, sanctions/PEP checks, risk factors, and review status.
- AMLTransactionMonitor aggregates transaction statistics and flags high frequency, large amounts, rounding, and structuring.
- screen_user and screen_transaction compute risk scores and alerts; monitor_user_transactions summarizes patterns.
- Decorator require_aml_screening blocks high-risk users and triggers periodic screening.

```mermaid
classDiagram
class AMLService {
+screen_user(user_id) AMLScreeningResult
+screen_transaction(user_id, transaction_data) AMLScreeningResult
+monitor_user_transactions(user_id, period) AMLTransactionMonitor
-_check_sanctions(user) Dict
-_check_pep(user) Dict
-_calculate_user_risk(user, sanctions_result, pep_result) Tuple
-_generate_user_alerts(user, risk_factors) List
-_convert_to_usd(amount, currency) float
-_is_rounded_amount(amount) bool
-_detect_structuring(transactions) bool
}
class AMLScreeningResult {
+BigInteger user_id
+String transaction_id
+String screening_type
+DateTime screening_date
+String risk_level
+Float risk_score
+Boolean sanctions_checked
+JSON sanctions_matches
+Boolean pep_checked
+JSON pep_matches
+JSON risk_factors
+JSON alerts_triggered
+Boolean reviewed
+BigInteger reviewed_by
+DateTime reviewed_date
+Text review_notes
}
class AMLTransactionMonitor {
+BigInteger user_id
+DateTime monitoring_date
+String period_type
+Integer total_transactions
+Float total_amount
+Float average_amount
+Float max_amount
+Integer large_transactions_count
+Boolean high_frequency_flag
+Boolean unusual_pattern_flag
+Boolean rounding_flag
+Boolean structuring_flag
+JSON countries_involved
+JSON high_risk_countries
+String alert_level
+JSON alerts_generated
}
AMLService --> AMLScreeningResult : "creates"
AMLService --> AMLTransactionMonitor : "creates"
```

**Diagram sources**
- [aml_service.py:18-100](file://app/compliance/aml_service.py#L18-L100)
- [aml_service.py:102-231](file://app/compliance/aml_service.py#L102-L231)
- [aml_service.py:233-313](file://app/compliance/aml_service.py#L233-L313)
- [aml_service.py:315-418](file://app/compliance/aml_service.py#L315-L418)
- [aml_service.py:420-489](file://app/compliance/aml_service.py#L420-L489)
- [aml_service.py:491-512](file://app/compliance/aml_service.py#L491-L512)

**Section sources**
- [aml_service.py:18-100](file://app/compliance/aml_service.py#L18-L100)
- [aml_service.py:102-231](file://app/compliance/aml_service.py#L102-L231)
- [aml_service.py:233-313](file://app/compliance/aml_service.py#L233-L313)
- [aml_service.py:315-418](file://app/compliance/aml_service.py#L315-L418)
- [aml_service.py:420-489](file://app/compliance/aml_service.py#L420-L489)
- [aml_service.py:491-512](file://app/compliance/aml_service.py#L491-L512)

### Regulatory Reporting and SLA Management
- JurisdictionProfile defines retention years, supported report types, identifier schemes, and working-day SLA parameters.
- RegulatoryReport stores STR/SAR/CTR/LCTR/IWTR/TFR filings with structured payload and due dates computed from suspicion formed.
- create_regulatory_report builds reports with jurisdiction-aware calendars and SLA due dates.
- Wallet regulatory reporting helper generates STR reports identifying suspicious transactions within a period.

```mermaid
flowchart TD
S["Suspicion Formed"] --> J["Resolve JurisdictionProfile"]
J --> C["Compute Due Date (working days)"]
C --> R["Create RegulatoryReport (payload, amount, currency)"]
R --> F["File with FIU (goAML XML)"]
F --> D["Track SLA and Status"]
```

**Diagram sources**
- [aml_regulatory_models.py:54-79](file://app/compliance/aml_regulatory_models.py#L54-L79)
- [aml_regulatory_service.py:306-327](file://app/compliance/aml_regulatory_service.py#L306-L327)
- [regulatory_reporting.py:46-83](file://app/wallet/services/regulatory_reporting.py#L46-L83)

**Section sources**
- [aml_regulatory_models.py:54-79](file://app/compliance/aml_regulatory_models.py#L54-L79)
- [aml_regulatory_service.py:306-327](file://app/compliance/aml_regulatory_service.py#L306-L327)
- [regulatory_reporting.py:46-83](file://app/wallet/services/regulatory_reporting.py#L46-L83)

### KYC Status Tracking, Audit Trails, and Compliance Workflows
- ForensicAuditService logs attempts and completions for KYC submission, approval, rejection, and reversion.
- ComplianceLogger logs decisions tied to requirement keys and context.
- Notification signals emit events for submitted, approved, and rejected KYC records.
- ComplianceCaseService integrates KYC referrals into compliance workflows with priority and escalation reasons.

```mermaid
sequenceDiagram
participant User as "User"
participant Routes as "KYC Routes"
participant Audit as "ForensicAuditService"
participant Comp as "ComplianceLogger"
participant Signals as "Notification Signals"
User->>Routes : Submit KYC
Routes->>Audit : log_attempt(...)
Routes->>Comp : log_decision(operation="create")
Routes->>Signals : kyc_submitted
Routes->>Audit : log_completion(status="completed")
```

**Diagram sources**
- [services.py:29-131](file://app/kyc/services.py#L29-L131)
- [services.py:289-367](file://app/kyc/services.py#L289-L367)
- [services.py:369-421](file://app/kyc/services.py#L369-L421)
- [services.py:423-497](file://app/kyc/services.py#L423-L497)

**Section sources**
- [services.py:29-131](file://app/kyc/services.py#L29-L131)
- [services.py:289-367](file://app/kyc/services.py#L289-L367)
- [services.py:369-421](file://app/kyc/services.py#L369-L421)
- [services.py:423-497](file://app/kyc/services.py#L423-L497)
- [services.py:692-737](file://app/kyc/services.py#L692-L737)

## Dependency Analysis
- KYC routes depend on KYC services, NIRA verification, and KYC compliance tier engine.
- KYC services depend on KYC models, forensic audit, compliance logger, and notification signals.
- KYC compliance depends on configuration schema, profile models, and organisation KYB service for Tier 5.
- AML service depends on wallet transaction models and compliance regulatory service for reporting.
- Regulatory reporting depends on jurisdiction profiles and SLA computation.

```mermaid
graph LR
Routes["KYC Routes"] --> Services["KYC Services"]
Routes --> NIRA["NIRA Verification"]
Routes --> Compliance["KYC Compliance"]
Services --> Models["KYC Models"]
Services --> Audit["Forensic Audit"]
Services --> Signals["Notification Signals"]
Compliance --> Config["KYC Config Schema"]
Compliance --> Profile["Profile Models"]
Compliance --> KYB["Organisation KYB Service"]
AML["AML Service"] --> Wallet["Wallet Transaction Models"]
AML --> RegSvc["Regulatory Service"]
RegSvc --> RegModels["Regulatory Models"]
```

**Diagram sources**
- [routes.py:25-41](file://app/kyc/routes.py#L25-L41)
- [services.py:29-131](file://app/kyc/services.py#L29-L131)
- [kyc_compliance.py:233-376](file://app/auth/kyc_compliance.py#L233-L376)
- [aml_service.py:102-231](file://app/compliance/aml_service.py#L102-L231)
- [aml_regulatory_service.py:306-327](file://app/compliance/aml_regulatory_service.py#L306-L327)

**Section sources**
- [routes.py:25-41](file://app/kyc/routes.py#L25-L41)
- [services.py:29-131](file://app/kyc/services.py#L29-L131)
- [kyc_compliance.py:233-376](file://app/auth/kyc_compliance.py#L233-L376)
- [aml_service.py:102-231](file://app/compliance/aml_service.py#L102-L231)
- [aml_regulatory_service.py:306-327](file://app/compliance/aml_regulatory_service.py#L306-L327)

## Performance Considerations
- Request-scoped caching of KYC tier calculations avoids redundant database queries within a request.
- Cache invalidation after status-changing actions ensures dashboard consistency.
- Redis-backed selfie pairing uses short TTLs and single-use semantics to minimize state growth.
- AML transaction monitoring aggregates statistics efficiently and flags patterns without blocking normal flows.
- Regulatory SLA computation uses jurisdiction-aware calendars to avoid timezone errors.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- If NIRA verification fails format validation, inspect the returned format_error and ensure NIN length and pattern match.
- If watchlist recommends block_and_investigate, redirect the user and log the event for compliance review.
- If selfie pairing is unavailable (Redis down), fall back to in-browser camera or file-picker upload.
- If KYC approval fails to backfill profile facts, check nested transaction rollback behavior and ensure profile is not already verified.
- If AML screening blocks a user, verify recent screening date and risk level; consider rescreening or manual review.
- If regulatory report SLA is missed, confirm jurisdiction profile timezone and working calendar configuration.

**Section sources**
- [nira_verification.py:14-136](file://app/kyc/nira_verification.py#L14-L136)
- [selfie_pair.py:134-229](file://app/kyc/selfie_pair.py#L134-L229)
- [services.py:160-286](file://app/kyc/services.py#L160-L286)
- [aml_service.py:516-547](file://app/compliance/aml_service.py#L516-L547)
- [aml_regulatory_service.py:306-327](file://app/compliance/aml_regulatory_service.py#L306-L327)

## Conclusion
The KYC and compliance system provides a robust, configurable framework for identity verification tiers, document processing, selfie pairing, address verification, NIRA integration, AML screening, transaction monitoring, and regulatory reporting. It enforces limits, maintains audit trails, and integrates with external services while preserving data privacy and retention policies. The canonical tier authority and consolidated KYC scope ensure consistent enforcement across the platform.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Practical Examples
- Submitting National ID:
  - Validate NIN format.
  - Run watchlist check.
  - Optionally write canonical identity facts.
  - Create KycRecord with status determined by auto-verify/manual review.
  - Generate NIRA report.
- Verifying Address:
  - Accept document URL and address fields.
  - Submit via KycService with record_type "address_verification".
- Enforcing Limits:
  - Use check_transaction_allowed to enforce per-tier transaction, daily, and monthly limits.
  - Flag for AML review and report to FIA when thresholds are exceeded.

**Section sources**
- [routes.py:593-790](file://app/kyc/routes.py#L593-L790)
- [routes.py:418-457](file://app/kyc/routes.py#L418-L457)
- [kyc_compliance.py:635-676](file://app/auth/kyc_compliance.py#L635-L676)

### Data Privacy and Retention Policies
- KYC records store masked ID numbers and retain raw responses for audit.
- Selfie pairing tokens are signed and short-lived; Redis state is bound to the owner’s user id.
- Regulatory reports include retention_years from jurisdiction profiles and SLA due dates.
- AML screening results and transaction monitors persist for analysis and reporting.

**Section sources**
- [models.py:11-163](file://app/kyc/models.py#L11-L163)
- [selfie_pair.py:85-115](file://app/kyc/selfie_pair.py#L85-L115)
- [aml_regulatory_models.py:54-79](file://app/compliance/aml_regulatory_models.py#L54-L79)

### Integration Points
- External verification: NIRA API integration placeholder with auto-verify toggle.
- Internal engines: KYC tier engine, AML screening, regulatory reporting.
- Media storage: MediaService used for selfie pairing uploads.
- Notifications: Signals emitted for KYC lifecycle events.

**Section sources**
- [nira_verification.py:103-136](file://app/kyc/nira_verification.py#L103-L136)
- [selfie_pair.py:248-302](file://app/kyc/selfie_pair.py#L248-L302)
- [services.py:94-120](file://app/kyc/services.py#L94-L120)

### Regulatory Reporting Obligations
- STR/SAR/CTR/LCTR/IWTR/TFR filings supported with goAML-style serialization.
- SLA due dates computed from suspicion formed using jurisdiction working calendars.
- Wallet regulatory reporting helper identifies suspicious transactions and generates STR reports.

**Section sources**
- [aml_regulatory_models.py:54-79](file://app/compliance/aml_regulatory_models.py#L54-L79)
- [aml_regulatory_service.py:306-327](file://app/compliance/aml_regulatory_service.py#L306-L327)
- [regulatory_reporting.py:46-83](file://app/wallet/services/regulatory_reporting.py#L46-L83)
- [AML_COMPLIANCE_GUIDE.md:207-259](file://Readme's/AML_COMPLIANCE_GUIDE.md#L207-L259)