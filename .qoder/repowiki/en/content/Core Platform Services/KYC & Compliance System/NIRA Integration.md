# NIRA Integration

<cite>
**Referenced Files in This Document**
- [nira_verification.py](file://app/kyc/nira_verification.py)
- [routes.py](file://app/kyc/routes.py)
- [models.py](file://app/kyc/models.py)
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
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
This document describes the National Identification Registration Authority (NIRA) integration for Uganda within the application’s KYC flow. It covers national ID verification, name and date-of-birth handling, watchlist screening, request/response formats, error handling, audit logging, and compliance reporting. The current implementation validates the Ugandan National Identification Number format, gates submissions through a manual review or auto-verify policy, records a masked identifier, performs a placeholder watchlist check, persists a KYC record, and generates an audit-backed compliance report. Real NIRA API calls, PEP/sanctions provider integrations, retry queues, and fallbacks are marked as placeholders to be implemented in production.

## Project Structure
The NIRA integration is centered around the KYC module:
- Verification logic and watchlist helper live in `app/kyc/nira_verification.py`.
- The HTTP route that orchestrates validation, watchlist checks, canonical identity writes, persistence, and reporting lives in `app/kyc/routes.py`.
- KYC data model and tier mapping live in `app/kyc/models.py`.
- Compliance gate functions for PEP and sanctions screening live in `app/auth/kyc_compliance.py`.
- Audit logging used by NIRA flows uses `app/audit/comprehensive_audit.py`.

```mermaid
graph TB
Client["Client Browser"] --> Route["KYC National ID Route<br/>app/kyc/routes.py"]
Route --> Validator["NIRA Format Validator<br/>app/kyc/nira_verification.py"]
Route --> Watchlist["Watchlist Helper<br/>app/kyc/nira_verification.py"]
Route --> Model["KycRecord Model<br/>app/kyc/models.py"]
Route --> Report["NIRA Report Generator<br/>app/kyc/nira_verification.py"]
Route --> Audit["Audit Service<br/>app/audit/comprehensive_audit.py"]
Route --> Compliance["PEP/Sanctions Gates<br/>app/auth/kyc_compliance.py"]
```

**Diagram sources**
- [routes.py:699-784](file://app/kyc/routes.py#L699-L784)
- [nira_verification.py:14-136](file://app/kyc/nira_verification.py#L14-L136)
- [nira_verification.py:139-193](file://app/kyc/nira_verification.py#L139-L193)
- [models.py:11-83](file://app/kyc/models.py#L11-L83)
- [kyc_compliance.py:859-901](file://app/auth/kyc_compliance.py#L859-L901)

**Section sources**
- [nira_verification.py:1-254](file://app/kyc/nira_verification.py#L1-L254)
- [routes.py:650-849](file://app/kyc/routes.py#L650-L849)
- [models.py:1-163](file://app/kyc/models.py#L1-L163)
- [kyc_compliance.py:850-1000](file://app/auth/kyc_compliance.py#L850-L1000)

## Core Components
- NIRA format validator: Validates the 14-character Ugandan NIN pattern and logs unusual citizenship codes.
- NIRA verification orchestrator: Performs format validation, audits attempts, applies auto-verify policy, returns masked identifiers, and sets manual review status when required.
- Watchlist checker: Placeholder pattern-based risk scoring and recommended action.
- KYC route: Validates inputs, prevents duplicate submissions, runs NIRA verification and watchlist checks, writes canonical identity fields if needed, persists a KycRecord, and generates a compliance report.
- KYC model: Stores unmasked and masked IDs, status, reference code, risk score, scope, raw response, and compliance flags.
- Compliance gates: Placeholder PEP and sanctions screening functions returning NOT_SCREENED until providers are integrated.

**Section sources**
- [nira_verification.py:14-136](file://app/kyc/nira_verification.py#L14-L136)
- [nira_verification.py:139-193](file://app/kyc/nira_verification.py#L139-L193)
- [routes.py:699-784](file://app/kyc/routes.py#L699-L784)
- [models.py:11-83](file://app/kyc/models.py#L11-L83)
- [kyc_compliance.py:859-901](file://app/auth/kyc_compliance.py#L859-L901)

## Architecture Overview
The end-to-end flow for submitting a National ID verification is:
1. The client submits the National ID number, full name, and optional date of birth.
2. The route validates presence and re-submission guards.
3. The NIRA format validator checks the NIN structure.
4. The NIRA verification function audits the attempt, applies auto-verify policy, and returns a result with a masked ID and status.
5. The watchlist helper computes a risk score and recommended action; high-risk actions block submission.
6. Canonical identity fields may be written if missing.
7. A KycRecord is persisted with masked ID, reference code, risk score, scope, and raw response.
8. A NIRA compliance report is generated and logged.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "KYC Route<br/>routes.py"
participant NIRA as "NIRA Verifier<br/>nira_verification.py"
participant WL as "Watchlist Helper<br/>nira_verification.py"
participant DB as "KycRecord<br/>models.py"
participant Audit as "Audit Service<br/>comprehensive_audit.py"
Client->>Route : POST verify national_id
Route->>Route : Validate inputs and guard duplicates
Route->>NIRA : verify_national_id(id_number, surname, given_names, dob)
NIRA->>Audit : Log verification attempt
NIRA-->>Route : Result {verified, manual_review_required, id_number_masked, ...}
Route->>WL : check_id_against_watchlist(id_number)
WL-->>Route : {risk_score, recommended_action, ...}
alt recommended_action == block_and_investigate
Route-->>Client : Redirect with error
else continue
Route->>DB : Persist KycRecord with masked ID, reference_code, risk_score, scope, raw_response
Route->>NIRA : generate_nira_report(user_id, verification_data)
NIRA->>Audit : Log report generation
Route-->>Client : Redirect to upgrade page
end
```

**Diagram sources**
- [routes.py:699-784](file://app/kyc/routes.py#L699-L784)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)
- [nira_verification.py:139-193](file://app/kyc/nira_verification.py#L139-L193)
- [models.py:11-83](file://app/kyc/models.py#L11-L83)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)

## Detailed Component Analysis

### NIRA Format Validation
- Input: NIN string.
- Rules:
  - Length must be 14 characters.
  - Pattern: two uppercase letters, ten digits, two alphanumeric check characters.
  - Citizenship prefix warning for uncommon codes.
- Output: Boolean validity and error message.

```mermaid
flowchart TD
Start(["validate_nin_format(nin)"]) --> CheckEmpty{"NIN empty?"}
CheckEmpty --> |Yes| ReturnInvalid["Return False + 'NIN cannot be empty'"]
CheckEmpty --> |No| Normalize["Uppercase and strip"]
Normalize --> LengthCheck{"Length == 14?"}
LengthCheck --> |No| ReturnInvalid2["Return False + length error"]
LengthCheck --> |Yes| PatternCheck{"Matches AA1234567890AB?"}
PatternCheck --> |No| ReturnInvalid3["Return False + format error"]
PatternCheck --> |Yes| CitizenshipCheck{"Unusual citizenship code?"}
CitizenshipCheck --> |Yes| Warn["Log warning"]
CitizenshipCheck --> |No| Pass["Return True + 'Valid NIN format'"]
Warn --> Pass
```

**Diagram sources**
- [nira_verification.py:14-45](file://app/kyc/nira_verification.py#L14-L45)

**Section sources**
- [nira_verification.py:14-45](file://app/kyc/nira_verification.py#L14-L45)

### NIRA Verification Orchestrator
- Responsibilities:
  - Validate NIN format.
  - Audit verification attempts with masked ID.
  - Apply auto-verify policy via KYC settings.
  - Return structured result including masked ID, names_match placeholder, verification_id, timestamp, and notes.
- Auto-verify behavior:
  - When enabled, valid-format NINs are auto-verified without external API call.
- Manual review behavior:
  - Default path requires manual review when auto-verify is disabled.

```mermaid
flowchart TD
Entry(["verify_national_id(...)"]) --> Validate["validate_nin_format(...)"]
Validate --> Valid{"Format valid?"}
Valid --> |No| ReturnInvalid["Return invalid result with masked ID"]
Valid --> |Yes| Audit["AuditService.security('nira_verification_attempt')"]
Audit --> Policy{"Auto-verify enabled?"}
Policy --> |Yes| AutoVerify["Return verified=True, auto_verified=True"]
Policy --> |No| ManualReview["Return manual_review_required=True"]
```

**Diagram sources**
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)

**Section sources**
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)

### Watchlist Screening
- Current implementation:
  - Placeholder pattern-based risk scoring using NIN prefixes and suffixes.
  - Returns on_watchlist flag, watchlist_type, risk_score, match_reason, and recommended_action.
- Recommended actions:
  - block_and_investigate: Blocks submission at the route level.
  - enhanced_monitoring, standard_monitoring, no_action: Lower thresholds.

```mermaid
flowchart TD
Start(["check_id_against_watchlist(id_number)"]) --> Init["Initialize risk_score=0, on_watchlist=False"]
Init --> PrefixScan["Scan suspicious prefixes"]
PrefixScan --> SuffixScan["Check last two digits for patterns"]
SuffixScan --> Threshold{"risk_score >= 50?"}
Threshold --> |Yes| Block["recommended_action = 'block_and_investigate'"]
Threshold --> |No| NextThreshold{">= 30?"}
NextThreshold --> |Yes| Enhanced["recommended_action = 'enhanced_monitoring'"]
NextThreshold --> |No| NextThreshold2{">= 10?"}
NextThreshold2 --> |Yes| Standard["recommended_action = 'standard_monitoring'"]
NextThreshold2 --> |No| NoAction["recommended_action = 'no_action'"]
Block --> Return["Return watchlist result"]
Enhanced --> Return
Standard --> Return
NoAction --> Return
```

**Diagram sources**
- [nira_verification.py:139-193](file://app/kyc/nira_verification.py#L139-L193)

**Section sources**
- [nira_verification.py:139-193](file://app/kyc/nira_verification.py#L139-L193)

### KYC Route Orchestration
- Input validation:
  - Ensures National ID number is present.
  - Parses and validates date of birth when required.
  - Prevents duplicate submissions for users with existing pending or reviewed records.
- Processing steps:
  - Calls NIRA verification and watchlist checks.
  - Writes canonical identity fields if missing or requested.
  - Persists KycRecord with masked ID, reference code, risk score, scope, and raw response.
  - Generates NIRA compliance report and logs it.
  - Redirects user based on auto-verify or manual review outcome.

```mermaid
flowchart TD
Entry(["POST /verify_national_id_page"]) --> ValidatePresence["Validate id_number and DOB"]
ValidatePresence --> GuardDuplicates["Guard against duplicate submissions"]
GuardDuplicates --> RunNIRA["Call verify_national_id(...)"]
RunNIRA --> FormatOK{"is_valid_format?"}
FormatOK --> |No| ErrorRedirect["Flash error and redirect"]
FormatOK --> |Yes| RunWatchlist["Call check_id_against_watchlist(...)"]
RunWatchlist --> BlockCheck{"recommended_action == block_and_investigate?"}
BlockCheck --> |Yes| ErrorRedirect
BlockCheck --> |No| WriteCanonical["Write canonical identity if needed"]
WriteCanonical --> Persist["Persist KycRecord"]
Persist --> GenerateReport["Generate NIRA report"]
GenerateReport --> Commit["Commit transaction"]
Commit --> Redirect["Redirect to upgrade page"]
```

**Diagram sources**
- [routes.py:699-784](file://app/kyc/routes.py#L699-L784)

**Section sources**
- [routes.py:699-784](file://app/kyc/routes.py#L699-L784)

### Data Model and Persistence
- KycRecord stores:
  - Unmasked and masked ID numbers.
  - Record type and document type.
  - Status, provider, checked_by, verified_at, rejection_reason.
  - Reference code for external references like NIRA IDs.
  - Risk score, scope JSON, raw_response JSON.
  - Compliance flags and relationships.
- Tier mapping:
  - NIRA verification maps to Tier 2 requirements.

```mermaid
classDiagram
class KycRecord {
+BigInteger user_id
+String record_type
+String document_type
+String id_type
+String id_number
+String id_number_masked
+String status
+String provider
+String checked_by
+DateTime verified_at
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
- [models.py:11-83](file://app/kyc/models.py#L11-L83)

**Section sources**
- [models.py:11-83](file://app/kyc/models.py#L11-L83)

### Compliance Gates and Watchlist Context
- PEP and sanctions screening functions:
  - Currently return NOT_SCREENED because no real provider is integrated.
  - Designed to integrate with external databases in production.
- Role in KYC:
  - These gates can be extended to influence risk scoring and manual review decisions.

**Section sources**
- [kyc_compliance.py:859-901](file://app/auth/kyc_compliance.py#L859-L901)

## Dependency Analysis
- Route depends on:
  - NIRA verification functions for format validation, audit logging, auto-verify policy, and report generation.
  - Watchlist helper for risk scoring and recommended actions.
  - KycRecord model for persistence.
  - Audit service for security events.
  - Compliance gates for future PEP/sanctions integration.

```mermaid
graph LR
Routes["KYC Routes<br/>routes.py"] --> NIRA["NIRA Verifier<br/>nira_verification.py"]
Routes --> Watchlist["Watchlist Helper<br/>nira_verification.py"]
Routes --> Model["KycRecord<br/>models.py"]
Routes --> Audit["Audit Service<br/>comprehensive_audit.py"]
Routes --> Compliance["Compliance Gates<br/>kyc_compliance.py"]
```

**Diagram sources**
- [routes.py:699-784](file://app/kyc/routes.py#L699-L784)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)
- [nira_verification.py:139-193](file://app/kyc/nira_verification.py#L139-L193)
- [models.py:11-83](file://app/kyc/models.py#L11-L83)
- [kyc_compliance.py:859-901](file://app/auth/kyc_compliance.py#L859-L901)

**Section sources**
- [routes.py:699-784](file://app/kyc/routes.py#L699-L784)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)
- [nira_verification.py:139-193](file://app/kyc/nira_verification.py#L139-L193)
- [models.py:11-83](file://app/kyc/models.py#L11-L83)
- [kyc_compliance.py:859-901](file://app/auth/kyc_compliance.py#L859-L901)

## Performance Considerations
- Local validation and pattern checks are lightweight and synchronous.
- Audit logging is synchronous; ensure the audit backend is performant under load.
- Watchlist helper is currently local and fast; integrating external providers will introduce network latency.
- Recommendations:
  - Use asynchronous tasks for external NIRA API calls and watchlist screening.
  - Implement caching for repeated watchlist checks where appropriate.
  - Add timeouts and circuit breakers for external dependencies.
  - Monitor database write performance for KycRecord persistence.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid NIN format:
  - Ensure the NIN is exactly 14 characters and matches the expected pattern.
  - Review the format_error returned by the verifier.
- Duplicate submission:
  - Users cannot resubmit while a record exists with statuses such as pending, manual_review, under_review, verified, or approved.
  - Clear or complete the existing record before resubmission.
- Watchlist block:
  - If recommended_action is block_and_investigate, the submission is blocked; investigate the risk_score and match_reason.
- Database errors:
  - On exceptions during KycRecord creation, the transaction rolls back and the user is redirected with an error.
  - Check server logs for detailed exception messages.

**Section sources**
- [routes.py:699-784](file://app/kyc/routes.py#L699-L784)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)
- [nira_verification.py:139-193](file://app/kyc/nira_verification.py#L139-L193)

## Conclusion
The NIRA integration provides a robust foundation for Ugandan National ID verification with format validation, audit logging, masked identifiers, manual review gating, and placeholder watchlist screening. Production readiness requires integrating the real NIRA API, implementing PEP and sanctions providers, adding retry queues and fallback procedures, and enhancing monitoring and alerting. The current design preserves sensitive data by masking identifiers, captures comprehensive audit trails, and supports compliance reporting.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Request and Response Formats
- Request fields:
  - id_number: Ugandan NIN string.
  - full_name: Full name used to derive surname and given names.
  - date_of_birth: Optional YYYY-MM-DD when required.
- Response outcomes:
  - Auto-verified: Immediate success and redirect.
  - Manual review: Success message indicating compliance officer review.
  - Blocked: Error message due to watchlist recommendation.

**Section sources**
- [routes.py:699-784](file://app/kyc/routes.py#L699-L784)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)

### Security Considerations
- Masking:
  - The verifier returns a masked ID for display and storage in id_number_masked.
- Audit trail:
  - Every verification attempt is logged with masked ID and metadata.
- Data protection:
  - Avoid logging full NIN; use masked values and reference codes.
- Access control:
  - Admin-only routes for pending reviews and dashboards.

**Section sources**
- [nira_verification.py:88-101](file://app/kyc/nira_verification.py#L88-L101)
- [routes.py:794-849](file://app/kyc/routes.py#L794-L849)

### Retry Mechanisms and Fallback Procedures
- Current state:
  - No retry queue or fallback is implemented; external API calls are placeholders.
- Recommended approach:
  - Introduce a task queue for NIRA API calls and watchlist screening.
  - Implement exponential backoff and retries with bounded attempts.
  - Provide fallback to manual review when external services are unavailable.
  - Record failure reasons and timestamps in KycRecord.raw_response and audit logs.

[No sources needed since this section provides general guidance]

### Practical Examples
- Example request:
  - Submit id_number, full_name, and date_of_birth to the National ID verification route.
- Example processing:
  - Format validation passes, watchlist returns low risk, KycRecord created with masked ID and reference_code, compliance report generated.
- Example response:
  - Redirect to upgrade page with success message indicating manual review or auto-verification.

**Section sources**
- [routes.py:699-784](file://app/kyc/routes.py#L699-L784)
- [nira_verification.py:196-226](file://app/kyc/nira_verification.py#L196-L226)