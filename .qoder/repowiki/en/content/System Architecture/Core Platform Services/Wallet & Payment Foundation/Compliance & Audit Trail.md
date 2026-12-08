# Compliance & Audit Trail

<cite>
**Referenced Files in This Document**
- [AML_COMPLIANCE_GUIDE.md](file://Readme's/AML_COMPLIANCE_GUIDE.md)
- [aml_service.py](file://app/compliance/aml_service.py)
- [aml_regulatory_models.py](file://app/compliance/aml_regulatory_models.py)
- [aml_regulatory_service.py](file://app/compliance/aml_regulatory_service.py)
- [models.py](file://app/audit/models.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [forensic_audit.py](file://app/audit/forensic_audit.py)
- [routes.py](file://app/admin/compliance/routes.py)
- [models.py](file://app/admin/compliance/models.py)
- [services.py](file://app/admin/compliance/services.py)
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
This document explains the compliance and audit trail capabilities implemented for regulatory adherence, transaction monitoring, and AML/CFT operations. It covers:
- AML screening, suspicious activity detection, and SAR/STR filing workflows
- Jurisdiction-aware thresholds, SLA computation, and reporting formats
- Audit log structure, user action tracking, and transaction provenance
- Data retention policies, privacy requirements, and access controls
- Practical guidance to configure rules, generate reports, and investigate suspicious activities

The system is designed to satisfy FATF recommendations and multiple jurisdictional regimes (Uganda, Kenya, Tanzania, Nigeria, Ghana, South Africa, UK, US, EU), with a default international baseline that smaller markets inherit.

## Project Structure
Compliance and audit functionality spans three main areas:
- AML and regulatory engine under `app/compliance`
- Audit models and forensic services under `app/audit`
- Compliance admin UI routes, models, and services under `app/admin/compliance`

```mermaid
graph TB
subgraph "Compliance"
A["AML Service<br/>screening + monitoring"]
B["Regulatory Models<br/>jurisdictions, reports, alerts"]
C["Regulatory Service<br/>SLA, CTR, scenarios, retention"]
end
subgraph "Audit"
D["AuditLog Model<br/>canonical audit trail"]
E["Comprehensive Audit<br/>financial, API, data access, security"]
F["Forensic Audit Service<br/>attempt vs completion"]
end
subgraph "Admin Compliance"
G["Routes<br/>dashboard, queues, SAR, orgs"]
H["Models<br/>cases, DSR, reports"]
I["Services<br/>case lifecycle, notifications"]
end
A --> B
B --> C
C --> G
G --> H
H --> I
I --> F
F --> E
E --> D
```

**Diagram sources**
- [aml_service.py:1-548](file://app/compliance/aml_service.py#L1-L548)
- [aml_regulatory_models.py:1-300](file://app/compliance/aml_regulatory_models.py#L1-L300)
- [aml_regulatory_service.py:1-723](file://app/compliance/aml_regulatory_service.py#L1-L723)
- [models.py:1-182](file://app/audit/models.py#L1-L182)
- [comprehensive_audit.py:1-800](file://app/audit/comprehensive_audit.py#L1-L800)
- [forensic_audit.py:1-460](file://app/audit/forensic_audit.py#L1-L460)
- [routes.py:1-800](file://app/admin/compliance/routes.py#L1-L800)
- [models.py:1-299](file://app/admin/compliance/models.py#L1-L299)
- [services.py:1-800](file://app/admin/compliance/services.py#L1-L800)

**Section sources**
- [AML_COMPLIANCE_GUIDE.md:1-392](file://Readme's/AML_COMPLIANCE_GUIDE.md#L1-L392)
- [aml_service.py:1-548](file://app/compliance/aml_service.py#L1-L548)
- [aml_regulatory_models.py:1-300](file://app/compliance/aml_regulatory_models.py#L1-L300)
- [aml_regulatory_service.py:1-723](file://app/compliance/aml_regulatory_service.py#L1-L723)
- [models.py:1-182](file://app/audit/models.py#L1-L182)
- [comprehensive_audit.py:1-800](file://app/audit/comprehensive_audit.py#L1-L800)
- [forensic_audit.py:1-460](file://app/audit/forensic_audit.py#L1-L460)
- [routes.py:1-800](file://app/admin/compliance/routes.py#L1-L800)
- [models.py:1-299](file://app/admin/compliance/models.py#L1-L299)
- [services.py:1-800](file://app/admin/compliance/services.py#L1-L800)

## Core Components
- AML Screening and Monitoring
  - User and transaction screening with risk scoring, sanctions/PEP checks, alert generation, and blocking logic for high-risk users.
  - Transaction monitoring aggregates counts and amounts per period and flags high frequency, large totals, and structuring patterns.
- Regulatory Submission and Governance
  - Jurisdiction profiles define thresholds, SLAs, supported report types, identifiers, and retention years.
  - Regulatory reports carry structured payloads, goAML-style XML, due dates computed from approved working calendars, and external references.
  - CTR and structuring detection aggregate completed transactions per user per day and raise alerts when thresholds or bands are breached.
  - Terminated entity registry supports MATCH/VMSS-equivalent screening; organisation KYB captures PEP, UBO, NIN/URSB, and EDD workflow.
  - Scenario calibration and back-testing record precision/recall metrics for TMS governance.
  - Retention policies track aged records by resource type.
- Audit Trail and Forensics
  - Canonical `AuditLog` model stores immutable entries with actor, target, IP, device, and structured meta.
  - Comprehensive audit logs cover financial transactions, third-party API calls, sensitive data access, security events, and data changes.
  - Forensic service records attempt vs completion timestamps, blocked attempts, and provides timelines and pending review queries.

**Section sources**
- [aml_service.py:1-548](file://app/compliance/aml_service.py#L1-L548)
- [aml_regulatory_models.py:1-300](file://app/compliance/aml_regulatory_models.py#L1-L300)
- [aml_regulatory_service.py:1-723](file://app/compliance/aml_regulatory_service.py#L1-L723)
- [models.py:1-182](file://app/audit/models.py#L1-L182)
- [comprehensive_audit.py:1-800](file://app/audit/comprehensive_audit.py#L1-L800)
- [forensic_audit.py:1-460](file://app/audit/forensic_audit.py#L1-L460)

## Architecture Overview
The compliance architecture integrates AML screening, regulatory reporting, and audit trails through clear boundaries:
- AML service performs screening and monitoring and persists results.
- Regulatory service reads wallet transactions read-only, computes SLAs, generates reports and XML, detects CTR/structuring, screens terminated entities, and manages scenario calibration/back-testing and retention summaries.
- Admin compliance routes expose dashboards, queues, SAR filing, and investigation views, backed by case management models and services that notify stakeholders and log forensically.

```mermaid
sequenceDiagram
participant Admin as "Compliance Officer"
participant Routes as "Compliance Routes"
participant RegSvc as "Regulatory Service"
participant Wallet as "TransactionModel (read-only)"
participant DB as "Database"
participant Audit as "Audit / Forensic"
Admin->>Routes : Open AML Queue / SAR Filing
Routes->>RegSvc : create_regulatory_report(...)
RegSvc->>DB : Insert RegulatoryReport + payload
RegSvc->>RegSvc : compute_due_date() using approved calendar
RegSvc->>Wallet : Aggregate completed txns (CTR/structuring)
Wallet-->>RegSvc : Aggregated totals and counts
RegSvc->>DB : Create CtrAlert if threshold/band breached
RegSvc->>RegSvc : generate_goaml_xml(report)
Routes->>Audit : Log attempt/completion via ForensicService
Audit->>DB : Persist DataChangeLog / SecurityEventLog
Routes-->>Admin : Report number, due date, XML ready
```

**Diagram sources**
- [aml_regulatory_service.py:306-379](file://app/compliance/aml_regulatory_service.py#L306-L379)
- [aml_regulatory_service.py:427-506](file://app/compliance/aml_regulatory_service.py#L427-L506)
- [aml_regulatory_service.py:219-276](file://app/compliance/aml_regulatory_service.py#L219-L276)
- [routes.py:669-710](file://app/admin/compliance/routes.py#L669-L710)
- [forensic_audit.py:42-115](file://app/audit/forensic_audit.py#L42-L115)
- [forensic_audit.py:117-187](file://app/audit/forensic_audit.py#L117-L187)

## Detailed Component Analysis

### AML Screening and Monitoring
- Risk classification and alert types are defined for large transactions, high frequency, unusual locations, rounding, structuring, sanctions hits, and PEP matches.
- User screening computes risk score and level based on age, country, sanctions confidence, and PEP confidence, then generates alerts.
- Transaction screening evaluates amount thresholds, rounding, and geographic risk, producing alerts and risk levels.
- Periodic monitoring aggregates transactions per user and period, flags high frequency and total limits, and detects structuring across similar amounts.
- SAR-eligible transactions are queryable by risk level and review status.

```mermaid
flowchart TD
Start(["Start screen_transaction"]) --> AmountCheck["Convert to USD and compare thresholds"]
AmountCheck --> Large{"Exceeds large_transaction_usd?"}
Large --> |Yes| AddLarge["Add risk_score + alerts"]
Large --> |No| RoundingCheck["Check rounded amounts"]
RoundingCheck --> Rounded{"Rounded?"}
Rounded --> |Yes| AddRound["Add risk_score + alerts"]
Rounded --> |No| GeoCheck["Check high-risk country"]
GeoCheck --> HighRisk{"High-risk country?"}
HighRisk --> |Yes| AddGeo["Add risk_score + alerts"]
HighRisk --> |No| LevelCalc["Compute risk_level"]
AddLarge --> LevelCalc
AddRound --> LevelCalc
AddGeo --> LevelCalc
LevelCalc --> Persist["Persist AMLScreeningResult"]
Persist --> End(["End"])
```

**Diagram sources**
- [aml_service.py:164-231](file://app/compliance/aml_service.py#L164-L231)
- [aml_service.py:468-489](file://app/compliance/aml_service.py#L468-L489)

**Section sources**
- [aml_service.py:18-36](file://app/compliance/aml_service.py#L18-L36)
- [aml_service.py:122-162](file://app/compliance/aml_service.py#L122-L162)
- [aml_service.py:164-231](file://app/compliance/aml_service.py#L164-L231)
- [aml_service.py:233-313](file://app/compliance/aml_service.py#L233-L313)
- [aml_service.py:315-373](file://app/compliance/aml_service.py#L315-L373)
- [aml_service.py:375-418](file://app/compliance/aml_service.py#L375-L418)
- [aml_service.py:420-444](file://app/compliance/aml_service.py#L420-L444)
- [aml_service.py:446-460](file://app/compliance/aml_service.py#L446-L460)
- [aml_service.py:462-489](file://app/compliance/aml_service.py#L462-L489)
- [aml_service.py:491-512](file://app/compliance/aml_service.py#L491-L512)

### Regulatory Reporting and SLA Computation
- Jurisdiction profiles define cash thresholds, currency points, STR/SAR SLA in working days, structuring band percent, supported report types, identifier schemes, and retention years.
- Working-day SLA calculation requires an approved calendar with explicit source, approver, approval date, version, valid coverage, working weekdays, and public holidays.
- Regulatory reports include structured payload, due date, jurisdiction metadata, and generated goAML-style XML.
- CTR and structuring detection aggregates completed transactions per user per day and raises alerts when thresholds or bands are breached.
- Terminated entity screening checks registration numbers and national IDs against active entries.
- Scenario evaluation and back-testing record scored transactions and alert yields for QA.
- Retention summary counts aged records per policy.

```mermaid
flowchart TD
Start(["create_regulatory_report"]) --> ResolveJur["Resolve jurisdiction profile"]
ResolveJur --> Calendar["Load approved working calendar"]
Calendar --> DueDate["compute_due_date(suspicion_formed_at, str_sla_working_days)"]
DueDate --> Payload["Build structured payload + due calendar"]
Payload --> Save["Insert RegulatoryReport"]
Save --> XML["generate_goaml_xml(report)"]
XML --> Commit["Commit and return report"]
```

**Diagram sources**
- [aml_regulatory_service.py:306-379](file://app/compliance/aml_regulatory_service.py#L306-L379)
- [aml_regulatory_service.py:219-276](file://app/compliance/aml_regulatory_service.py#L219-L276)
- [aml_regulatory_service.py:382-417](file://app/compliance/aml_regulatory_service.py#L382-L417)

**Section sources**
- [aml_regulatory_models.py:33-69](file://app/compliance/aml_regulatory_models.py#L33-L69)
- [aml_regulatory_models.py:71-118](file://app/compliance/aml_regulatory_models.py#L71-L118)
- [aml_regulatory_models.py:120-145](file://app/compliance/aml_regulatory_models.py#L120-L145)
- [aml_regulatory_models.py:147-172](file://app/compliance/aml_regulatory_models.py#L147-L172)
- [aml_regulatory_models.py:174-201](file://app/compliance/aml_regulatory_models.py#L174-L201)
- [aml_regulatory_models.py:203-223](file://app/compliance/aml_regulatory_models.py#L203-L223)
- [aml_regulatory_models.py:225-240](file://app/compliance/aml_regulatory_models.py#L225-L240)
- [aml_regulatory_models.py:243-255](file://app/compliance/aml_regulatory_models.py#L243-L255)
- [aml_regulatory_models.py:257-279](file://app/compliance/aml_regulatory_models.py#L257-L279)
- [aml_regulatory_models.py:282-299](file://app/compliance/aml_regulatory_models.py#L282-L299)
- [aml_regulatory_service.py:87-114](file://app/compliance/aml_regulatory_service.py#L87-L114)
- [aml_regulatory_service.py:117-142](file://app/compliance/aml_regulatory_service.py#L117-L142)
- [aml_regulatory_service.py:148-216](file://app/compliance/aml_regulatory_service.py#L148-L216)
- [aml_regulatory_service.py:219-276](file://app/compliance/aml_regulatory_service.py#L219-L276)
- [aml_regulatory_service.py:300-379](file://app/compliance/aml_regulatory_service.py#L300-L379)
- [aml_regulatory_service.py:382-417](file://app/compliance/aml_regulatory_service.py#L382-L417)
- [aml_regulatory_service.py:427-506](file://app/compliance/aml_regulatory_service.py#L427-L506)
- [aml_regulatory_service.py:512-563](file://app/compliance/aml_regulatory_service.py#L512-L563)
- [aml_regulatory_service.py:569-608](file://app/compliance/aml_regulatory_service.py#L569-L608)
- [aml_regulatory_service.py:614-656](file://app/compliance/aml_regulatory_service.py#L614-L656)
- [aml_regulatory_service.py:662-723](file://app/compliance/aml_regulatory_service.py#L662-L723)

### Compliance Case Management and SAR Filing
- Compliance cases track KYC/KYB reviews, AML alerts, payouts, data requests, license reviews, and escalations with SLA timers and priority-based deadlines.
- Case lifecycle includes creation, assignment, status updates, escalation, info requests, closure, reopening, notes, and history.
- SAR filing creates internal regulatory filings separate from moderation escalations; open AML alerts can be reviewed and filed.
- Organisation KYB queue and view support verification documents and reupload requests.

```mermaid
classDiagram
class ComplianceCase {
+public_id
+case_number
+case_type
+title
+description
+status
+priority
+user_id
+organisation_id
+kyc_id
+payout_id
+flag_id
+assigned_to
+assigned_at
+escalated_from
+escalated_at
+escalation_reason
+sla_due_at
+sla_priority
+resolution
+resolved_at
+resolved_by
+created_at
+created_by
+updated_at
}
class ComplianceCaseNote {
+public_id
+case_id
+author_id
+action
+kind
+content
+created_at
+updated_at
+is_deleted
+deleted_at
}
class DataSubjectRequest {
+public_id
+request_number
+request_type
+status
+user_id
+requester_email
+requester_name
+request_details
+data_categories
+scope
+identity_verified
+verification_method
+verified_at
+verified_by
+assigned_to
+assigned_at
+response
+response_data
+completed_at
+rejection_reason
+legal_basis
+exemption_applied
+exemption_reason
+sla_due_at
+created_at
+created_by
+updated_at
}
class ComplianceReport {
+public_id
+report_number
+report_type
+title
+description
+parameters
+date_range_start
+date_range_end
+report_data
+summary
+findings
+recommendations
+status
+file_path
+file_format
+file_size
+reviewed_by
+reviewed_at
+approved_by
+approved_at
+distributed_to
+distributed_at
+created_at
+created_by
+updated_at
}
ComplianceCase "1" o-- "*" ComplianceCaseNote : "has many notes"
```

**Diagram sources**
- [models.py:70-129](file://app/admin/compliance/models.py#L70-L129)
- [models.py:131-173](file://app/admin/compliance/models.py#L131-L173)
- [models.py:175-237](file://app/admin/compliance/models.py#L175-L237)
- [models.py:239-295](file://app/admin/compliance/models.py#L239-L295)

**Section sources**
- [routes.py:61-114](file://app/admin/compliance/routes.py#L61-L114)
- [routes.py:117-170](file://app/admin/compliance/routes.py#L117-L170)
- [routes.py:173-224](file://app/admin/compliance/routes.py#L173-L224)
- [routes.py:258-427](file://app/admin/compliance/routes.py#L258-L427)
- [routes.py:460-587](file://app/admin/compliance/routes.py#L460-L587)
- [routes.py:590-612](file://app/admin/compliance/routes.py#L590-L612)
- [routes.py:615-645](file://app/admin/compliance/routes.py#L615-L645)
- [routes.py:648-666](file://app/admin/compliance/routes.py#L648-L666)
- [routes.py:669-710](file://app/admin/compliance/routes.py#L669-L710)
- [routes.py:713-751](file://app/admin/compliance/routes.py#L713-L751)
- [routes.py:754-781](file://app/admin/compliance/routes.py#L754-L781)
- [routes.py:784-800](file://app/admin/compliance/routes.py#L784-L800)
- [models.py:70-129](file://app/admin/compliance/models.py#L70-L129)
- [models.py:131-173](file://app/admin/compliance/models.py#L131-L173)
- [models.py:175-237](file://app/admin/compliance/models.py#L175-L237)
- [models.py:239-295](file://app/admin/compliance/models.py#L239-L295)
- [services.py:20-121](file://app/admin/compliance/services.py#L20-L121)
- [services.py:123-167](file://app/admin/compliance/services.py#L123-L167)
- [services.py:169-232](file://app/admin/compliance/services.py#L169-L232)
- [services.py:234-299](file://app/admin/compliance/services.py#L234-L299)
- [services.py:301-339](file://app/admin/compliance/services.py#L301-L339)
- [services.py:341-380](file://app/admin/compliance/services.py#L341-L380)
- [services.py:382-422](file://app/admin/compliance/services.py#L382-L422)
- [services.py:424-492](file://app/admin/compliance/services.py#L424-L492)
- [services.py:495-703](file://app/admin/compliance/services.py#L495-L703)
- [services.py:706-800](file://app/admin/compliance/services.py#L706-L800)

### Audit Log Structure and Forensic Tracking
- The canonical `AuditLog` model stores immutable entries with actor/target identity, IP, device, and structured meta. Writers do not commit; callers own transactions.
- Comprehensive audit logs capture financial transactions, third-party API calls, sensitive data access, security events, and data changes with indexes and sanitization.
- Forensic service records attempt vs completion timestamps, blocked attempts, and provides timelines and pending review queries.

```mermaid
classDiagram
class AuditLog {
+user_id
+org_id
+action
+resource_type
+resource_id
+ip_address
+user_agent
+device_id
+meta
+actor
+actor_id
+target_type
+target_id
+changes
+correlation_id
+log(...)
+log_instance(...)
+recent_audits(...)
}
class FinancialAuditLog {
+transaction_id
+transaction_type
+from_user_id
+to_user_id
+organisation_id
+amount
+currency
+exchange_rate
+original_amount
+original_currency
+fee_amount
+fee_currency
+from_balance_before
+from_balance_after
+to_balance_before
+to_balance_after
+status
+payment_method
+payment_provider
+external_reference
+risk_score
+aml_flagged
+requires_review
+reviewed_by
+reviewed_at
+ip_address
+user_agent
+device_fingerprint
+geolocation
+initiated_by
+approved_by
+extra_data
+completed_at
+log_transaction(...)
}
class APIAuditLog {
+service_name
+endpoint
+method
+request_id
+correlation_id
+request_payload
+request_headers
+response_status
+response_body
+response_time_ms
+status
+error_message
+retry_count
+api_key_used
+ip_address
+initiated_by
+log_api_call(...)
}
class DataAccessLog {
+accessed_by
+subject_user_id
+access_type
+data_category
+resource_type
+resource_id
+fields_accessed
+purpose
+legal_basis
+ip_address
+user_agent
+log_access(...)
}
class SecurityEventLog {
+event_type
+severity
+user_id
+ip_address
+user_agent
+description
+extra_data
+action_taken
+handled_by
+handled_at
+log_event(...)
}
class DataChangeLog {
+public_id
+entity_type
+entity_id
+operation
+old_value
+new_value
+changed_by
+ip_address
+user_agent
+extra_data
+log_change(...)
}
FinancialAuditLog <|-- APIAuditLog
FinancialAuditLog <|-- DataAccessLog
FinancialAuditLog <|-- SecurityEventLog
FinancialAuditLog <|-- DataChangeLog
```

**Diagram sources**
- [models.py:31-182](file://app/audit/models.py#L31-L182)
- [comprehensive_audit.py:56-177](file://app/audit/comprehensive_audit.py#L56-L177)
- [comprehensive_audit.py:184-265](file://app/audit/comprehensive_audit.py#L184-L265)
- [comprehensive_audit.py:272-338](file://app/audit/comprehensive_audit.py#L272-L338)
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)

**Section sources**
- [models.py:31-182](file://app/audit/models.py#L31-L182)
- [comprehensive_audit.py:56-177](file://app/audit/comprehensive_audit.py#L56-L177)
- [comprehensive_audit.py:184-265](file://app/audit/comprehensive_audit.py#L184-L265)
- [comprehensive_audit.py:272-338](file://app/audit/comprehensive_audit.py#L272-L338)
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)
- [forensic_audit.py:42-115](file://app/audit/forensic_audit.py#L42-L115)
- [forensic_audit.py:117-187](file://app/audit/forensic_audit.py#L117-L187)
- [forensic_audit.py:189-254](file://app/audit/forensic_audit.py#L189-L254)
- [forensic_audit.py:256-299](file://app/audit/forensic_audit.py#L256-L299)
- [forensic_audit.py:301-335](file://app/audit/forensic_audit.py#L301-L335)
- [forensic_audit.py:337-378](file://app/audit/forensic_audit.py#L337-L378)
- [forensic_audit.py:380-428](file://app/audit/forensic_audit.py#L380-L428)
- [forensic_audit.py:430-460](file://app/audit/forensic_audit.py#L430-L460)

## Dependency Analysis
- AML service depends on user and transaction models for screening and monitoring.
- Regulatory service depends on jurisdiction profiles, wallet transactions (read-only), and persistence of reports/alerts/scenarios/back-tests/retention policies.
- Admin compliance routes depend on KYC, fraud alerts, transactions, organisations, and compliance models/services.
- Services integrate notifications and forensic audit logging.

```mermaid
graph LR
AML["AML Service"] --> TXN["TransactionModel"]
AML --> USER["User"]
REG["Regulatory Service"] --> JUR["JurisdictionProfile"]
REG --> TXN
REG --> REP["RegulatoryReport"]
REG --> CTR["CtrAlert"]
REG --> SCEN["MonitoringScenario"]
REG --> BT["AmlBacktestRun"]
REG --> RET["RetentionPolicy"]
ROUTES["Compliance Routes"] --> ALERTS["FraudAlert"]
ROUTES --> CASES["ComplianceCase"]
ROUTES --> REPORTS["ComplianceReport"]
SERVICES["Compliance Services"] --> FORENSIC["ForensicAuditService"]
FORENSIC --> CHG["DataChangeLog"]
FORENSIC --> SEC["SecurityEventLog"]
```

**Diagram sources**
- [aml_service.py:122-162](file://app/compliance/aml_service.py#L122-L162)
- [aml_service.py:233-313](file://app/compliance/aml_service.py#L233-L313)
- [aml_regulatory_service.py:117-142](file://app/compliance/aml_regulatory_service.py#L117-L142)
- [aml_regulatory_service.py:306-379](file://app/compliance/aml_regulatory_service.py#L306-L379)
- [aml_regulatory_service.py:427-506](file://app/compliance/aml_regulatory_service.py#L427-L506)
- [aml_regulatory_service.py:614-656](file://app/compliance/aml_regulatory_service.py#L614-L656)
- [aml_regulatory_service.py:662-723](file://app/compliance/aml_regulatory_service.py#L662-L723)
- [routes.py:460-587](file://app/admin/compliance/routes.py#L460-L587)
- [services.py:20-121](file://app/admin/compliance/services.py#L20-L121)
- [forensic_audit.py:42-115](file://app/audit/forensic_audit.py#L42-L115)

**Section sources**
- [aml_service.py:122-162](file://app/compliance/aml_service.py#L122-L162)
- [aml_service.py:233-313](file://app/compliance/aml_service.py#L233-L313)
- [aml_regulatory_service.py:117-142](file://app/compliance/aml_regulatory_service.py#L117-L142)
- [aml_regulatory_service.py:306-379](file://app/compliance/aml_regulatory_service.py#L306-L379)
- [aml_regulatory_service.py:427-506](file://app/compliance/aml_regulatory_service.py#L427-L506)
- [aml_regulatory_service.py:614-656](file://app/compliance/aml_regulatory_service.py#L614-L656)
- [aml_regulatory_service.py:662-723](file://app/compliance/aml_regulatory_service.py#L662-L723)
- [routes.py:460-587](file://app/admin/compliance/routes.py#L460-L587)
- [services.py:20-121](file://app/admin/compliance/services.py#L20-L121)
- [forensic_audit.py:42-115](file://app/audit/forensic_audit.py#L42-L115)

## Performance Considerations
- Use pagination and indexed filters for AML queue, KYC queue, and case lists to avoid heavy scans.
- Keep CTR/structuring detection read-only on wallet transactions; group by user and day within jurisdiction time bounds.
- Avoid storing secrets or full PII in audit meta; sanitize sensitive fields in change logs.
- Prefer bulk operations for back-testing and retention summaries; ensure indexes exist on created_at, status, and foreign keys.
- Validate jurisdiction calendars and timezone inputs early to fail closed rather than perform expensive invalid computations.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Missing jurisdiction or timezone: Ensure an active jurisdiction profile exists and its timezone is valid; SLA computation will fail without it.
- Approved calendar configuration errors: Verify the AML_APPROVED_WORKING_CALENDARS entry has approval flag, source, approver, approval date, version, valid_from, valid_until, working_weekdays, and public_holidays.
- CTR/structuring alerts not raised: Confirm jurisdiction thresholds and structuring band percent; ensure completed transactions fall within the jurisdiction’s local day bounds.
- SAR filing issues: Check title/description presence and report type; verify compliance roles have access to SAR filing route.
- Audit log failures: Ensure writers do not commit inside audit methods; caller must manage transactions. Sanitize sensitive fields before persisting.
- Forensic timeline gaps: Confirm attempt and completion calls use the same audit_id; check extra_data fields for correlation_id and timestamps.

**Section sources**
- [aml_regulatory_service.py:148-216](file://app/compliance/aml_regulatory_service.py#L148-L216)
- [aml_regulatory_service.py:219-276](file://app/compliance/aml_regulatory_service.py#L219-L276)
- [aml_regulatory_service.py:427-506](file://app/compliance/aml_regulatory_service.py#L427-L506)
- [routes.py:669-710](file://app/admin/compliance/routes.py#L669-L710)
- [models.py:106-142](file://app/audit/models.py#L106-L142)
- [comprehensive_audit.py:455-517](file://app/audit/comprehensive_audit.py#L455-L517)
- [forensic_audit.py:42-115](file://app/audit/forensic_audit.py#L42-L115)
- [forensic_audit.py:117-187](file://app/audit/forensic_audit.py#L117-L187)

## Conclusion
The platform implements a robust AML and compliance framework aligned with FATF recommendations and multiple jurisdictions. Key strengths include jurisdiction-aware thresholds, SLA computation with approved calendars, goAML-style XML generation, CTR/structuring detection, terminated-entity screening, scenario calibration/back-testing, and comprehensive audit trails with forensic attempt/completion tracking. To reach full audit readiness, connect live sanctions/PEP feeds, automate CTR scheduling, implement FIU submission transport, enforce tipping-off controls, and maintain training/attestation records.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Practical Examples

- Setting up compliance rules
  - Seed jurisdictions and verify defaults.
  - Configure monitoring scenarios with categories, weights, and thresholds.
  - Run back-tests over historical windows and record metrics.

- Generating audit reports
  - Create compliance reports with parameters and date ranges.
  - Generate structured data, summaries, findings, and recommendations.
  - Approve and distribute reports as needed.

- Investigating suspicious activities
  - Review AML queue for high-risk transactions and pattern alerts.
  - Inspect user audit profiles and related compliance cases.
  - File SARs from open AML alerts and track due dates.

- Data retention and privacy
  - Ensure retention policies are enabled for KYC, transactions, reports, screening, and audit logs.
  - Sanitize sensitive fields in change logs and avoid storing secrets in audit meta.
  - Track data access with legal basis and purpose for GDPR alignment.

- Access controls
  - Compliance routes require roles such as compliance_officer, admin, super_admin, or owner.
  - KYC actions and organisation reviews are role-gated and logged forensically.

**Section sources**
- [aml_regulatory_service.py:87-114](file://app/compliance/aml_regulatory_service.py#L87-L114)
- [aml_regulatory_service.py:614-656](file://app/compliance/aml_regulatory_service.py#L614-L656)
- [aml_regulatory_service.py:662-723](file://app/compliance/aml_regulatory_service.py#L662-L723)
- [services.py:706-800](file://app/admin/compliance/services.py#L706-L800)
- [routes.py:460-587](file://app/admin/compliance/routes.py#L460-L587)
- [routes.py:669-710](file://app/admin/compliance/routes.py#L669-L710)
- [comprehensive_audit.py:455-517](file://app/audit/comprehensive_audit.py#L455-L517)
- [models.py:106-142](file://app/audit/models.py#L106-L142)