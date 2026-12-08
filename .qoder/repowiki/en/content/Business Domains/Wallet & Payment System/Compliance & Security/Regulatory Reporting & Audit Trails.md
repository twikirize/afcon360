# Regulatory Reporting & Audit Trails

<cite>
**Referenced Files in This Document**
- [aml_regulatory_models.py](file://app/compliance/aml_regulatory_models.py)
- [aml_regulatory_service.py](file://app/compliance/aml_regulatory_service.py)
- [regulatory_reporting.py](file://app/wallet/services/regulatory_reporting.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [models.py](file://app/audit/models.py)
- [forensic_audit.py](file://app/audit/forensic_audit.py)
- [routes.py](file://app/admin/compliance/routes.py)
- [services.py](file://app/admin/compliance/services.py)
- [regulator_api.py](file://app/wallet/routes/regulator_api.py)
- [aml_reports.html](file://templates/admin/compliance/aml_reports.html)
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
This document explains the regulatory reporting and audit trail capabilities implemented for compliance documentation, transaction logging, and regulatory submissions. It covers automated report generation for CTR (Currency Transaction Reports), STR/SAR (Suspicious Transaction/Suspicious Activity Reports), and other regulatory filings; audit trail maintenance; data retention policies; reporting workflows; approval processes; submission tracking; template formats; aggregation methods; inspection readiness; and compliance certification artifacts.

## Project Structure
The regulatory and audit subsystems are organized across dedicated modules:
- Compliance models and service for jurisdiction-aware AML program governance and regulatory filings
- Wallet-side reporting service for STR/CTR generation
- Comprehensive audit system with financial, API, data access, security, and change logs
- Forensic audit service for attempt/completion tracking
- Admin compliance routes and services for retention policy management and report lifecycle
- Regulator-facing API endpoint for on-demand compliance reports

```mermaid
graph TB
subgraph "Compliance"
M["AML Models<br/>JurisdictionProfile, RegulatoryReport,<br/>CtrAlert, RetentionPolicy"]
S["AML Service<br/>create_regulatory_report,<br/>detect_cash_and_structuring,<br/>generate_goaml_xml"]
end
subgraph "Wallet Reporting"
RPT["RegulatoryReportingService<br/>STR/CTR generation"]
end
subgraph "Audit"
AUD["ComprehensiveAudit<br/>Financial/API/DataAccess/Security/Change"]
FSA["ForensicAuditService<br/>attempt/completion/blocked"]
AL["AuditLog model"]
end
subgraph "Admin & UI"
ADM["Admin Compliance Routes<br/>Retention, Reports"]
SVC["Compliance Services<br/>Report lifecycle, approvals"]
TPL["Templates<br/>aml_reports.html"]
end
subgraph "Regulator Access"
REGAPI["Regulator API Route<br/>on-demand reports"]
end
RPT --> S
S --> M
AUD --> AL
FSA --> AUD
ADM --> SVC
SVC --> FSA
REGAPI --> RPT
TPL --> ADM
```

**Diagram sources**
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)
- [aml_regulatory_service.py:306-418](file://app/compliance/aml_regulatory_service.py#L306-L418)
- [regulatory_reporting.py:43-200](file://app/wallet/services/regulatory_reporting.py#L43-L200)
- [comprehensive_audit.py:56-527](file://app/audit/comprehensive_audit.py#L56-L527)
- [models.py:31-182](file://app/audit/models.py#L31-L182)
- [forensic_audit.py:39-460](file://app/audit/forensic_audit.py#L39-L460)
- [routes.py:1530-1541](file://app/admin/compliance/routes.py#L1530-L1541)
- [services.py:733-815](file://app/admin/compliance/services.py#L733-L815)
- [regulator_api.py:221-258](file://app/wallet/routes/regulator_api.py#L221-L258)
- [aml_reports.html:1-32](file://templates/admin/compliance/aml_reports.html#L1-L32)

**Section sources**
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)
- [aml_regulatory_service.py:306-418](file://app/compliance/aml_regulatory_service.py#L306-L418)
- [regulatory_reporting.py:43-200](file://app/wallet/services/regulatory_reporting.py#L43-L200)
- [comprehensive_audit.py:56-527](file://app/audit/comprehensive_audit.py#L56-L527)
- [models.py:31-182](file://app/audit/models.py#L31-L182)
- [forensic_audit.py:39-460](file://app/audit/forensic_audit.py#L39-L460)
- [routes.py:1530-1541](file://app/admin/compliance/routes.py#L1530-L1541)
- [services.py:733-815](file://app/admin/compliance/services.py#L733-L815)
- [regulator_api.py:221-258](file://app/wallet/routes/regulator_api.py#L221-L258)
- [aml_reports.html:1-32](file://templates/admin/compliance/aml_reports.html#L1-L32)

## Core Components
- Jurisdiction-aware AML program governance:
  - Jurisdiction profiles define thresholds, SLAs, supported report types, identifier schemes, and retention years.
  - RegulatoryReport stores structured payloads and goAML-style XML for submission-ready filings.
  - CtrAlert captures large-cash and structuring alerts surfaced by detection.
  - RetentionPolicy defines per-resource retention rules and aging summaries.
- Automated report generation:
  - STR/CTR generation aggregates transactions, detects structuring patterns, and produces JSON report objects.
  - goAML XML serialization is generated immediately upon filing creation.
- Audit trails:
  - FinancialAuditLog, APIAuditLog, DataAccessLog, SecurityEventLog, DataChangeLog provide comprehensive logging.
  - AuditLog is the canonical immutable audit log with read-only aliases and writer helpers.
  - ForensicAuditService tracks attempt vs completion and blocked actions with identity context.
- Admin and regulator interfaces:
  - Admin routes expose retention policy summaries and report listings.
  - Compliance services manage report lifecycle including draft, generate, approve, and audit logging.
  - Regulator API provides on-demand compliance reports with timezone-aware boundaries.

**Section sources**
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)
- [aml_regulatory_service.py:306-418](file://app/compliance/aml_regulatory_service.py#L306-L418)
- [regulatory_reporting.py:43-200](file://app/wallet/services/regulatory_reporting.py#L43-L200)
- [comprehensive_audit.py:56-527](file://app/audit/comprehensive_audit.py#L56-L527)
- [models.py:31-182](file://app/audit/models.py#L31-L182)
- [forensic_audit.py:39-460](file://app/audit/forensic_audit.py#L39-L460)
- [routes.py:1530-1541](file://app/admin/compliance/routes.py#L1530-L1541)
- [services.py:733-815](file://app/admin/compliance/services.py#L733-L815)
- [regulator_api.py:221-258](file://app/wallet/routes/regulator_api.py#L221-L258)

## Architecture Overview
The system implements a layered approach to regulatory reporting and auditability:
- Detection layer: wallet transaction queries aggregate daily totals and detect CTR and structuring patterns.
- Filing layer: create_regulatory_report builds structured payloads, computes due dates using approved working calendars, and generates goAML XML.
- Audit layer: comprehensive and forensic audit services record financial events, API calls, data access, security events, and change attempts/completions.
- Governance layer: jurisdiction profiles, retention policies, monitoring scenarios, backtests, training records, attestations, and scorecards.
- Submission and access: admin routes and templates present reports; regulator API exposes on-demand reports.

```mermaid
sequenceDiagram
participant TX as "Transactions"
participant DET as "Detection Engine"
participant REP as "RegulatoryReportingService"
participant AML as "AML Service"
participant DB as "Database"
participant AUD as "Audit System"
participant UI as "Admin UI"
participant REG as "Regulator API"
TX->>DET : Aggregated daily totals
DET-->>REP : Large/structuring flags
REP->>AML : Create filing (STR/SAR/CTR)
AML->>DB : Insert RegulatoryReport + payload/XML
AML->>AUD : Log creation via ForensicAuditService
UI->>REG : Request compliance report
REG->>REP : Generate report (date range)
REP-->>REG : Report payload
REG-->>UI : On-demand report
```

**Diagram sources**
- [regulatory_reporting.py:53-128](file://app/wallet/services/regulatory_reporting.py#L53-L128)
- [aml_regulatory_service.py:306-418](file://app/compliance/aml_regulatory_service.py#L306-L418)
- [forensic_audit.py:257-299](file://app/audit/forensic_audit.py#L257-L299)
- [regulator_api.py:221-258](file://app/wallet/routes/regulator_api.py#L221-L258)

## Detailed Component Analysis

### AML Regulatory Models and Service
- JurisdictionProfile: country-specific thresholds, SLAs, supported report types, identifier schemes, retention years.
- RegulatoryReport: fields for subject, amount/currency, risk_score, narrative, suspicion_formed_at, due_at, filed_at, payload, xml_content.
- CtrAlert: alert_type (ctr/structuring), aggregated_amount, transaction_count, threshold_amount, status.
- RetentionPolicy: resource_type, retention_years, auto_purge, last_reviewed_at, reviewed_by.

Key behaviors:
- create_regulatory_report constructs a structured payload, computes due_at using approved working calendar, persists the report, and generates goAML XML.
- generate_goaml_xml serializes the report into a goAML-style XML document suitable for submission.
- detect_cash_and_structuring aggregates completed transactions per user per day, raises CTR or structuring alerts based on thresholds and bands.

```mermaid
classDiagram
class JurisdictionProfile {
+country_code
+currency_code
+cash_threshold_amount
+str_sla_working_days
+structuring_band_percent
+supported_report_types
+identifier_types
+retention_years
}
class RegulatoryReport {
+public_id
+report_number
+report_type
+status
+subject_type
+subject_identifier
+amount
+currency_code
+risk_score
+narrative
+suspicion_formed_at
+due_at
+payload
+xml_content
}
class CtrAlert {
+public_id
+alert_type
+period_date
+aggregated_amount
+transaction_count
+threshold_amount
+status
}
class RetentionPolicy {
+resource_type
+retention_years
+auto_purge
+is_enabled
+last_reviewed_at
+reviewed_by
}
JurisdictionProfile <.. RegulatoryReport : "jurisdiction_id"
RegulatoryReport <.. CtrAlert : "reported_report_id"
```

**Diagram sources**
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)

**Section sources**
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)
- [aml_regulatory_service.py:306-418](file://app/compliance/aml_regulatory_service.py#L306-L418)

### STR/CTR Generation and Aggregation
- RegulatoryReportingService:
  - generate_str_report: identifies suspicious transactions within a date range, aggregates totals, returns STRReport.
  - generate_ctr_report: identifies large transactions above threshold, returns CTRReport.
  - Internal pattern detection includes structuring (multiple near-threshold transactions) and rapid succession checks.

```mermaid
flowchart TD
Start(["Start"]) --> Period["Resolve start/end dates"]
Period --> Query["Query completed transactions"]
Query --> Group["Group by user and day"]
Group --> Detect{"Patterns?"}
Detect --> |Structuring| MarkS["Mark as structuring"]
Detect --> |Rapid Succession| MarkR["Mark as rapid succession"]
Detect --> |None| Skip["Skip"]
MarkS --> Aggregate["Aggregate totals"]
MarkR --> Aggregate
Skip --> Aggregate
Aggregate --> Build["Build STR/CTR report object"]
Build --> End(["End"])
```

**Diagram sources**
- [regulatory_reporting.py:53-200](file://app/wallet/services/regulatory_reporting.py#L53-L200)

**Section sources**
- [regulatory_reporting.py:43-200](file://app/wallet/services/regulatory_reporting.py#L43-L200)

### Audit Trail Maintenance
- ComprehensiveAudit:
  - FinancialAuditLog: immutable financial transaction logs with balances, fees, exchange rates, risk scores, and review metadata.
  - APIAuditLog: third-party API call tracking with request/response details and latency.
  - DataAccessLog: GDPR-sensitive data access tracking with purpose and legal basis.
  - SecurityEventLog: security event logging with severity and response actions.
  - DataChangeLog: entity change logs with sanitized old/new values and extra_data.
  - AuditService: unified interface routing to appropriate log tables.
- AuditLog model:
  - Canonical immutable audit log with meta JSON, read-only aliases (actor/target_type), and writers that do not commit.

```mermaid
classDiagram
class FinancialAuditLog {
+transaction_id
+transaction_type
+from_user_id
+to_user_id
+amount
+currency
+status
+risk_score
+extra_data
}
class APIAuditLog {
+service_name
+endpoint
+method
+request_id
+correlation_id
+response_status
+response_time_ms
}
class DataAccessLog {
+accessed_by
+subject_user_id
+access_type
+data_category
+purpose
+legal_basis
}
class SecurityEventLog {
+event_type
+severity
+user_id
+ip_address
+description
+action_taken
}
class DataChangeLog {
+entity_type
+entity_id
+operation
+old_value
+new_value
+changed_by
+extra_data
}
class AuditLog {
+user_id
+org_id
+action
+resource_type
+resource_id
+meta
}
FinancialAuditLog --> AuditLog : "related"
APIAuditLog --> AuditLog : "related"
DataAccessLog --> AuditLog : "related"
SecurityEventLog --> AuditLog : "related"
DataChangeLog --> AuditLog : "related"
```

**Diagram sources**
- [comprehensive_audit.py:56-527](file://app/audit/comprehensive_audit.py#L56-L527)
- [models.py:31-182](file://app/audit/models.py#L31-L182)

**Section sources**
- [comprehensive_audit.py:56-527](file://app/audit/comprehensive_audit.py#L56-L527)
- [models.py:31-182](file://app/audit/models.py#L31-L182)

### Forensic Audit and Approval Workflows
- ForensicAuditService:
  - log_attempt: records initiation with actor/effective identity, session, IP, UA, risk score.
  - log_completion: records completion with reviewer, notes, result details.
  - log_blocked: records blocked actions with reason and context.
  - Convenience log_action maps older kwargs to attempt/completion model.
- Admin compliance services:
  - create_compliance_report: creates draft report with number, type, parameters, date range.
  - generate_report_data: populates report data, summary, findings, recommendations, sets status 'generated'.
  - approve_report: sets status 'approved', records approver and timestamp, logs audit action.

```mermaid
sequenceDiagram
participant Caller as "Caller"
participant FAS as "ForensicAuditService"
participant DCL as "DataChangeLog"
participant SEC as "SecurityEventLog"
participant SVC as "Compliance Services"
participant AUD as "AuditLog"
Caller->>FAS : log_attempt(entity, action, details)
FAS->>DCL : insert attempt record
alt high risk
FAS->>SEC : log_event(severity=WARNING)
end
Caller->>FAS : log_completion(audit_id, status, notes)
FAS->>DCL : insert completion record
Caller->>SVC : approve_report(report_id, approved_by)
SVC->>AUD : log_action(action='approve_compliance_report')
```

**Diagram sources**
- [forensic_audit.py:42-299](file://app/audit/forensic_audit.py#L42-L299)
- [services.py:733-815](file://app/admin/compliance/services.py#L733-L815)

**Section sources**
- [forensic_audit.py:39-460](file://app/audit/forensic_audit.py#L39-L460)
- [services.py:733-815](file://app/admin/compliance/services.py#L733-L815)

### Regulatory Submission Formats and Templates
- goAML XML:
  - generate_goaml_xml produces a submission-ready XML document with header, subject, activity, and narrative sections.
- Admin UI:
  - Template lists regulatory filings with report number, type, subject, risk, due date, and status badges.

```mermaid
flowchart TD
A["Create RegulatoryReport"] --> B["Compute due_at via approved calendar"]
B --> C["Persist payload + xml_content"]
C --> D["goAML XML ready for submission"]
```

**Diagram sources**
- [aml_regulatory_service.py:306-418](file://app/compliance/aml_regulatory_service.py#L306-L418)
- [aml_reports.html:1-32](file://templates/admin/compliance/aml_reports.html#L1-L32)

**Section sources**
- [aml_regulatory_service.py:306-418](file://app/compliance/aml_regulatory_service.py#L306-L418)
- [aml_reports.html:1-32](file://templates/admin/compliance/aml_reports.html#L1-L32)

### Data Retention Policies and Compliance Scorecard
- ensure_default_retention_policies seeds default policies for KYC, transaction, regulatory_report, aml_screening, audit_log with 10-year retention.
- get_retention_summary calculates aged records per policy and reports auto_purge settings.
- compliance_scorecard provides program-level maturity snapshot including open CTR alerts, overdue reports, terminated entities, monitoring scenarios, training records, attestations, and retention policies.

```mermaid
flowchart TD
Start(["Start"]) --> Seed["Seed default retention policies"]
Seed --> Summarize["Calculate aged records per policy"]
Summarize --> Scorecard["Produce compliance scorecard"]
Scorecard --> End(["End"])
```

**Diagram sources**
- [aml_regulatory_service.py:662-722](file://app/compliance/aml_regulatory_service.py#L662-L722)

**Section sources**
- [aml_regulatory_service.py:662-722](file://app/compliance/aml_regulatory_service.py#L662-L722)

### Regulator-Facing Reporting Endpoint
- The regulator API route validates timezone and period boundaries, then delegates to a regulator service to generate compliance reports with regulator ID and access code.

```mermaid
sequenceDiagram
participant Client as "Regulator Client"
participant Route as "Regulator API Route"
participant Service as "RegulatorService"
Client->>Route : GET /regulator/report?type&start_date&end_date
Route->>Route : Validate timezone & period
Route->>Service : generate_compliance_report(...)
Service-->>Route : Report payload
Route-->>Client : JSON result
```

**Diagram sources**
- [regulator_api.py:221-258](file://app/wallet/routes/regulator_api.py#L221-L258)

**Section sources**
- [regulator_api.py:221-258](file://app/wallet/routes/regulator_api.py#L221-L258)

## Dependency Analysis
- AML service depends on:
  - JurisdictionProfile for thresholds, SLAs, identifiers, retention.
  - TransactionModel (read-only) for aggregation and detection.
  - Time policy utilities for IANA timezone validation and local day bounds.
- Reporting service depends on:
  - TransactionModel and AccountModel for querying and aggregating transaction data.
- Audit system depends on:
  - AuditLog model and comprehensive log classes.
  - ForensicAuditService integrates with DataChangeLog and SecurityEventLog.
- Admin compliance routes depend on:
  - AML service for retention summaries and report listings.
  - Compliance services for report lifecycle and audit logging.

```mermaid
graph TB
AML["AML Service"] --> JP["JurisdictionProfile"]
AML --> TX["TransactionModel (read-only)"]
AML --> TP["Time Policy Utils"]
RPT["RegulatoryReportingService"] --> TX
RPT --> ACC["AccountModel"]
AUD["ComprehensiveAudit"] --> AL["AuditLog"]
FSA["ForensicAuditService"] --> DCL["DataChangeLog"]
FSA --> SEL["SecurityEventLog"]
ADM["Admin Compliance Routes"] --> AML
ADM --> SVC["Compliance Services"]
SVC --> FSA
```

**Diagram sources**
- [aml_regulatory_service.py:306-418](file://app/compliance/aml_regulatory_service.py#L306-L418)
- [regulatory_reporting.py:43-200](file://app/wallet/services/regulatory_reporting.py#L43-L200)
- [comprehensive_audit.py:56-527](file://app/audit/comprehensive_audit.py#L56-L527)
- [forensic_audit.py:39-460](file://app/audit/forensic_audit.py#L39-L460)
- [routes.py:1530-1541](file://app/admin/compliance/routes.py#L1530-L1541)
- [services.py:733-815](file://app/admin/compliance/services.py#L733-L815)

**Section sources**
- [aml_regulatory_service.py:306-418](file://app/compliance/aml_regulatory_service.py#L306-L418)
- [regulatory_reporting.py:43-200](file://app/wallet/services/regulatory_reporting.py#L43-L200)
- [comprehensive_audit.py:56-527](file://app/audit/comprehensive_audit.py#L56-L527)
- [forensic_audit.py:39-460](file://app/audit/forensic_audit.py#L39-L460)
- [routes.py:1530-1541](file://app/admin/compliance/routes.py#L1530-L1541)
- [services.py:733-815](file://app/admin/compliance/services.py#L733-L815)

## Performance Considerations
- Aggregation queries group by user and day; ensure indexes on created_at and user_id for performance.
- Structuring detection iterates over grouped transactions; consider batching and early exits for large datasets.
- goAML XML generation is lightweight but should be cached if re-generation is frequent.
- Retention summary queries count aged records; use materialized views or scheduled jobs for large tables.
- Forensic audit writes bypass ORM sessions for security events to avoid autoflush warnings; maintain this pattern for high-throughput paths.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Working-day calendar validation:
  - compute_due_date requires an approved working calendar with valid_from/valid_until, working_weekdays, and public_holidays. Missing or invalid configuration raises errors.
- Timezone handling:
  - All timestamps must be timezone-aware; jurisdiction timezone must be a valid IANA name. Local day bounds require correct timezone resolution.
- Retention policies:
  - Ensure default policies are seeded; aged record counts may be zero if no transactions exist before cutoff.
- Audit logging failures:
  - ForensicAuditService catches exceptions and returns False on completion logging errors; check application logs for context.
- Regulator API periods:
  - start_date must be earlier than end_date; invalid timezones or periods return error codes.

**Section sources**
- [aml_regulatory_service.py:148-277](file://app/compliance/aml_regulatory_service.py#L148-L277)
- [aml_regulatory_service.py:662-722](file://app/compliance/aml_regulatory_service.py#L662-L722)
- [forensic_audit.py:117-187](file://app/audit/forensic_audit.py#L117-L187)
- [regulator_api.py:221-258](file://app/wallet/routes/regulator_api.py#L221-L258)

## Conclusion
The platform implements a robust regulatory reporting and audit trail framework aligned with multi-jurisdiction requirements. It supports automated STR/CTR generation, goAML XML submission formatting, comprehensive audit logging, forensic attempt/completion tracking, retention policy management, and regulator-facing reporting endpoints. These components together enable inspection readiness, compliance certification artifacts, and ongoing program governance through scorecards and attestations.

[No sources needed since this section summarizes without analyzing specific files]