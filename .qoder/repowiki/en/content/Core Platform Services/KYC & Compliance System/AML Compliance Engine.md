# AML Compliance Engine

<cite>
**Referenced Files in This Document**
- [AML_COMPLIANCE_GUIDE.md](file://Readme's/AML_COMPLIANCE_GUIDE.md)
- [aml_regulatory_models.py](file://app/compliance/aml_regulatory_models.py)
- [aml_service.py](file://app/compliance/aml_service.py)
- [aml_regulatory_service.py](file://app/compliance/aml_regulatory_service.py)
- [routes.py](file://app/admin/compliance/routes.py)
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

The AML compliance engine is the anti-money-laundering and counter-financing-of-terrorism backbone for a multi-tenant platform that moves value through wallets, payouts, disbursements, KYC, events, transport, and accommodation. It implements FATF-aligned pillars: customer identification and risk rating, transaction monitoring, regulatory reporting, sanctions and politically exposed person screening, and program governance including training, attestations, retention, and calibration.

The system is jurisdiction-aware. Each supervised market carries its own cash threshold, STR/SAR filing SLA, supported report types, identifier schemes, and retention period. Smaller or unknown jurisdictions fall back to an international FATF baseline so the platform can serve large regimes such as Uganda, Kenya, Nigeria, the UK, the US, and the EU without per-country code changes.

The documentation covers:

- Suspicious activity detection and alert triage.
- Transaction monitoring scenarios and back-testing.
- Watchlist-style terminated-entity screening.
- CTR and structuring detection.
- SAR/STR creation, due-date computation, and goAML-style XML generation.
- Case management and escalation workflows.
- Jurisdiction-specific obligations and operational runbooks.
- Data privacy, audit logging, and integration points with external systems.

**Section sources**
- [AML_COMPLIANCE_GUIDE.md:1-36](file://Readme's/AML_COMPLIANCE_GUIDE.md#L1-L36)
- [AML_COMPLIANCE_GUIDE.md:39-67](file://Readme's/AML_COMPLIANCE_GUIDE.md#L39-L67)
- [AML_COMPLIANCE_GUIDE.md:173-204](file://Readme's/AML_COMPLIANCE_GUIDE.md#L173-L204)

## Project Structure

The AML engine spans three main layers:

| Layer | Responsibility | Primary files |
|---|---|---|
| Regulatory models | Persistent state for jurisdictions, reports, alerts, profiles, scenarios, governance, and retention | `app/compliance/aml_regulatory_models.py` |
| Screening and monitoring service | Risk scoring, user and transaction screening, structuring detection, SAR eligibility | `app/compliance/aml_service.py` |
| Regulatory engine | Jurisdiction configuration, SLA calculation, report creation, goAML XML, CTR detection, screening, scenario evaluation, back-testing, retention summary | `app/compliance/aml_regulatory_service.py` |
| Compliance UI routes | Gated admin pages for queues, SAR filing, reports, CTR, terminated entities, scenarios, back-testing, training, attestations, retention | `app/admin/compliance/routes.py` |
| Program guide | Audience, obligations, scorecard, gaps, runbook, architecture conventions, roadmap | `Readme's/AML_COMPLIANCE_GUIDE.md` |

```mermaid
graph TB
subgraph "Compliance Routes"
ROUTES["admin/compliance/routes.py"]
end
subgraph "Regulatory Engine"
REG_MODEL["aml_regulatory_models.py"]
REG_SERVICE["aml_regulatory_service.py"]
end
subgraph "Screening and Monitoring"
SCREEN_MODEL["aml_service.py<br/>AMLScreeningResult,<br/>AMLTransactionMonitor"]
SCREEN_SERVICE["aml_service.py<br/>AMLService"]
end
subgraph "External Data"
WALLET_TX["wallet TransactionModel"]
USER["users"]
ORG["organisations"]
DB[("PostgreSQL")]
end
ROUTES --> REG_SERVICE
ROUTES --> SCREEN_SERVICE
REG_SERVICE --> REG_MODEL
REG_SERVICE --> WALLET_TX
SCREEN_SERVICE --> SCREEN_MODEL
SCREEN_SERVICE --> USER
REG_MODEL --> DB
SCREEN_MODEL --> DB
WALLET_TX --> DB
ORG --> DB
```

**Diagram sources**
- [routes.py:35-40](file://app/admin/compliance/routes.py#L35-L40)
- [aml_regulatory_models.py:1-17](file://app/compliance/aml_regulatory_models.py#L1-L17)
- [aml_regulatory_service.py:1-25](file://app/compliance/aml_regulatory_service.py#L1-L25)
- [aml_service.py:38-100](file://app/compliance/aml_service.py#L38-L100)

**Section sources**
- [AML_COMPLIANCE_GUIDE.md:207-260](file://Readme's/AML_COMPLIANCE_GUIDE.md#L207-L260)
- [AML_COMPLIANCE_GUIDE.md:337-354](file://Readme's/AML_COMPLIANCE_GUIDE.md#L337-L354)

## Core Components

### Jurisdiction Profiles

Jurisdiction profiles define the regulatory floor for each market. They include:

- Country code, name, currency, and IANA timezone.
- Cash threshold amount and optional currency-point representation.
- STR/SAR working-day SLA.
- Structuring band percentage.
- Supported report types.
- Identifier types such as NIN, URSB, BVN, TIN, Ghana Card, SSN, or TIN.
- Retention years and active/default flags.

Uganda uses UGX 20,000,000 as the cash threshold, a 2-working-day STR/SAR SLA, NIN and URSB identifiers, and 10-year retention. The international FATF baseline defaults to USD 15,000, 2 working days, TIN, and 5-year retention.

**Section sources**
- [aml_regulatory_models.py:33-69](file://app/compliance/aml_regulatory_models.py#L33-L69)
- [aml_regulatory_service.py:33-84](file://app/compliance/aml_regulatory_service.py#L33-L84)
- [AML_COMPLIANCE_GUIDE.md:173-204](file://Readme's/AML_COMPLIANCE_GUIDE.md#L173-L204)

### Regulatory Reports

A `RegulatoryReport` represents an STR, SAR, CTR, LCTR, IWTR, TFR, or ALCTR filing. It stores:

- Public ID and unique report number.
- Jurisdiction link.
- Report type, status, subject type, and subject identifiers.
- Related transaction reference.
- Risk score, narrative, amount, and currency.
- Suspicion formation time, due date, filed time, filer, and external reference.
- Structured payload and generated goAML-style XML.

Statuses are constrained to draft, submitted, accepted, rejected, and filed. Subject types are individual, organisation, or transaction.

**Section sources**
- [aml_regulatory_models.py:71-118](file://app/compliance/aml_regulatory_models.py#L71-L118)

### CTR and Structuring Alerts

`CtrAlert` captures large-cash and structuring detections. Fields include:

- Public ID and user link.
- Jurisdiction link.
- Alert type: `ctr` or `structuring`.
- Period date, aggregated amount, transaction count, and threshold amount.
- Status: open, reported, dismissed.
- Optional linked report and details JSON.

Detection aggregates completed transactions per user per day under the jurisdiction’s business calendar and raises alerts when thresholds or structuring bands are breached.

**Section sources**
- [aml_regulatory_models.py:120-145](file://app/compliance/aml_regulatory_models.py#L120-L145)
- [aml_regulatory_service.py:427-506](file://app/compliance/aml_regulatory_service.py#L427-L506)

### Terminated Entities

`TerminatedEntity` is a MATCH / VMSS-equivalent registry for high-risk or terminated merchants and individuals. It records entity type, name, registration number, national ID, source, reason code, reason text, termination date, adder, and active flag.

**Section sources**
- [aml_regulatory_models.py:147-172](file://app/compliance/aml_regulatory_models.py#L147-L172)

### Organisation AML Profile

`OrganisationAmlProfile` captures KYB depth for organisations:

- PEP flag and PEP details.
- Beneficial ownership JSON.
- Individual NIN and company URSB registration.
- EDD status, rationale, approver, and approval timestamp.
- Enforced foreign key to `AMLScreeningResult`.

This model supports enhanced due diligence and links screening results to organisational onboarding.

**Section sources**
- [aml_regulatory_models.py:174-201](file://app/compliance/aml_regulatory_models.py#L174-L201)

### Monitoring Scenarios and Back-tests

`MonitoringScenario` is the configurable unit for transaction monitoring. It includes category, risk weight, threshold value, enabled flag, parameters, and calibration metadata. Categories include amount, velocity, pattern, geography, sanctions, and pep.

`AmlBacktestRun` records historical evaluation results: window start and end, transactions scored, alerts generated, true positives, false positives, precision, recall, and notes.

**Section sources**
- [aml_regulatory_models.py:203-241](file://app/compliance/aml_regulatory_models.py#L203-L241)

### Training, Attestations, and Retention

- `AmlTrainingRecord`: staff AML/CFT training completion, module, score, certificate reference, expiry, and delivery information.
- `AmlAttestation`: MLRO or compliance officer attestation of program effectiveness, period, statement, status, and document reference.
- `RetentionPolicy`: resource-type retention policy with retention years, auto-purge flag, enabled flag, review metadata, and notes.

**Section sources**
- [aml_regulatory_models.py:243-300](file://app/compliance/aml_regulatory_models.py#L243-L300)

## Architecture Overview

The AML engine separates persistent regulatory state from screening logic and administrative workflows.

```mermaid
classDiagram
class JurisdictionProfile {
+string country_code
+string country_name
+string currency_code
+string timezone_name
+decimal cash_threshold_amount
+integer str_sla_working_days
+integer structuring_band_percent
+json supported_report_types
+json identifier_types
+integer retention_years
+boolean is_default
+boolean is_active
}
class RegulatoryReport {
+string public_id
+string report_number
+BigInteger jurisdiction_id
+string report_type
+string status
+string subject_type
+BigInteger subject_user_id
+BigInteger subject_org_id
+string subject_identifier
+string subject_name
+string related_transaction_id
+float risk_score
+text narrative
+decimal amount
+string currency_code
+datetime suspicion_formed_at
+datetime due_at
+datetime filed_at
+BigInteger filed_by
+string external_reference
+json payload
+text xml_content
}
class CtrAlert {
+string public_id
+BigInteger user_id
+BigInteger jurisdiction_id
+string alert_type
+date period_date
+decimal aggregated_amount
+integer transaction_count
+decimal threshold_amount
+string status
+BigInteger reported_report_id
+json details
}
class TerminatedEntity {
+string public_id
+string entity_type
+string name
+string registration_number
+string national_id
+string source
+string reason_code
+text reason_text
+datetime terminated_at
+BigInteger added_by
+boolean is_active
}
class OrganisationAmlProfile {
+string public_id
+BigInteger organisation_id
+boolean is_pep
+json pep_details
+json ubo_json
+string nin
+string ursb_registration
+string edd_status
+text edd_rationale
+BigInteger edd_approved_by
+datetime edd_approved_at
+BigInteger screening_result_id
}
class MonitoringScenario {
+string public_id
+string name
+text description
+string category
+integer risk_weight
+decimal threshold_value
+boolean is_enabled
+json parameters
+datetime last_calibrated_at
+BigInteger last_calibrated_by
}
class AmlBacktestRun {
+string public_id
+BigInteger scenario_id
+datetime run_at
+datetime window_start
+datetime window_end
+integer transactions_scored
+integer alerts_generated
+integer true_positives
+integer false_positives
+float precision_score
+float recall_score
+text notes
}
class AmlTrainingRecord {
+string public_id
+BigInteger user_id
+string training_module
+datetime completed_at
+integer score
+string certificate_ref
+datetime expires_at
+string delivered_by
}
class AmlAttestation {
+string public_id
+string attestation_type
+datetime period_start
+datetime period_end
+BigInteger attested_by
+datetime attested_at
+text statement
+string status
+string document_ref
}
class RetentionPolicy {
+string public_id
+string resource_type
+integer retention_years
+boolean auto_purge
+boolean is_enabled
+datetime last_reviewed_at
+BigInteger reviewed_by
+text notes
}
JurisdictionProfile "1" --> "*" RegulatoryReport : "jurisdiction"
JurisdictionProfile "1" --> "*" CtrAlert : "jurisdiction"
OrganisationAmlProfile "1" --> "1" TerminatedEntity : "screened against"
MonitoringScenario "1" --> "*" AmlBacktestRun : "back-tested"
AmlTrainingRecord "1" --> "*" AmlAttestation : "program governance"
```

**Diagram sources**
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)

## Detailed Component Analysis

### Suspicious Activity Detection and Risk Scoring

The screening service defines risk levels and alert types, then performs user and transaction screening.

Key behaviors:

- `AMLRiskLevel` includes low, medium, high, and prohibited.
- `AMLAlertType` includes large transaction, high frequency, suspicious pattern, sanctions hit, pep match, unusual location, rounding, and structuring.
- `screen_user()` creates a screening result, checks sanctions, checks PEP, calculates risk, and generates alerts.
- `screen_transaction()` evaluates amount, rounding, geographic risk, and assigns a risk level.
- `monitor_user_transactions()` computes daily, weekly, or monthly statistics and flags high frequency, large amounts, and structuring.
- `_detect_structuring()` looks for multiple similar amounts within a configured tolerance.
- `get_sar_eligible_transactions()` returns recent high-risk or prohibited screening results not yet reviewed.

```mermaid
flowchart TD
START(["Transaction or User Entry"]) --> CHECK_USER{"User Screening Required?"}
CHECK_USER --> |Yes| SCREEN_USER["screen_user()"]
CHECK_USER --> |No| SCREEN_TX["screen_transaction()"]
SCREEN_USER --> SANCTIONS["_check_sanctions()"]
SCREEN_USER --> PEP["_check_pep()"]
SANCTIONS --> RISK_USER["_calculate_user_risk()"]
PEP --> RISK_USER
RISK_USER --> ALERTS_USER["_generate_user_alerts()"]
SCREEN_TX --> AMOUNT_CHECK["Large transaction check"]
AMOUNT_CHECK --> ROUNDING_CHECK["Rounding check"]
ROUNDING_CHECK --> GEO_CHECK["High-risk country check"]
GEO_CHECK --> LEVEL_ASSIGN["Assign risk level"]
ALERTS_USER --> STORE_RESULT["Persist AMLScreeningResult"]
LEVEL_ASSIGN --> STORE_RESULT
STORE_RESULT --> MONITOR["monitor_user_transactions()"]
MONITOR --> STRUCTURE_CHECK["_detect_structuring()"]
STRUCTURE_CHECK --> SAR_ELIGIBLE["get_sar_eligible_transactions()"]
SAR_ELIGIBLE --> END(["Triage or SAR workflow"])
```

**Diagram sources**
- [aml_service.py:18-36](file://app/compliance/aml_service.py#L18-L36)
- [aml_service.py:122-162](file://app/compliance/aml_service.py#L122-L162)
- [aml_service.py:164-231](file://app/compliance/aml_service.py#L164-L231)
- [aml_service.py:233-313](file://app/compliance/aml_service.py#L233-L313)
- [aml_service.py:315-373](file://app/compliance/aml_service.py#L315-L373)
- [aml_service.py:375-418](file://app/compliance/aml_service.py#L375-L418)
- [aml_service.py:420-489](file://app/compliance/aml_service.py#L420-L489)
- [aml_service.py:491-512](file://app/compliance/aml_service.py#L491-L512)

**Section sources**
- [aml_service.py:18-100](file://app/compliance/aml_service.py#L18-L100)
- [aml_service.py:122-313](file://app/compliance/aml_service.py#L122-L313)
- [aml_service.py:315-512](file://app/compliance/aml_service.py#L315-L512)

### Watchlist Screening

Watchlist-style screening is implemented through the terminated-entity registry rather than live sanctions feeds. The service matches an organisation by registration number or AML profile identifiers against active terminated entities.

Operational flow:

1. Admin screens an organisation via `/organisation/<org_id>/screen`.
2. Service collects identifiers from the organisation and its `OrganisationAmlProfile`.
3. Service queries `TerminatedEntity` for active matches.
4. Route flashes a warning if hits exist and directs the compliance officer to escalate before onboarding.

This satisfies the requirement for a MATCH / VMSS equivalent during KYB. Live OFAC, UN, EU, or local list feeds are documented as a gap to connect in production.

**Section sources**
- [aml_regulatory_service.py:512-563](file://app/compliance/aml_regulatory_service.py#L512-L563)
- [routes.py:1393-1404](file://app/admin/compliance/routes.py#L1393-L1404)
- [AML_COMPLIANCE_GUIDE.md:298-316](file://Readme's/AML_COMPLIANCE_GUIDE.md#L298-L316)

### CTR and Structuring Detection

The CTR engine reads completed wallet transactions read-only and aggregates them per user per day under the jurisdiction’s business calendar.

Rules:

- If aggregated amount is greater than or equal to the jurisdiction cash threshold, raise a `ctr` alert.
- If aggregated amount is within the structuring band below the threshold and there are at least two transactions, raise a `structuring` alert.
- Existing open alerts of the same type for the same user and period are not duplicated.

The route `/aml/ctr/detect` triggers detection and redirects to the CTR page with a count of newly created alerts.

```mermaid
flowchart TD
ENTRY(["detect_cash_and_structuring()"]) --> LOAD_JUR["Load JurisdictionProfile"]
LOAD_JUR --> THRESHOLD["Compute threshold and lower band"]
THRESHOLD --> TIMEZONE["Resolve business zone and period date"]
TIMEZONE --> QUERY["Aggregate completed transactions per user per day"]
QUERY --> LOOP{"For each user total"}
LOOP --> |Total >= threshold| CTR_ALERT["Create CtrAlert type ctr"]
LOOP --> |Lower <= Total < threshold AND count >= 2| STRUCT_ALERT["Create CtrAlert type structuring"]
LOOP --> |Else| SKIP["Skip"]
CTR_ALERT --> COMMIT["Commit alerts"]
STRUCT_ALERT --> COMMIT
SKIP --> RETURN(["Return created alerts"])
COMMIT --> RETURN
```

**Diagram sources**
- [aml_regulatory_service.py:427-506](file://app/compliance/aml_regulatory_service.py#L427-L506)

**Section sources**
- [aml_regulatory_service.py:427-506](file://app/compliance/aml_regulatory_service.py#L427-L506)
- [routes.py:1329-1355](file://app/admin/compliance/routes.py#L1329-L1355)

### SAR and STR Filing Workflow

SAR/STR creation is split between the internal compliance report workflow and the regulatory report engine.

Current behavior:

- The `/compliance/sar-filing` route accepts a title and description and creates a `ComplianceReport` of type `REGULATORY_FILING`.
- The regulatory report engine provides `create_regulatory_report()`, which computes a due date using approved working calendars, persists structured payload, and generates goAML-style XML.
- The `/aml/report/<id>/file` route marks a report as filed and records the external FIU reference.

```mermaid
sequenceDiagram
participant Officer as "Compliance Officer"
participant Routes as "admin/compliance/routes.py"
participant RegService as "aml_regulatory_service.py"
participant Models as "aml_regulatory_models.py"
participant Wallet as "wallet TransactionModel"
Officer->>Routes : POST sar-filing
Routes->>Routes : Validate title and description
Routes->>Models : Create ComplianceReport (REGULATORY_FILING)
Routes-->>Officer : Redirect to SAR page
Officer->>Routes : View /aml/reports
Routes->>RegService : create_regulatory_report(...)
RegService->>RegService : compute_due_date()
RegService->>Wallet : Read-only aggregation (for context)
RegService->>Models : Persist RegulatoryReport with payload
RegService->>RegService : generate_goaml_xml(report)
RegService-->>Routes : Return report
Routes-->>Officer : Display report detail
Officer->>Routes : POST /aml/report/<id>/file
Routes->>Models : Update status to filed and record external_reference
Routes-->>Officer : Success redirect
```

**Diagram sources**
- [routes.py:669-710](file://app/admin/compliance/routes.py#L669-L710)
- [routes.py:1314-1326](file://app/admin/compliance/routes.py#L1314-L1326)
- [aml_regulatory_service.py:306-379](file://app/compliance/aml_regulatory_service.py#L306-L379)
- [aml_regulatory_service.py:382-417](file://app/compliance/aml_regulatory_service.py#L382-L417)

**Section sources**
- [routes.py:669-710](file://app/admin/compliance/routes.py#L669-L710)
- [routes.py:1286-1326](file://app/admin/compliance/routes.py#L1286-L1326)
- [aml_regulatory_service.py:306-417](file://app/compliance/aml_regulatory_service.py#L306-L417)

### Working-Day SLA and Due Dates

Due dates are computed from the suspicion formation instant and the jurisdiction’s approved working calendar. The function validates:

- An active jurisdiction with an IANA timezone.
- A non-negative integer working-day SLA.
- Approved calendar fields: approval flag, source, approver, approval date, version, valid-from, valid-until, working weekdays, and public holidays.
- Calendar coverage for both the suspicion date and the computed due date.
- DST-safe deadline resolution.

If any required field is missing or invalid, the function fails closed rather than assuming weekends-only rules.

**Section sources**
- [aml_regulatory_service.py:148-276](file://app/compliance/aml_regulatory_service.py#L148-L276)
- [AML_COMPLIANCE_GUIDE.md:304-314](file://Readme's/AML_COMPLIANCE_GUIDE.md#L304-L314)

### Scenario Evaluation and Back-testing

Scenario evaluation returns the risk-score contribution for a given transaction context. Currently, the amount category checks whether the transaction amount meets the scenario threshold and returns the configured risk weight.

Back-testing scores historical transactions over a window and records alert yield. This supports BoU Part 8 requirements for regular review, calibration, back-testing, and QA.

**Section sources**
- [aml_regulatory_service.py:614-656](file://app/compliance/aml_regulatory_service.py#L614-L656)
- [routes.py:1407-1479](file://app/admin/compliance/routes.py#L1407-L1479)

### AML Queue and Investigation Workflow

The AML queue surfaces:

- Active fraud alerts ordered by risk score and creation time.
- High-risk transactions joined with their transaction and user where available.
- Pattern alerts aggregated by detected pattern.
- Flagged users with maximum risk scores across open or escalated alerts.
- Stats for critical alerts, high-risk transactions, suspicious users, and daily volume.

Investigation flows include viewing a specific transaction, viewing a user audit profile, and linking alerts to compliance cases.

**Section sources**
- [routes.py:460-587](file://app/admin/compliance/routes.py#L460-L587)
- [routes.py:590-645](file://app/admin/compliance/routes.py#L590-L645)

### Programme Governance

Governance components include:

- Staff training records.
- MLRO or compliance officer attestations.
- Default retention policies for KYC, transactions, regulatory reports, AML screening, and audit logs.
- Retention summary showing aged records per enabled policy.
- Compliance scorecard counting jurisdictions, open CTR alerts, regulatory reports, overdue reports, terminated entities, enabled scenarios, training records, attestations, and retention policies.

**Section sources**
- [aml_regulatory_service.py:662-722](file://app/compliance/aml_regulatory_service.py#L662-L722)
- [routes.py:1482-1540](file://app/admin/compliance/routes.py#L1482-L1540)
- [AML_COMPLIANCE_GUIDE.md:254-260](file://Readme's/AML_COMPLIANCE_GUIDE.md#L254-L260)

## Dependency Analysis

The compliance layer depends on identity, wallet, authentication, and database layers while keeping new state isolated in AML tables.

```mermaid
graph LR
AUTH["auth decorators<br/>require_role"] --> ROUTES["admin/compliance/routes.py"]
ROLES["roles.py<br/>compliance_officer"] --> AUTH
USER["identity/models/user.py"] --> ROUTES
ORG["identity/models/organisation.py"] --> ROUTES
KYC["kyc/models.py"] --> ROUTES
WALLET_TX["wallet/models/transaction.py"] --> REG_SERVICE["aml_regulatory_service.py"]
WALLET_FRAUD["wallet/models/fraud_alert.py"] --> ROUTES
DB["extensions.db"] --> MODELS["aml_regulatory_models.py"]
DB --> SCREEN["aml_service.py"]
REG_SERVICE --> MODELS
ROUTES --> REG_SERVICE
ROUTES --> SCREEN
```

**Diagram sources**
- [routes.py:8-40](file://app/admin/compliance/routes.py#L8-L40)
- [aml_regulatory_service.py:14-25](file://app/compliance/aml_regulatory_service.py#L14-L25)
- [aml_service.py:10-15](file://app/compliance/aml_service.py#L10-L15)

**Section sources**
- [routes.py:8-40](file://app/admin/compliance/routes.py#L8-L40)
- [aml_regulatory_service.py:14-25](file://app/compliance/aml_regulatory_service.py#L14-L25)
- [aml_service.py:10-15](file://app/compliance/aml_service.py#L10-L15)

## Performance Considerations

- CTR detection groups completed transactions by user and day using SQL aggregation. This avoids loading all transactions into Python memory for every user.
- The service reads wallet transactions read-only, preserving the rule that wallet models must not be modified by compliance code.
- Due-date computation iterates day-by-day until the SLA working days are satisfied. For typical SLAs this is small, but very long SLAs or wide holiday lists should be tested.
- Back-testing loads all transactions in the selected window. For large windows, consider pagination or materialized summaries.
- AML queue queries aggregate fraud alerts, patterns, and flagged users. Pagination limits render cost, but heavy joins should be monitored under load.
- Retention summary counts aged records per resource type. Enable indexes on `created_at` and resource-type columns where applicable.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide

### SLA Calculation Fails

Symptoms:

- `compute_due_date()` raises a validation error.
- No due date is stored for a regulatory report.

Likely causes:

- Missing or inactive jurisdiction.
- Missing IANA timezone.
- Missing approved working calendar.
- Invalid approval fields, dates, weekdays, or holidays.
- Suspicion date outside approved calendar coverage.

Resolution:

1. Confirm an active `JurisdictionProfile` exists.
2. Ensure the jurisdiction has a valid IANA timezone.
3. Configure `AML_APPROVED_WORKING_CALENDARS` with approval flag, source, approver, approval date, version, valid-from, valid-until, working weekdays, and public holidays.
4. Verify the suspicion date falls within calendar coverage.

**Section sources**
- [aml_regulatory_service.py:148-276](file://app/compliance/aml_regulatory_service.py#L148-L276)
- [AML_COMPLIANCE_GUIDE.md:304-314](file://Readme's/AML_COMPLIANCE_GUIDE.md#L304-L314)

### CTR Detection Raises No Alerts

Symptoms:

- `/aml/ctr/detect` completes but no alerts appear.

Likely causes:

- No completed transactions in the jurisdiction day bounds.
- Aggregated amount below threshold.
- Amount below structuring band or only one transaction.
- Existing open alert already recorded for the user and period.

Resolution:

1. Confirm the jurisdiction and timezone.
2. Confirm completed transactions exist in the target day.
3. Run detection again after adding qualifying transactions.
4. Check existing open alerts for the same user and period.

**Section sources**
- [aml_regulatory_service.py:427-506](file://app/compliance/aml_regulatory_service.py#L427-L506)
- [routes.py:1348-1355](file://app/admin/compliance/routes.py#L1348-L1355)

### Screening Result Link Is Orphaned

Symptoms:

- Application-level integrity helper detects dangling references.
- Database FK is enforced, but code paths may still build links before commit.

Resolution:

1. Use `validate_screening_result_link()` before writing `screening_result_id`.
2. Schedule `find_orphan_screening_refs()` as periodic compliance QA.
3. Fix or remove orphaned `OrganisationAmlProfile` rows.

**Section sources**
- [aml_regulatory_service.py:569-608](file://app/compliance/aml_regulatory_service.py#L569-L608)
- [aml_regulatory_models.py:195-200](file://app/compliance/aml_regulatory_models.py#L195-L200)

### SAR Created But Not Filed

Symptoms:

- Internal `ComplianceReport` exists.
- No `RegulatoryReport` with goAML XML or FIU external reference.

Resolution:

1. Create a `RegulatoryReport` through the regulatory service.
2. Review the generated XML.
3. File the report and record the external reference.
4. Track due date against the approved calendar.

**Section sources**
- [routes.py:669-710](file://app/admin/compliance/routes.py#L669-L710)
- [routes.py:1314-1326](file://app/admin/compliance/routes.py#L1314-L1326)
- [aml_regulatory_service.py:306-417](file://app/compliance/aml_regulatory_service.py#L306-L417)

## Conclusion

The AML compliance engine provides a solid foundation for suspicious activity detection, transaction monitoring, watchlist-style screening, CTR and structuring detection, regulatory reporting, and programme governance. The jurisdiction layer makes it internationally usable, while the regulatory engine keeps SLA computation, report payloads, and goAML-style XML generation auditable.

The most important remaining gaps are connecting live sanctions and PEP feeds, automating CTR scheduling, enforcing tipping-off controls, implementing FIU submission transport, and ensuring independent TMS audits and retention enforcement. Until those are complete, the system is best treated as a strong detection and triage layer with manual filing and calendar-driven SLA tracking.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Practical Rule Configuration Examples

- **Amount threshold:** Add a `MonitoringScenario` with category `amount`, a threshold value matching the jurisdiction cash threshold, and a positive risk weight.
- **Velocity rule:** Add a scenario with category `velocity`, a threshold value representing daily or weekly transaction count, and a higher risk weight.
- **Structuring sensitivity:** Adjust `structuring_band_percent` in the jurisdiction profile to tighten or widen the smurfing band.
- **Calibration:** Use `/aml/scenario/<id>/calibrate` to toggle enablement, adjust risk weight, or change threshold.
- **Back-test:** Run `/aml/backtest` over a historical window and review `transactions_scored` and `alerts_generated`.

**Section sources**
- [routes.py:1419-1479](file://app/admin/compliance/routes.py#L1419-L1479)
- [aml_regulatory_service.py:614-656](file://app/compliance/aml_regulatory_service.py#L614-L656)

### Operational Runbook Summary

1. Seed or confirm jurisdiction profiles.
2. Daily: review AML queue, run CTR detection, triage alerts, and file SARs when warranted.
3. KYB: screen every organisation and capture UBO/PEP/EDD data.
4. Monthly: review scenarios, run back-tests, and calibrate thresholds.
5. Quarterly: record training and MLRO attestations; review retention summary.
6. Always: respect the 2-working-day STR SLA and avoid tipping off subjects.

**Section sources**
- [AML_COMPLIANCE_GUIDE.md:319-334](file://Readme's/AML_COMPLIANCE_GUIDE.md#L319-L334)

### Data Privacy and Audit Logging

- KYC records, user audit profiles, and compliance cases provide investigation context.
- Audit logging is present through forensic and comprehensive audit utilities elsewhere in the application.
- Retention policies default to 10 years for KYC, transactions, regulatory reports, AML screening, and audit logs.
- External identifiers use `public_id` strings, while internal references use BigInteger foreign keys.
- Sensitive fields such as narratives, payloads, and details should be protected by access control and encryption at rest where required by jurisdiction.

**Section sources**
- [aml_regulatory_models.py:282-300](file://app/compliance/aml_regulatory_models.py#L282-L300)
- [routes.py:615-645](file://app/admin/compliance/routes.py#L615-L645)
- [AML_COMPLIANCE_GUIDE.md:337-354](file://Readme's/AML_COMPLIANCE_GUIDE.md#L337-L354)