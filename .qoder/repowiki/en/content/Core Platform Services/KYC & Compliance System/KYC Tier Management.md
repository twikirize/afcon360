# KYC Tier Management

<cite>
**Referenced Files in This Document**
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [kyc_config_schema.py](file://app/kyc_config_schema.py)
- [models.py](file://app/kyc/models.py)
- [services.py](file://app/kyc/services.py)
- [routes.py](file://app/kyc/routes.py)
- [nira_verification.py](file://app/kyc/nira_verification.py)
- [upgrade_routes.py](file://app/kyc/upgrade_routes.py)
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
This document explains the KYC tier management system that enforces a six-tier verification hierarchy from TIER_0_UNREGISTERED to TIER_5_CORPORATE. It describes each tier’s requirements, capabilities, and transaction limits; the tier progression logic including automatic upgrades and manual review; the scope aggregation system combining document verification, selfie capture, address validation, and NIRA integration; enforcement in business operations; limit checking; compliance reporting; and the relationship between individual and organizational KYC tiers.

## Project Structure
The KYC tier system spans configuration, identity evaluation, evidence storage, service orchestration, routes, and external integrations:

```mermaid
graph TB
A["Configuration<br/>kyc_config_schema.py"] --> B["Tier Engine<br/>auth/kyc_compliance.py"]
B --> C["KYC Records<br/>kyc/models.py"]
B --> D["KYC Services<br/>kyc/services.py"]
B --> E["NIRA Integration<br/>kyc/nira_verification.py"]
F["Routes & UI<br/>kyc/routes.py"] --> B
F --> D
F --> E
G["Upgrade Routes<br/>kyc/upgrade_routes.py"] --> B
G --> D
```

**Diagram sources**
- [kyc_config_schema.py:29-106](file://app/kyc_config_schema.py#L29-L106)
- [kyc_compliance.py:109-146](file://app/auth/kyc_compliance.py#L109-L146)
- [models.py:11-89](file://app/kyc/models.py#L11-L89)
- [services.py:29-130](file://app/kyc/services.py#L29-L130)
- [routes.py:111-161](file://app/kyc/routes.py#L111-L161)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)
- [upgrade_routes.py:33-64](file://app/kyc/upgrade_routes.py#L33-L64)

**Section sources**
- [kyc_config_schema.py:29-106](file://app/kyc_config_schema.py#L29-L106)
- [kyc_compliance.py:109-146](file://app/auth/kyc_compliance.py#L109-L146)
- [models.py:11-89](file://app/kyc/models.py#L11-L89)
- [services.py:29-130](file://app/kyc/services.py#L29-L130)
- [routes.py:111-161](file://app/kyc/routes.py#L111-L161)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)
- [upgrade_routes.py:33-64](file://app/kyc/upgrade_routes.py#L33-L64)

## Core Components
- Tier constants and live requirement definitions define the six tiers and their required documents, screening flags, and limits.
- The tier engine computes the effective tier per user by aggregating verified KYC records, profile state, phone verification, and organization KYB status.
- KYC records store evidence, scope flags, risk scores, and compliance linkage.
- Services implement submission, approval, rejection, reversion, cache invalidation, and compliance referral.
- Routes expose dashboards, upgrade flows, address verification, and NIRA submission.
- NIRA integration validates format, supports auto-verify toggles, watchlist checks, and report generation.

Key responsibilities:
- Configuration: default tier requirements, thresholds, and owner-configurable toggles.
- Evaluation: calculate_kyc_tier, _aggregate_kyc_scope, get_user_limits, check_transaction_allowed.
- Evidence: KycRecord fields for identity, biometric, address, tax, financial, and compliance metadata.
- Orchestration: KycService methods for lifecycle and audit logging.
- Integration: NIRA format validation, watchlist, auto-verify, reports.

**Section sources**
- [kyc_config_schema.py:29-106](file://app/kyc_config_schema.py#L29-L106)
- [kyc_compliance.py:109-146](file://app/auth/kyc_compliance.py#L109-L146)
- [kyc_compliance.py:233-376](file://app/auth/kyc_compliance.py#L233-L376)
- [kyc_compliance.py:410-486](file://app/auth/kyc_compliance.py#L410-L486)
- [kyc_compliance.py:489-676](file://app/auth/kyc_compliance.py#L489-L676)
- [models.py:11-163](file://app/kyc/models.py#L11-L163)
- [services.py:29-130](file://app/kyc/services.py#L29-L130)
- [routes.py:111-161](file://app/kyc/routes.py#L111-L161)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)

## Architecture Overview
The system is composed of layered components:

```mermaid
classDiagram
class KycConfig {
+DEFAULT_TIER_REQUIREMENTS
+get_tier_requirements()
+is_requirement_enabled(req)
}
class TierEngine {
+calculate_kyc_tier(user_id)
+_aggregate_kyc_scope(user_id)
+get_user_limits(user_id)
+check_transaction_allowed(user_id, amount)
+require_kyc_tier(min_tier)
}
class KycRecord {
+user_id
+record_type
+id_type
+document_url
+selfie_url
+address_*
+country
+status
+scope
+risk_score
+compliance_*
}
class KycService {
+submit_kyc(...)
+approve_kyc(record_id, reviewer_id, kyc_level)
+reject_kyc(record_id, reviewer_id, reason)
+revert_kyc(record_id, reviewer_id, reason)
+refer_to_compliance(record_id, referred_by, reason)
}
class NiraIntegration {
+validate_nin_format(nin)
+verify_national_id(id_number, surname, given_names, dob)
+check_id_against_watchlist(id_number)
+generate_nira_report(user_id, data)
}
class Routes {
+index()
+upgrade()
+verify_address()
+verify_national_id_page()
+submit_national_id()
}
KycConfig <.. TierEngine : "provides defaults and toggles"
TierEngine --> KycRecord : "reads verified records and scope"
TierEngine --> KycService : "uses for lifecycle actions"
Routes --> TierEngine : "computes tier and limits"
Routes --> KycService : "submits/approves/rejects"
Routes --> NiraIntegration : "validates and integrates"
KycService --> KycRecord : "persists and updates"
```

**Diagram sources**
- [kyc_config_schema.py:29-106](file://app/kyc_config_schema.py#L29-L106)
- [kyc_compliance.py:233-376](file://app/auth/kyc_compliance.py#L233-L376)
- [kyc_compliance.py:410-486](file://app/auth/kyc_compliance.py#L410-L486)
- [kyc_compliance.py:489-676](file://app/auth/kyc_compliance.py#L489-L676)
- [models.py:11-163](file://app/kyc/models.py#L11-L163)
- [services.py:29-130](file://app/kyc/services.py#L29-L130)
- [routes.py:111-161](file://app/kyc/routes.py#L111-L161)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)

## Detailed Component Analysis

### Six-Tier Hierarchy and Limits
Tiers are defined with names, descriptions, required documents, screening flags, and monetary limits. Limits are exposed via proxies for daily, monthly, and per-transaction caps.

- TIER_0_UNREGISTERED: No transactions permitted.
- TIER_1_BASIC: Phone verified and full name; limited UGX daily/monthly/transaction caps.
- TIER_2_STANDARD: National ID and selfie; higher caps; AML required.
- TIER_3_ENHANCED: Proof of address; TIN optional for individuals; PEP screening enabled.
- TIER_4_PREMIUM: Income source and bank reference; sanctions screening enabled.
- TIER_5_CORPORATE: Organization KYB steps (registration, tax, license, UBO); custom or unlimited limits.

Limits are read through DAILY_LIMITS, MONTHLY_LIMITS, TRANSACTION_LIMITS, which map tier numbers to values from the current configuration.

Practical examples:
- A user at TIER_1 can transact up to the configured per-transaction cap and within daily/monthly usage.
- A user at TIER_2 gains access to standard limits and AML-required activities.
- A user at TIER_5 relies on organization KYB completion; limits may be custom or unrestricted depending on configuration.

**Section sources**
- [kyc_config_schema.py:29-106](file://app/kyc_config_schema.py#L29-L106)
- [kyc_compliance.py:109-146](file://app/auth/kyc_compliance.py#L109-L146)
- [kyc_compliance.py:489-496](file://app/auth/kyc_compliance.py#L489-L496)

### Scope Aggregation System
Scope aggregation combines all verified KYC records into a normalized set of flags used by tier evaluation:

- national_id: Any verified National ID record (including NIRA provider-verified).
- biometric: Any record carrying a selfie URL.
- address: Explicit proof-of-address record OR auto-satisfied when a verified National ID exists (Uganda NIN carries registered address).
- tax/financial: Separate uploads for TIN/income/bank reference; not auto-satisfied by National ID.

The aggregator excludes expired documents and only considers records with approved/verified status.

```mermaid
flowchart TD
Start(["Start aggregation"]) --> LoadRecords["Load all KYC records for user"]
LoadRecords --> FilterVerified{"Status verified/approved?"}
FilterVerified --> |No| Skip["Skip record"]
FilterVerified --> |Yes| CheckExpiry{"Expired?"}
CheckExpiry --> |Yes| Skip
CheckExpiry --> |No| Classify["Classify record type"]
Classify --> NationalID{"National ID or NIRA?"}
NationalID --> |Yes| SetNational["Set national_id=True"]
NationalID --> |No| NextCheck["Next check"]
NextCheck --> Selfie{"Has selfie_url?"}
Selfie --> |Yes| SetBiometric["Set biometric=True"]
Selfie --> |No| AddressDoc{"Address doc with document_url?"}
AddressDoc --> |Yes| SetAddress["Set address=True"]
AddressDoc --> |No| Financial{"Income/Bank ref with document_url?"}
Financial --> |Yes| SetFinancial["Set financial=True"]
Financial --> |No| End(["End"])
SetNational --> AutoAddress["Auto-set address=True if national_id"]
SetBiometric --> End
SetAddress --> End
SetFinancial --> End
AutoAddress --> End
```

**Diagram sources**
- [kyc_compliance.py:410-486](file://app/auth/kyc_compliance.py#L410-L486)

**Section sources**
- [kyc_compliance.py:410-486](file://app/auth/kyc_compliance.py#L410-L486)

### Tier Progression Logic and Automatic Upgrades
Tier calculation evaluates the user’s effective tier based on:

- Phone verification determines TIER_1_BASIC eligibility.
- Verified KYC records’ aggregated scope determine TIER_2 to TIER_4.
- Organization KYB step completion determines TIER_5.
- Fulfillment percentage reflects achieved tier progress.
- Request-scoped memoization avoids redundant DB queries within a single request.

Automatic upgrades occur when:
- A submitted National ID passes format and watchlist checks and auto-verify is enabled, resulting in an immediate “verified” record.
- An approved record changes the aggregated scope, causing the next tier to become achievable without further action.

Manual review processes:
- If auto-verify is disabled or watchlist flags require investigation, records enter manual_review/pending states.
- Compliance referral creates cases and links KYC records to compliance workflows.

```mermaid
sequenceDiagram
participant User as "User"
participant Routes as "KYC Routes"
participant NIRA as "NIRA Integration"
participant Service as "KycService"
participant DB as "Database"
participant Tier as "Tier Engine"
User->>Routes : Submit National ID
Routes->>NIRA : validate_nin_format + verify_national_id
NIRA-->>Routes : result (auto_verified/manual_review)
alt Auto-verify enabled and valid
Routes->>DB : Create KycRecord(status=verified)
Routes->>Service : submit_kyc(...), approve flow
Service->>DB : Persist record, backfill profile
Service->>Tier : Invalidate cache and sync snapshot
Tier-->>User : Effective tier updated automatically
else Manual review required
Routes->>DB : Create KycRecord(status=pending/manual_review)
Routes->>Service : submit_kyc(...)
Service->>DB : Persist record
Tier-->>User : Tier remains lower until approval
end
```

**Diagram sources**
- [routes.py:593-790](file://app/kyc/routes.py#L593-L790)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)
- [services.py:29-130](file://app/kyc/services.py#L29-L130)
- [kyc_compliance.py:233-376](file://app/auth/kyc_compliance.py#L233-L376)

**Section sources**
- [kyc_compliance.py:233-376](file://app/auth/kyc_compliance.py#L233-L376)
- [routes.py:593-790](file://app/kyc/routes.py#L593-L790)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)
- [services.py:29-130](file://app/kyc/services.py#L29-L130)

### Enforcement in Business Operations
Enforcement is implemented via decorators and transaction checks:

- require_kyc_tier(min_tier): Blocks access to protected routes if the user’s effective tier is below the minimum, logs security events, and redirects to the KYC upgrade page.
- require_kyc_tier_for_amount(amount_param): Validates per-transaction amounts against tier limits and logs violations.
- check_transaction_allowed(user_identifier, amount): Enforces per-transaction, daily, and monthly limits; triggers AML/FIA reporting thresholds.

Limit calculations use account jurisdiction timezones to compute daily and monthly totals from completed transactions. Fail-closed behavior ensures regulatory safety when usage calculation fails.

```mermaid
flowchart TD
Start(["Transaction attempt"]) --> GetTier["Calculate effective tier"]
GetTier --> PerTx{"Per-transaction limit exceeded?"}
PerTx --> |Yes| Block["Block and log violation"]
PerTx --> |No| DailyMonthly["Compute daily/monthly usage"]
DailyMonthly --> DailyExceeded{"Daily remaining exceeded?"}
DailyExceeded --> |Yes| Block
DailyExceeded --> MonthlyExceeded{"Monthly remaining exceeded?"}
MonthlyExceeded --> |Yes| Block
MonthlyExceeded --> Thresholds{"Amount >= AML/FIA thresholds?"}
Thresholds --> |Yes| Report["Flag/report AML/FIA"]
Thresholds --> |No| Allow["Allow transaction"]
Block --> End(["End"])
Report --> End
Allow --> End
```

**Diagram sources**
- [kyc_compliance.py:635-676](file://app/auth/kyc_compliance.py#L635-L676)
- [kyc_compliance.py:682-753](file://app/auth/kyc_compliance.py#L682-L753)

**Section sources**
- [kyc_compliance.py:635-676](file://app/auth/kyc_compliance.py#L635-L676)
- [kyc_compliance.py:682-753](file://app/auth/kyc_compliance.py#L682-L753)

### Individual vs Organizational KYC Tiers
Individual tiers rely on personal KYC evidence and profile state. Corporate tier (TIER_5) depends on organization KYB completion for active memberships:

- Individual: Phone, National ID, selfie, proof of address, TIN (optional), income source, bank reference.
- Corporate: Organization registration, tax/TIN verification, trading license, directors list, beneficial owners.

The tier engine maps corporate requirements to KYB step keys and aggregates across all active organizations the user belongs to.

**Section sources**
- [kyc_compliance.py:206-230](file://app/auth/kyc_compliance.py#L206-L230)
- [kyc_compliance.py:340-358](file://app/auth/kyc_compliance.py#L340-L358)
- [kyc_config_schema.py:91-106](file://app/kyc_config_schema.py#L91-L106)

### KYC Record Model and Compliance Fields
KycRecord stores comprehensive evidence and compliance metadata:

- Identity fields: id_type, id_number, id_number_masked, document_url, selfie_url.
- Address fields: address_line1/2, city, state, postal_code, country.
- Workflow fields: status, provider, checked_by, verified_at, rejection_reason.
- Compliance fields: verification_id, reference_code, compliance_case_id, compliance_status, compliance_notes, referred_to_compliance, referred_at, referred_by.
- Risk fields: verification_score, risk_score, enhanced_risk_score, risk_factors, aml_screened, pep_screened, sanctions_screened.
- Expiry tracking: expiry_date, is_expiring_soon(days).

The model also provides get_kyc_tier_requirements mapping record types to tier requirements.

**Section sources**
- [models.py:11-163](file://app/kyc/models.py#L11-L163)

### KYC Services: Submission, Approval, Rejection, Reversion, Referral
KycService orchestrates KYC lifecycle operations:

- submit_kyc: Creates records, masks sensitive IDs, emits signals, logs compliance decisions, and invalidates caches.
- approve_kyc: Sets status to approved, backfills canonical profile facts, updates profile verification status, syncs legacy kyc_level snapshot, emits notifications, and logs completion.
- reject_kyc: Sets status to rejected, updates profile, syncs snapshot, emits notifications, and logs decision.
- revert_kyc: Reverts approved records to rejected due to errors or invalid documents, updates profile, and logs reversion.
- refer_to_compliance: Creates compliance case, updates KYC record linkage, and logs audit action.

These methods ensure consistent audit trails, notification dispatch, and cache invalidation after status changes.

**Section sources**
- [services.py:29-130](file://app/kyc/services.py#L29-L130)
- [services.py:288-367](file://app/kyc/services.py#L288-L367)
- [services.py:369-421](file://app/kyc/services.py#L369-L421)
- [services.py:423-497](file://app/kyc/services.py#L423-L497)
- [services.py:691-737](file://app/kyc/services.py#L691-L737)

### NIRA Integration: Validation, Watchlist, Reports
NIRA integration provides:

- validate_nin_format: Checks length and pattern for Ugandan NIN.
- verify_national_id: Performs format validation, logs attempts, supports auto-verify toggle, returns structured result with masked ID and verification ID.
- check_id_against_watchlist: Computes risk score and recommended action based on patterns.
- generate_nira_report: Produces compliance report with timestamps and status.

The submission route uses these functions to gate submissions, persist records, and generate reports.

**Section sources**
- [nira_verification.py:14-46](file://app/kyc/nira_verification.py#L14-L46)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)
- [nira_verification.py:139-193](file://app/kyc/nira_verification.py#L139-L193)
- [nira_verification.py:196-226](file://app/kyc/nira_verification.py#L196-L226)
- [routes.py:593-790](file://app/kyc/routes.py#L593-L790)

### Upgrade Flows and Restriction Handling
Upgrade routes and pages show available tiers, missing requirements, and direct links to forms where users complete outstanding items. The upgrade endpoint validates target tier eligibility and creates verification requests.

Restriction handling includes:
- Redirecting users to KYC upgrade when they lack required tier.
- Blocking transactions exceeding per-transaction, daily, or monthly limits.
- Logging security events for blocked access and limit violations.
- Providing actionable requirement cards linking to dedicated forms (phone verification, profile edit, national ID upload, proof of address, generic upload).

**Section sources**
- [routes.py:346-416](file://app/kyc/routes.py#L346-L416)
- [routes.py:111-161](file://app/kyc/routes.py#L111-L161)
- [upgrade_routes.py:33-64](file://app/kyc/upgrade_routes.py#L33-L64)
- [upgrade_routes.py:136-173](file://app/kyc/upgrade_routes.py#L136-L173)

## Dependency Analysis
The KYC tier system depends on configuration, identity models, profile services, wallet transaction models, and compliance modules:

```mermaid
graph TB
Config["kyc_config_schema.py"] --> Engine["auth/kyc_compliance.py"]
Engine --> Records["kyc/models.py"]
Engine --> Services["kyc/services.py"]
Engine --> Wallet["wallet/models/transaction.py"]
Engine --> Profile["profile/models.py"]
Routes["kyc/routes.py"] --> Engine
Routes --> Services
Routes --> NIRA["kyc/nira_verification.py"]
Upgrade["kyc/upgrade_routes.py"] --> Engine
Upgrade --> Services
```

**Diagram sources**
- [kyc_config_schema.py:29-106](file://app/kyc_config_schema.py#L29-L106)
- [kyc_compliance.py:233-376](file://app/auth/kyc_compliance.py#L233-L376)
- [models.py:11-163](file://app/kyc/models.py#L11-L163)
- [services.py:29-130](file://app/kyc/services.py#L29-L130)
- [routes.py:111-161](file://app/kyc/routes.py#L111-L161)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)
- [upgrade_routes.py:33-64](file://app/kyc/upgrade_routes.py#L33-L64)

**Section sources**
- [kyc_config_schema.py:29-106](file://app/kyc_config_schema.py#L29-L106)
- [kyc_compliance.py:233-376](file://app/auth/kyc_compliance.py#L233-L376)
- [models.py:11-163](file://app/kyc/models.py#L11-L163)
- [services.py:29-130](file://app/kyc/services.py#L29-L130)
- [routes.py:111-161](file://app/kyc/routes.py#L111-L161)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)
- [upgrade_routes.py:33-64](file://app/kyc/upgrade_routes.py#L33-L64)

## Performance Considerations
- Request-scoped memoization of calculate_kyc_tier reduces repeated DB queries within a single request.
- Cache invalidation after status-changing actions ensures dashboard and API responses reflect latest KYC context.
- Legacy kyc_level snapshot synchronization keeps reporting columns truthful without making them authoritative.
- Fail-closed behavior in limit calculations prevents accidental widening of regulated limits when usage computation fails.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:

- National ID submission blocked due to duplicate pending/verified record:
  - Ensure no existing record with status pending/manual_review/under_review/verified/approved exists for the same user and record type.
  - Review server-side re-submission guard and redirect to the form.

- Auto-verify not triggering:
  - Confirm kyc_nira_auto_verify setting is enabled in KYC settings.
  - Validate NIN format and watchlist results.

- Tier not advancing after approved document:
  - Verify aggregated scope includes required flags (national_id, biometric, address, financial).
  - Ensure record status is verified/approved and not expired.
  - Check owner-configured requirement toggles (e.g., kyc_require_tin).

- Transaction blocked unexpectedly:
  - Inspect per-transaction, daily, and monthly limits and usage totals.
  - Check jurisdiction timezone resolution and transaction calendar bounds.
  - Review AML/FIA threshold flags and compliance referrals.

**Section sources**
- [routes.py:684-790](file://app/kyc/routes.py#L684-L790)
- [nira_verification.py:106-136](file://app/kyc/nira_verification.py#L106-L136)
- [kyc_compliance.py:410-486](file://app/auth/kyc_compliance.py#L410-L486)
- [kyc_compliance.py:553-633](file://app/auth/kyc_compliance.py#L553-L633)
- [kyc_compliance.py:635-676](file://app/auth/kyc_compliance.py#L635-L676)

## Conclusion
The KYC tier management system provides a robust, configurable, and compliant framework for verifying individuals and organizations across six tiers. It enforces transaction limits, supports automatic and manual upgrades, aggregates multi-source evidence into a unified scope, and integrates with NIRA for identity validation. Enforcement decorators and fail-closed limit checks ensure regulatory safety, while compliance logging and referral mechanisms support auditability and oversight.

[No sources needed since this section summarizes without analyzing specific files]