# AML Compliance & Reporting

<cite>
**Referenced Files in This Document**
- [AML_COMPLIANCE_GUIDE.md](file://Readme's/AML_COMPLIANCE_GUIDE.md)
- [aml_regulatory_models.py](file://app/compliance/aml_regulatory_models.py)
- [aml_regulatory_service.py](file://app/compliance/aml_regulatory_service.py)
- [aml_service.py](file://app/compliance/aml_service.py)
- [suspicious_activity_service.py](file://app/wallet/services/suspicious_activity_service.py)
- [regulatory_reporting.py](file://app/wallet/services/regulatory_reporting.py)
- [routes.py](file://app/admin/compliance/routes.py)
- [models.py](file://app/admin/compliance/models.py)
- [compliance_engine.py](file://app/wallet/services/compliance_engine.py)
- [sar_filing.html](file://templates/admin/compliance/sar_filing.html)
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
This document explains the Anti-Money Laundering (AML) and Counter-Financing of Terrorism (CFT) capabilities implemented in the platform. It covers suspicious activity detection, Customer Due Diligence (CDD) and Enhanced Due Diligence (EDD), Currency Transaction Report (CTR) generation, Suspicious Activity Report (SAR) creation and filing, jurisdiction-specific rules, compliance scorecarding, and integration points for watchlists and sanctions screening. The system is designed to be international by default: each operating region has a configurable profile that controls thresholds, SLAs, supported report types, identifiers, retention periods, and structuring bands.

The implementation spans dedicated AML models and services, wallet transaction monitoring, administrative compliance routes and templates, and regulatory reporting utilities. Where external integrations are required (live sanctions feeds, FIU goAML submission), the code provides clear extension points and configuration gates.

## Project Structure
The AML program is organized into focused layers:
- Regulatory data model and service layer under `app/compliance`
- Wallet-side suspicious activity detection and alerting
- Administrative compliance routes and templates for review, filing, and governance
- Jurisdiction profiles and working-day SLA computation
- CTR and structuring detection with read-only access to wallet transactions
- Program governance via training records, attestations, and retention policies

```mermaid
graph TB
subgraph "Compliance Core"
M["Regulatory Models<br/>JurisdictionProfile, RegulatoryReport,<br/>CtrAlert, TerminatedEntity,<br/>OrganisationAmlProfile, MonitoringScenario,<br/>AmlBacktestRun, AmlTrainingRecord,<br/>AmlAttestation, RetentionPolicy"]
S["Regulatory Service<br/>seed_jurisdictions(), get_jurisdiction(),<br/>compute_due_date(), create_regulatory_report(),<br/>generate_goaml_xml(), detect_cash_and_structuring(),<br/>screen_organisation(), evaluate_scenario(),<br/>run_backtest(), compliance_scorecard()"]
end
subgraph "Wallet Monitoring"
WAS["SuspiciousActivityService<br/>analyze_transaction(), create_fraud_alert()"]
RPT["RegulatoryReportingService<br/>generate_str_report(), generate_ctr_report()"]
end
subgraph "Admin UI"
RT["Compliance Routes<br/>aml_queue(), sar_filing(),<br/>aml_jurisdictions(), ..."]
TMPL["Templates<br/>sar_filing.html, aml_jurisdictions.html"]
end
subgraph "External Integrations"
CE["ComplianceEngine / SanctionsService<br/>country/currency restrictions, name screening"]
end
M --> S
WAS --> RT
RPT --> RT
S --> RT
CE --> S
TMPL --> RT
```

**Diagram sources**
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)
- [aml_regulatory_service.py:87-722](file://app/compliance/aml_regulatory_service.py#L87-L722)
- [suspicious_activity_service.py:21-259](file://app/wallet/services/suspicious_activity_service.py#L21-L259)
- [regulatory_reporting.py:46-327](file://app/wallet/services/regulatory_reporting.py#L46-L327)
- [routes.py:460-710](file://app/admin/compliance/routes.py#L460-L710)
- [compliance_engine.py:129-168](file://app/wallet/services/compliance_engine.py#L129-L168)

**Section sources**
- [AML_COMPLIANCE_GUIDE.md:1-392](file://Readme's/AML_COMPLIANCE_GUIDE.md#L1-L392)
- [aml_regulatory_models.py:1-300](file://app/compliance/aml_regulatory_models.py#L1-L300)
- [aml_regulatory_service.py:1-723](file://app/compliance/aml_regulatory_service.py#L1-L723)
- [suspicious_activity_service.py:1-259](file://app/wallet/services/suspicious_activity_service.py#L1-L259)
- [regulatory_reporting.py:1-327](file://app/wallet/services/regulatory_reporting.py#L1-L327)
- [routes.py:1-800](file://app/admin/compliance/routes.py#L1-L800)
- [models.py:1-299](file://app/admin/compliance/models.py#L1-L299)
- [compliance_engine.py:129-168](file://app/wallet/services/compliance_engine.py#L129-L168)

## Core Components
- Jurisdiction profiles define per-country thresholds, SLAs, supported report types, identifier schemes, retention years, and structuring bands. Unknown jurisdictions fall back to an International FATF baseline.
- Regulatory reports capture STR/SAR, CTR/LCTR, IWTR, TFR filings with structured payloads, due dates computed from approved working calendars, and goAML-style XML serialization.
- CTR and structuring detection aggregates completed transactions per user per day against jurisdiction thresholds and bands, creating alerts for same-day aggregation and smurfing patterns.
- Suspicious activity detection scores transactions based on amount vs average, new recipients, rapid transactions, new device/IP, off-hours activity, and KYC-limit breaches; it creates fraud alerts and optional notifications.
- Organisation KYB includes PEP flags, beneficial ownership JSON, NIN/URSB identifiers, EDD workflow with senior approval, and terminated-entity screening.
- Program governance tracks monitoring scenarios, back-tests, staff training, MLRO attestations, and retention policies.

**Section sources**
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)
- [aml_regulatory_service.py:87-722](file://app/compliance/aml_regulatory_service.py#L87-L722)
- [suspicious_activity_service.py:21-259](file://app/wallet/services/suspicious_activity_service.py#L21-L259)
- [regulatory_reporting.py:46-327](file://app/wallet/services/regulatory_reporting.py#L46-L327)
- [routes.py:460-710](file://app/admin/compliance/routes.py#L460-L710)

## Architecture Overview
The AML architecture separates concerns across detection, regulation, and administration:
- Detection: wallet-side suspicious activity service evaluates incoming transactions and raises alerts.
- Regulation: jurisdiction-aware service computes due dates, generates reports, detects CTR/structuring, screens organisations, and runs scenario back-testing.
- Administration: compliance routes render queues, SAR filing, jurisdiction management, and audit trails.

```mermaid
sequenceDiagram
participant TX as "Transaction Flow"
participant SAS as "SuspiciousActivityService"
participant FA as "FraudAlert Store"
participant REG as "Regulatory Service"
participant DB as "Regulatory Models"
participant UI as "Compliance Routes/Templates"
TX->>SAS : analyze_transaction(user_id, amount, currency, recipient_id, ip_address)
SAS->>SAS : compute risk score and patterns
alt risk >= threshold
SAS->>FA : create_fraud_alert(...)
SAS-->>UI : open alerts surfaced in AML Queue
else normal
SAS-->>TX : allow
end
Note over REG,DB : Jurisdiction-aware reporting and detection
UI->>REG : create_regulatory_report(report_type, subject, amount, jurisdiction_code)
REG->>REG : compute_due_date(suspicion_formed_at, str_sla_working_days, jurisdiction)
REG->>DB : persist RegulatoryReport + payload
REG->>REG : generate_goaml_xml(report)
REG-->>UI : report_number, xml_content, due_at
UI->>REG : detect_cash_and_structuring(user_id, day, jurisdiction_code)
REG->>DB : aggregate completed transactions per user/day
REG->>DB : create CtrAlert (ctr or structuring)
REG-->>UI : open CTR alerts list
```

**Diagram sources**
- [suspicious_activity_service.py:29-96](file://app/wallet/services/suspicious_activity_service.py#L29-L96)
- [suspicious_activity_service.py:194-243](file://app/wallet/services/suspicious_activity_service.py#L194-L243)
- [aml_regulatory_service.py:306-379](file://app/compliance/aml_regulatory_service.py#L306-L379)
- [aml_regulatory_service.py:427-506](file://app/compliance/aml_regulatory_service.py#L427-L506)
- [routes.py:460-710](file://app/admin/compliance/routes.py#L460-L710)

## Detailed Component Analysis

### Suspicious Activity Detection Engine
The engine analyzes transaction context and produces a risk score, pattern list, status, and action. Key checks include:
- Amount relative to 30-day average
- New recipient detection
- Rapid consecutive transactions within a short window
- New device/IP presence
- Off-hours activity
- KYC tier limit breach

When thresholds are exceeded, it creates a fraud alert and optionally notifies the user. Open alerts feed the AML queue.

```mermaid
flowchart TD
Start(["Analyze Transaction"]) --> Avg["Compute 30-day average amount"]
Avg --> CheckAvg{"Amount > 3x avg?"}
CheckAvg --> |Yes| Score1["+20 score, pattern 'amount_3x_avg'"]
CheckAvg --> |No| Recipient["Check new recipient"]
Score1 --> Recipient
Recipient --> NewR{"New recipient?"}
NewR --> |Yes| Score2["+15 score, pattern 'new_recipient'"]
NewR --> |No| Rapid["Count recent txns (5 min)"]
Score2 --> Rapid
Rapid --> Fast{">5 txns?"}
Fast --> |Yes| Score3["+25 score, pattern 'rapid_transactions'"]
Fast --> |No| Device["Check new IP/device"]
Score3 --> Device
Device --> NewIP{"New IP?"}
NewIP --> |Yes| Score4["+10 score, pattern 'new_device'"]
NewIP --> |No| Hours["Off-hours?"]
Score4 --> Hours
Hours --> Off{"Off hours?"}
Off --> |Yes| Score5["+10 score, pattern 'off_hours'"]
Off --> |No| Kyc["KYC level vs limit"]
Score5 --> Kyc
Kyc --> Breach{"Exceeds KYC limit?"}
Breach --> |Yes| Score6["+20 score, pattern 'amount_exceeds_kyc'"]
Breach --> |No| Status["Compute status/action"]
Score6 --> Status
Status --> End(["Return risk_score, patterns, status, action"])
```

**Diagram sources**
- [suspicious_activity_service.py:29-96](file://app/wallet/services/suspicious_activity_service.py#L29-L96)

**Section sources**
- [suspicious_activity_service.py:21-259](file://app/wallet/services/suspicious_activity_service.py#L21-L259)

### CTR Generation and Structuring Detection
The regulatory service aggregates completed transactions per user per day using jurisdiction-local business time. It raises:
- CTR when aggregated amount meets or exceeds the jurisdiction cash threshold
- Structuring when aggregated amount falls within a configured band below the threshold across at least two transactions

It persists CtrAlert records with details including threshold, band, and period date.

```mermaid
flowchart TD
Entry(["detect_cash_and_structuring"]) --> Jur["Resolve jurisdiction and timezone"]
Jur --> Bounds["Compute local day UTC bounds"]
Bounds --> Agg["Aggregate completed txns per user/day"]
Agg --> Threshold{"Aggregated >= threshold?"}
Threshold --> |Yes| Ctr["Create CtrAlert (alert_type='ctr')"]
Threshold --> |No| Band{"Within structuring band AND count>=2?"}
Band --> |Yes| Str["Create CtrAlert (alert_type='structuring')"]
Band --> |No| Skip["No alert"]
Ctr --> Commit["Commit alerts"]
Str --> Commit
Skip --> Exit(["Return created alerts"])
Commit --> Exit
```

**Diagram sources**
- [aml_regulatory_service.py:427-506](file://app/compliance/aml_regulatory_service.py#L427-L506)

**Section sources**
- [aml_regulatory_service.py:427-506](file://app/compliance/aml_regulatory_service.py#L427-L506)

### SAR Creation, Review, and Submission Workflow
SAR creation is exposed through a dedicated route and template. The workflow:
- Compliance officers open SARs from the SAR Filing page
- SARs are recorded as internal compliance reports
- The regulatory service can generate goAML-style XML for submission readiness
- Due dates are computed using approved working calendars and jurisdiction SLAs

```mermaid
sequenceDiagram
participant Officer as "Compliance Officer"
participant Route as "Compliance Routes"
participant RegSvc as "Regulatory Service"
participant DB as "Regulatory Reports"
participant UI as "SAR Template"
Officer->>Route : POST /compliance/sar-filing (title, description, case_id)
Route->>DB : Create ComplianceReport (REGULATORY_FILING)
Route-->>UI : Redirect to SAR Filing with success
Officer->>RegSvc : create_regulatory_report(report_type='sar', ...)
RegSvc->>RegSvc : compute_due_date(suspicion_formed_at, str_sla_working_days, jurisdiction)
RegSvc->>DB : Persist RegulatoryReport + payload
RegSvc->>RegSvc : generate_goaml_xml(report)
RegSvc-->>Officer : report_number, xml_content, due_at
```

**Diagram sources**
- [routes.py:669-710](file://app/admin/compliance/routes.py#L669-L710)
- [aml_regulatory_service.py:306-379](file://app/compliance/aml_regulatory_service.py#L306-L379)
- [sar_filing.html:1-37](file://templates/admin/compliance/sar_filing.html#L1-L37)

**Section sources**
- [routes.py:669-710](file://app/admin/compliance/routes.py#L669-L710)
- [aml_regulatory_service.py:306-379](file://app/compliance/aml_regulatory_service.py#L306-L379)
- [sar_filing.html:1-37](file://templates/admin/compliance/sar_filing.html#L1-L37)

### CDD and EDD Workflows
Enhanced due diligence is captured via organisation profiles:
- PEP flag and details
- Beneficial owners stored as JSON
- NIN/URSB identifiers
- EDD status lifecycle with senior approval fields
- Screening result linkage to AML screening results

```mermaid
classDiagram
class OrganisationAmlProfile {
+public_id
+organisation_id
+is_pep
+pep_details
+ubo_json
+nin
+ursb_registration
+edd_status
+edd_rationale
+edd_approved_by
+edd_approved_at
+screening_result_id
}
class AMLScreeningResult {
+user_id
+transaction_id
+screening_type
+screening_date
+risk_level
+risk_score
+sanctions_checked
+sanctions_matches
+pep_checked
+pep_matches
+risk_factors
+alerts_triggered
+reviewed
+reviewed_by
+reviewed_date
+review_notes
}
OrganisationAmlProfile --> AMLScreeningResult : "links via screening_result_id"
```

**Diagram sources**
- [aml_regulatory_models.py:174-201](file://app/compliance/aml_regulatory_models.py#L174-L201)
- [aml_service.py:38-68](file://app/compliance/aml_service.py#L38-L68)

**Section sources**
- [aml_regulatory_models.py:174-201](file://app/compliance/aml_regulatory_models.py#L174-L201)
- [aml_service.py:38-68](file://app/compliance/aml_service.py#L38-L68)

### Jurisdiction-Specific Rules and Scenario Configuration
Each jurisdiction defines:
- Cash threshold amount and optional currency points
- STR/SAR filing SLA in working days
- Supported report types
- Identifier types
- Retention years
- Structuring band percent

Working-day SLA calculation requires an approved calendar with explicit weekdays and public holidays. If missing or invalid, deadline computation fails closed.

```mermaid
flowchart TD
Start(["compute_due_date"]) --> Resolve["Resolve jurisdiction and IANA timezone"]
Resolve --> Calendar["_approved_working_calendar(jurisdiction)"]
Calendar --> Validate{"Approved, source, approver, version, coverage valid?"}
Validate --> |No| Fail["Raise ValueError"]
Validate --> |Yes| Iterate["Iterate days counting working_weekdays excluding public_holidays"]
Iterate --> Due["Compute due_local_wall and convert to UTC"]
Due --> End(["Return due_at"])
```

**Diagram sources**
- [aml_regulatory_service.py:148-276](file://app/compliance/aml_regulatory_service.py#L148-L276)

**Section sources**
- [aml_regulatory_models.py:33-69](file://app/compliance/aml_regulatory_models.py#L33-L69)
- [aml_regulatory_service.py:87-135](file://app/compliance/aml_regulatory_service.py#L87-L135)
- [aml_regulatory_service.py:148-276](file://app/compliance/aml_regulatory_service.py#L148-L276)

### Compliance Scorecard
The scorecard measures program effectiveness across multiple dimensions:
- Number of active jurisdictions
- Open CTR alerts
- Total and overdue regulatory reports
- Terminated entities
- Enabled monitoring scenarios
- Training records
- Attestations
- Retention policies

**Section sources**
- [aml_regulatory_service.py:707-722](file://app/compliance/aml_regulatory_service.py#L707-L722)

### Integration with Watchlists, Sanctions Screening, and Adverse Media
Integration points exist in both the AML service and compliance engine:
- AML service contains placeholder sanctions and PEP checks with simulated lists and confidence scoring
- Compliance engine defines country/currency restrictions and a sanctions screening method with caching
- Termination registry supports MATCH/VMSS-equivalent screening before/onboarding

```mermaid
graph TB
AS["AMLService._check_sanctions / _check_pep"] --> Sim["Simulated lists + confidence"]
CE["SanctionsService.screen_name"] --> Cache["Redis cache key"]
TE["TerminatedEntity screen_organisation"] --> Org["Organisation + URSB/NIN lookup"]
AS --> ORG["OrganisationAmlProfile.sanctions_result / pep_result"]
CE --> ORG
TE --> ORG
```

**Diagram sources**
- [aml_service.py:315-373](file://app/compliance/aml_service.py#L315-L373)
- [compliance_engine.py:156-168](file://app/wallet/services/compliance_engine.py#L156-L168)
- [aml_regulatory_service.py:537-563](file://app/compliance/aml_regulatory_service.py#L537-L563)

**Section sources**
- [aml_service.py:315-373](file://app/compliance/aml_service.py#L315-L373)
- [compliance_engine.py:156-168](file://app/wallet/services/compliance_engine.py#L156-L168)
- [aml_regulatory_service.py:537-563](file://app/compliance/aml_regulatory_service.py#L537-L563)

## Dependency Analysis
Key dependencies and relationships:
- Regulatory service depends on jurisdiction profiles and time policy utilities for timezone validation and local day bounds
- CTR detection reads wallet transactions read-only and writes CtrAlert records
- SAR filing uses compliance routes and templates, and calls regulatory service to create reports and generate XML
- Suspicious activity service depends on wallet transaction and audit models, and optional notification service
- Programme governance models depend on users and reference IDs for approvals and attestations

```mermaid
graph LR
J["JurisdictionProfile"] --> RS["Regulatory Service"]
TS["Time Policy"] --> RS
TRX["TransactionModel (read-only)"] --> RS
RS --> RR["RegulatoryReport"]
RS --> CA["CtrAlert"]
RS --> TE["TerminatedEntity"]
RS --> MS["MonitoringScenario"]
RS --> AB["AmlBacktestRun"]
RS --> AT["AmlTrainingRecord"]
RS --> AA["AmlAttestation"]
RS --> RP["RetentionPolicy"]
SAS["SuspiciousActivityService"] --> FA["FraudAlert"]
RT["Compliance Routes"] --> RR
RT --> CA
RT --> TE
RT --> MS
RT --> AB
RT --> AT
RT --> AA
RT --> RP
```

**Diagram sources**
- [aml_regulatory_service.py:87-722](file://app/compliance/aml_regulatory_service.py#L87-L722)
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)
- [suspicious_activity_service.py:21-259](file://app/wallet/services/suspicious_activity_service.py#L21-L259)
- [routes.py:460-710](file://app/admin/compliance/routes.py#L460-L710)

**Section sources**
- [aml_regulatory_service.py:87-722](file://app/compliance/aml_regulatory_service.py#L87-L722)
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)
- [suspicious_activity_service.py:21-259](file://app/wallet/services/suspicious_activity_service.py#L21-L259)
- [routes.py:460-710](file://app/admin/compliance/routes.py#L460-L710)

## Performance Considerations
- CTR detection performs grouped aggregation per user per day; ensure indexes on user_id and created_at for performance.
- Working-day SLA iteration counts days; keep approved calendars compact and validated to avoid excessive iterations.
- Back-testing iterates historical transactions; consider windowed queries and pagination for large datasets.
- Suspicious activity analysis queries averages and recent counts; cache or materialize frequent metrics if needed.
- Sanctions screening caches results; ensure Redis availability and TTL tuning.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing approved working calendar: compute_due_date raises a ValueError; configure AML_APPROVED_WORKING_CALENDARS with approval metadata, valid_from/valid_until, working_weekdays, and public_holidays.
- Invalid timezone: jurisdiction resolution validates IANA timezones; correct timezone_name values.
- No open CTR alerts: run detect_cash_and_structuring for the target day and jurisdiction; verify completed transactions and thresholds.
- SAR not filed: ensure title is provided and ComplianceReport creation succeeds; check logs for errors during XML generation.
- Screening link integrity: validate_screening_result_link and find_orphan_screening_refs help detect dangling references; ensure AMLScreeningResult rows exist before linking.

**Section sources**
- [aml_regulatory_service.py:148-276](file://app/compliance/aml_regulatory_service.py#L148-L276)
- [aml_regulatory_service.py:427-506](file://app/compliance/aml_regulatory_service.py#L427-L506)
- [aml_regulatory_service.py:569-608](file://app/compliance/aml_regulatory_service.py#L569-L608)
- [routes.py:669-710](file://app/admin/compliance/routes.py#L669-L710)

## Conclusion
The platform implements a robust AML/CFT foundation with jurisdiction-aware thresholds, SLA-driven due dates, CTR and structuring detection, SAR creation and XML readiness, organisation KYB with EDD, and program governance tools. To reach full audit readiness, integrate live sanctions/PEP feeds, automate CTR scheduling, implement FIU goAML submission transport, enforce tipping-off controls, and maintain approved working calendars. The compliance scorecard provides a practical measure of maturity across all pillars.

[No sources needed since this section summarizes without analyzing specific files]