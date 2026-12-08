# Compliance & Audit Tools

<cite>
**Referenced Files in This Document**
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [forensic_audit.py](file://app/audit/forensic_audit.py)
- [models.py](file://app/audit/models.py)
- [aml_service.py](file://app/compliance/aml_service.py)
- [aml_regulatory_models.py](file://app/compliance/aml_regulatory_models.py)
- [aml_regulatory_service.py](file://app/compliance/aml_regulatory_service.py)
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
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
This document describes the Compliance & Audit subsystems that provide regulatory compliance, forensic auditing, and security event tracking across the platform. It covers:
- Immutable audit logging for administrative actions, security events, and compliance activities with user attribution and timestamps
- AML (Anti-Money Laundering) transaction monitoring, suspicious activity detection, and regulatory reporting
- KYC/KYB verification audit trails and compliance status tracking for individuals and organizations
- Data retention policies and archival procedures aligned to jurisdictional requirements
- Compliance reporting generation and automated filing capabilities
- Security event correlation and pattern detection
- Export functionality for audit trails and compliance reports
- Integration points with external compliance services and breach notification workflows

The design is international by default: jurisdictions define thresholds, SLAs, supported report types, identifier schemes, and retention periods. The system ships with FATF-aligned baselines and country-specific overrides.

## Project Structure
Compliance and audit capabilities are organized into focused modules:
- Audit domain: immutable logs, comprehensive audit service, and forensic attempt/completion tracking
- AML domain: screening, transaction monitoring, regulatory models, and regulatory service
- KYC/KYB: tiered identity verification, limits enforcement, and compliance decorators
- Jurisdiction configuration: profiles, SLA computation, CTR/structuring detection, terminated-entity screening, scenario calibration, retention policies

```mermaid
graph TB
subgraph "Audit"
A1["AuditLog<br/>immutable trail"]
A2["FinancialAuditLog<br/>financial transactions"]
A3["APIAuditLog<br/>third-party calls"]
A4["DataAccessLog<br/>GDPR access"]
A5["SecurityEventLog<br/>security events"]
A6["DataChangeLog<br/>entity changes"]
A7["AuditService<br/>unified interface"]
A8["ForensicAuditService<br/>attempt/completion"]
end
subgraph "AML"
M1["JurisdictionProfile"]
M2["RegulatoryReport"]
M3["CtrAlert"]
M4["TerminatedEntity"]
M5["OrganisationAmlProfile"]
M6["MonitoringScenario"]
M7["RetentionPolicy"]
S1["AMLScreeningResult"]
S2["AMLTransactionMonitor"]
S3["AMLService"]
S4["AML Regulatory Service"]
end
subgraph "KYC/KYB"
K1["KYC Tier Engine"]
K2["Limits Enforcement"]
K3["KYB Status"]
end
A7 --> A1
A7 --> A2
A7 --> A3
A7 --> A4
A7 --> A5
A7 --> A6
A8 --> A6
A8 --> A5
S3 --> S1
S3 --> S2
S4 --> M1
S4 --> M2
S4 --> M3
S4 --> M4
S4 --> M5
S4 --> M6
S4 --> M7
K1 --> K2
K1 --> K3
```

**Diagram sources**
- [comprehensive_audit.py:56-518](file://app/audit/comprehensive_audit.py#L56-L518)
- [forensic_audit.py:39-300](file://app/audit/forensic_audit.py#L39-L300)
- [models.py:31-182](file://app/audit/models.py#L31-L182)
- [aml_service.py:38-120](file://app/compliance/aml_service.py#L38-L120)
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)
- [aml_regulatory_service.py:33-115](file://app/compliance/aml_regulatory_service.py#L33-L115)
- [kyc_compliance.py:105-146](file://app/auth/kyc_compliance.py#L105-L146)

**Section sources**
- [comprehensive_audit.py:1-518](file://app/audit/comprehensive_audit.py#L1-L518)
- [forensic_audit.py:1-300](file://app/audit/forensic_audit.py#L1-L300)
- [models.py:1-182](file://app/audit/models.py#L1-L182)
- [aml_service.py:1-120](file://app/compliance/aml_service.py#L1-L120)
- [aml_regulatory_models.py:1-300](file://app/compliance/aml_regulatory_models.py#L1-L300)
- [aml_regulatory_service.py:1-115](file://app/compliance/aml_regulatory_service.py#L1-L115)
- [kyc_compliance.py:1-146](file://app/auth/kyc_compliance.py#L1-L146)

## Core Components
- AuditLog: canonical immutable audit trail with actor/target aliases and structured meta
- Comprehensive audit models: financial, API, data access, security event, and data change logs
- AuditService: unified interface routing to appropriate log tables
- ForensicAuditService: attempt vs completion tracking with risk scoring and security event cross-log
- AML screening and monitoring: sanctions/PEP checks, transaction monitoring, alerts
- Regulatory models and service: jurisdiction profiles, STR/SAR/CTR/IWTR/TFR filings, SLA due dates, goAML XML, CTR/structuring detection, terminated-entity screening, scenario calibration, retention policies
- KYC/KYB tier engine: requirement aggregation, limits enforcement, decorators for access control

Key responsibilities:
- Immutable, time-stamped, user-attributed records for all sensitive operations
- Jurisdiction-aware thresholds, SLAs, and retention
- Pattern detection and alert triage with audit linkage
- Exportable, submission-ready reporting artifacts

**Section sources**
- [models.py:31-182](file://app/audit/models.py#L31-L182)
- [comprehensive_audit.py:56-518](file://app/audit/comprehensive_audit.py#L56-L518)
- [forensic_audit.py:39-300](file://app/audit/forensic_audit.py#L39-L300)
- [aml_service.py:38-120](file://app/compliance/aml_service.py#L38-L120)
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)
- [aml_regulatory_service.py:300-380](file://app/compliance/aml_regulatory_service.py#L300-L380)
- [kyc_compliance.py:105-146](file://app/auth/kyc_compliance.py#L105-L146)

## Architecture Overview
The compliance architecture layers auditability, detection, and governance:
- Audit layer captures every critical action and change with immutable records
- AML layer screens users and transactions, monitors patterns, and generates regulatory filings
- KYC/KYB layer enforces tiered access and limits, integrating with KYB for corporate accounts
- Jurisdiction configuration drives thresholds, SLAs, identifiers, and retention

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Compliance Route"
participant KYC as "KYC Tier Engine"
participant AML as "AMLService"
participant Reg as "AML Regulatory Service"
participant Audit as "AuditService"
participant DB as "Database"
Client->>Route : Request requiring KYC/AML
Route->>KYC : calculate_kyc_tier()
KYC-->>Route : tier + limits
Route->>AML : screen_user()/screen_transaction()
AML-->>Route : risk_level + alerts
Route->>Reg : create_regulatory_report() or detect_cash_and_structuring()
Reg-->>Route : report/alert
Route->>Audit : log_attempt()/log_completion()
Audit->>DB : persist immutable records
Route-->>Client : response with compliance outcome
```

**Diagram sources**
- [kyc_compliance.py:233-376](file://app/auth/kyc_compliance.py#L233-L376)
- [aml_service.py:122-231](file://app/compliance/aml_service.py#L122-L231)
- [aml_regulatory_service.py:306-380](file://app/compliance/aml_regulatory_service.py#L306-L380)
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)
- [forensic_audit.py:42-115](file://app/audit/forensic_audit.py#L42-L115)

## Detailed Component Analysis

### Audit Logging System
- AuditLog: canonical immutable trail with read-only aliases for actor/target and structured meta; writers do not commit, caller owns transaction
- FinancialAuditLog: per-transaction immutability with balances, fees, exchange rates, risk score, AML flags, geolocation, and indexes for reconciliation
- APIAuditLog: third-party call tracking with sanitized payloads, latency, retries, and status enums
- DataAccessLog: GDPR-style access logging with subject, accessor, purpose, legal basis, and fields accessed
- SecurityEventLog: severity-classified events with action taken and handler metadata
- DataChangeLog: entity-level change tracking with redaction of sensitive fields and public_id for IDGuard compliance
- AuditService: unified interface mapping legacy parameters and enum values to underlying loggers
- ForensicAuditService: attempt vs completion lifecycle with correlation IDs, session context, risk scoring, and security event cross-log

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
+fee_amount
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
class AuditService {
+financial(...)
+api_call(...)
+data_access(...)
+security(...)
+data_change(...)
+compliance(...)
+log_role_change(...)
+log_role_management_action(...)
+get_recent_role_changes(...)
+get_role_management_audit_log(...)
}
AuditService --> FinancialAuditLog : "routes"
AuditService --> APIAuditLog : "routes"
AuditService --> DataAccessLog : "routes"
AuditService --> SecurityEventLog : "routes"
AuditService --> DataChangeLog : "routes"
```

**Diagram sources**
- [models.py:31-182](file://app/audit/models.py#L31-L182)
- [comprehensive_audit.py:56-518](file://app/audit/comprehensive_audit.py#L56-L518)

**Section sources**
- [models.py:31-182](file://app/audit/models.py#L31-L182)
- [comprehensive_audit.py:56-518](file://app/audit/comprehensive_audit.py#L56-L518)

### Forensic Audit and Attempt/Completion Tracking
- Attempts are recorded with actor/effective identity, IP, user agent, session, and optional risk score
- Completions update the same audit chain with reviewed_by, review notes, result details, and timestamps
- Blocked attempts are logged with reason and effective identity
- High-risk attempts trigger SecurityEventLog entries
- Timeline queries aggregate attempt/completion/blocked records for an entity

```mermaid
flowchart TD
Start(["Action Initiated"]) --> Attempt["ForensicAuditService.log_attempt()"]
Attempt --> RecordAttempt["DataChangeLog.operation = attempt_<action><br/>extra_data.status=pending"]
RecordAttempt --> RiskCheck{"risk_score > 70?"}
RiskCheck --> |Yes| LogSecurity["SecurityEventLog.log_event(severity=WARNING)"]
RiskCheck --> |No| Proceed["Proceed to execution"]
Proceed --> Completion["ForensicAuditService.log_completion()"]
Completion --> RecordCompletion["DataChangeLog.operation=completion<br/>extra_data.status=completed"]
RecordCompletion --> End(["Timeline Available"])
LogSecurity --> End
```

**Diagram sources**
- [forensic_audit.py:42-115](file://app/audit/forensic_audit.py#L42-L115)
- [forensic_audit.py:117-188](file://app/audit/forensic_audit.py#L117-L188)
- [forensic_audit.py:189-254](file://app/audit/forensic_audit.py#L189-L254)

**Section sources**
- [forensic_audit.py:42-300](file://app/audit/forensic_audit.py#L42-L300)

### AML Transaction Monitoring and Screening
- AMLScreeningResult stores user/transaction screening results including sanctions and PEP checks, risk factors, and alerts
- AMLTransactionMonitor aggregates daily/weekly/monthly statistics and flags high frequency, large amounts, rounding, and structuring
- AMLService provides screen_user(), screen_transaction(), monitor_user_transactions(), and SAR-eligible transaction retrieval
- Decorator require_aml_screening enforces periodic screening and blocks high-risk users

```mermaid
sequenceDiagram
participant TX as "Transaction Flow"
participant AML as "AMLService"
participant DB as "Database"
TX->>AML : screen_transaction(user_id, transaction_data)
AML->>DB : insert AMLScreeningResult
AML->>AML : amount checks, rounding, geography
AML->>DB : update risk_score, alerts_triggered
AML-->>TX : AMLScreeningResult(risk_level, alerts)
```

**Diagram sources**
- [aml_service.py:38-120](file://app/compliance/aml_service.py#L38-L120)
- [aml_service.py:164-231](file://app/compliance/aml_service.py#L164-L231)
- [aml_service.py:233-313](file://app/compliance/aml_service.py#L233-L313)
- [aml_service.py:515-548](file://app/compliance/aml_service.py#L515-L548)

**Section sources**
- [aml_service.py:38-313](file://app/compliance/aml_service.py#L38-L313)
- [aml_service.py:515-548](file://app/compliance/aml_service.py#L515-L548)

### KYC/KYB Verification Audit Trails and Compliance Status
- KYC tier calculation aggregates verified documents across all records, honors owner-configurable toggles, and computes fulfillment percentage
- Scope aggregation harmonizes national ID, biometric, address, tax, and financial evidence
- Limits enforcement uses account jurisdiction calendar to compute daily/monthly usage and remaining allowances
- Decorators enforce minimum KYC tiers and amount-based checks, logging blocked attempts via AuditService.security()
- Corporate tier integrates with OrganisationKYBService to map KYB steps to Tier 5 requirements

```mermaid
flowchart TD
Enter(["calculate_kyc_tier(user_identifier)"]) --> Resolve["Resolve user by id or public_id"]
Resolve --> Profile["Load UserProfile"]
Profile --> Verification["Load latest IndividualVerification or manual KycRecord"]
Verification --> Scope["_aggregate_kyc_scope(user_id)"]
Scope --> Tiers["Evaluate TIER_2..TIER_5 against enabled requirements"]
Tiers --> Limits["get_limits_for_tier(tier)"]
Limits --> Usage["Compute daily/monthly usage using account jurisdiction calendar"]
Usage --> Result(["Return tier, missing_requirements, limits, activities_restricted"])
```

**Diagram sources**
- [kyc_compliance.py:233-376](file://app/auth/kyc_compliance.py#L233-L376)
- [kyc_compliance.py:410-486](file://app/auth/kyc_compliance.py#L410-L486)
- [kyc_compliance.py:489-633](file://app/auth/kyc_compliance.py#L489-L633)
- [kyc_compliance.py:682-753](file://app/auth/kyc_compliance.py#L682-L753)

**Section sources**
- [kyc_compliance.py:233-376](file://app/auth/kyc_compliance.py#L233-L376)
- [kyc_compliance.py:410-486](file://app/auth/kyc_compliance.py#L410-L486)
- [kyc_compliance.py:489-633](file://app/auth/kyc_compliance.py#L489-L633)
- [kyc_compliance.py:682-753](file://app/auth/kyc_compliance.py#L682-L753)

### Regulatory Reporting and Automated Filing
- JurisdictionProfile defines thresholds, SLAs, supported report types, identifier schemes, and retention years
- RegulatoryReport stores structured payload and generated goAML-style XML ready for FIU submission
- create_regulatory_report() computes due_at using approved working-day calendar and persists payload/XML
- generate_goaml_xml() serializes report header, subject, activity, and narrative
- detect_cash_and_structuring() aggregates completed transactions per user per day and raises CTR/structuring alerts
- TerminatedEntity registry supports MATCH/VMSS-equivalent screening via screen_organisation()
- RetentionPolicy tracks resource-type retention and auto-purge settings; get_retention_summary() reports aged records

```mermaid
sequenceDiagram
participant Comp as "Compliance Officer"
participant Reg as "AML Regulatory Service"
participant Jur as "JurisdictionProfile"
participant DB as "Database"
Comp->>Reg : create_regulatory_report(report_type, subject, ...)
Reg->>Jur : get_jurisdiction(country_code)
Reg->>Reg : compute_due_date(suspicion_formed_at, str_sla_working_days)
Reg->>DB : insert RegulatoryReport(payload, xml_content)
Reg-->>Comp : RegulatoryReport(due_at, report_number)
```

**Diagram sources**
- [aml_regulatory_models.py:33-118](file://app/compliance/aml_regulatory_models.py#L33-L118)
- [aml_regulatory_service.py:300-380](file://app/compliance/aml_regulatory_service.py#L300-L380)
- [aml_regulatory_service.py:427-506](file://app/compliance/aml_regulatory_service.py#L427-L506)
- [aml_regulatory_service.py:512-563](file://app/compliance/aml_regulatory_service.py#L512-L563)
- [aml_regulatory_service.py:662-704](file://app/compliance/aml_regulatory_service.py#L662-L704)

**Section sources**
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)
- [aml_regulatory_service.py:300-380](file://app/compliance/aml_regulatory_service.py#L300-L380)
- [aml_regulatory_service.py:427-506](file://app/compliance/aml_regulatory_service.py#L427-L506)
- [aml_regulatory_service.py:512-563](file://app/compliance/aml_regulatory_service.py#L512-L563)
- [aml_regulatory_service.py:662-704](file://app/compliance/aml_regulatory_service.py#L662-L704)

### Security Event Correlation Engine
- SecurityEventLog captures event_type, severity, user context, description, and action_taken
- ForensicAuditService correlates high-risk attempts with SecurityEventLog entries
- get_blocked_attempts() and get_pending_reviews() provide triage surfaces
- calculate_risk_score() applies basic heuristics; extensible for advanced pattern detection

```mermaid
flowchart TD
A["High-Risk Attempt"] --> B["ForensicAuditService.log_attempt(risk_score)"]
B --> C{"risk_score > 70?"}
C --> |Yes| D["SecurityEventLog.log_event(severity=WARNING)"]
C --> |No| E["Continue processing"]
D --> F["Triage via get_blocked_attempts() / get_pending_reviews()"]
E --> F
```

**Diagram sources**
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)
- [forensic_audit.py:104-115](file://app/audit/forensic_audit.py#L104-L115)
- [forensic_audit.py:380-460](file://app/audit/forensic_audit.py#L380-L460)

**Section sources**
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)
- [forensic_audit.py:104-115](file://app/audit/forensic_audit.py#L104-L115)
- [forensic_audit.py:380-460](file://app/audit/forensic_audit.py#L380-L460)

### Data Retention Policies and Archival Procedures
- RetentionPolicy defines per-resource-type retention_years, auto_purge, and review metadata
- ensure_default_retention_policies() seeds defaults for KYC, transaction, regulatory_report, aml_screening, audit_log
- get_retention_summary() counts aged records per policy and reports auto-purge status
- JurisdictionProfile includes retention_years and supported_report_types for jurisdiction-specific rules

```mermaid
flowchart TD
Start(["Retention Check"]) --> Load["Load RetentionPolicy(resource_type)"]
Load --> Cutoff["Compute cutoff = now - retention_years*365"]
Cutoff --> Count["Count aged records (e.g., TransactionModel.created_at < cutoff)"]
Count --> Report["Return summary(resource_type, retention_years, aged_records, auto_purge)"]
```

**Diagram sources**
- [aml_regulatory_models.py:282-300](file://app/compliance/aml_regulatory_models.py#L282-L300)
- [aml_regulatory_service.py:662-704](file://app/compliance/aml_regulatory_service.py#L662-L704)

**Section sources**
- [aml_regulatory_models.py:282-300](file://app/compliance/aml_regulatory_models.py#L282-L300)
- [aml_regulatory_service.py:662-704](file://app/compliance/aml_regulatory_service.py#L662-L704)

### Export Functionality for Audit Trails and Compliance Reports
- AuditService exposes methods to retrieve role-change logs and paginated role management logs, supporting export surfaces
- ForensicAuditService.get_audit_timeline() returns attempt/completion/blocked records for an entity
- RegulatoryReport.xml_content contains goAML-style XML ready for export/submission
- AMLService.get_sar_eligible_transactions() returns high/prohibited risk screenings for reporting

```mermaid
sequenceDiagram
participant Admin as "Admin UI"
participant Audit as "AuditService"
participant Forensic as "ForensicAuditService"
participant Reg as "AML Regulatory Service"
Admin->>Audit : get_role_management_audit_log(page, per_page)
Audit-->>Admin : paginated logs
Admin->>Forensic : get_audit_timeline(entity_type, entity_id, days)
Forensic-->>Admin : timeline records
Admin->>Reg : RegulatoryReport.xml_content
Reg-->>Admin : XML content for export
```

**Diagram sources**
- [comprehensive_audit.py:694-800](file://app/audit/comprehensive_audit.py#L694-L800)
- [forensic_audit.py:301-335](file://app/audit/forensic_audit.py#L301-L335)
- [aml_regulatory_service.py:382-417](file://app/compliance/aml_regulatory_service.py#L382-L417)
- [aml_service.py:491-512](file://app/compliance/aml_service.py#L491-L512)

**Section sources**
- [comprehensive_audit.py:694-800](file://app/audit/comprehensive_audit.py#L694-L800)
- [forensic_audit.py:301-335](file://app/audit/forensic_audit.py#L301-L335)
- [aml_regulatory_service.py:382-417](file://app/compliance/aml_regulatory_service.py#L382-L417)
- [aml_service.py:491-512](file://app/compliance/aml_service.py#L491-L512)

### Integration with External Compliance Services and Breach Notification Workflows
- AMLService.screen_user() and screen_transaction() integrate with sanctions/PEP lists (placeholder implementations intended for live feeds)
- RegulatoryReport.generate_goaml_xml() produces submission-ready XML for FIU portals
- Require_aml_screening decorator enforces periodic screening and can block high-risk users
- SecurityEventLog and ForensicAuditService correlate events for incident response and potential breach notifications

```mermaid
sequenceDiagram
participant Ext as "External Sanctions/PEP Feeds"
participant AML as "AMLService"
participant Reg as "AML Regulatory Service"
participant Audit as "AuditService"
AML->>Ext : Query sanctions/PEP lists
Ext-->>AML : Matches/confidence
AML->>Reg : Create RegulatoryReport if suspicion formed
Reg-->>AML : Report with due_at and XML
AML->>Audit : Log security events and compliance decisions
Audit-->>AML : Immutable records
```

**Diagram sources**
- [aml_service.py:315-373](file://app/compliance/aml_service.py#L315-L373)
- [aml_regulatory_service.py:306-380](file://app/compliance/aml_regulatory_service.py#L306-L380)
- [comprehensive_audit.py:630-640](file://app/audit/comprehensive_audit.py#L630-L640)

**Section sources**
- [aml_service.py:315-373](file://app/compliance/aml_service.py#L315-L373)
- [aml_regulatory_service.py:306-380](file://app/compliance/aml_regulatory_service.py#L306-L380)
- [comprehensive_audit.py:630-640](file://app/audit/comprehensive_audit.py#L630-L640)

## Dependency Analysis
- Audit module depends on BaseModel, extensions.db, utils.enums, and identity/user models for role-change logging
- ForensicAuditService depends on DataChangeLog and SecurityEventLog from comprehensive_audit, plus RequestContext and Flask request/session
- AMLService depends on wallet TransactionModel (read-only), identity User model, and AMLScreeningResult/AMLTransactionMonitor models
- AML Regulatory Service depends on JurisdictionProfile, RegulatoryReport, CtrAlert, TerminatedEntity, OrganisationAmlProfile, MonitoringScenario, RetentionPolicy, and read-only TransactionModel
- KYC/KYB depends on profile models, individual verification, organisation membership, and KYB service for corporate tier evaluation

```mermaid
graph LR
Audit["Audit Models"] --> Forensic["ForensicAuditService"]
Forensic --> Comprehensive["ComprehensiveAudit"]
AML["AMLService"] --> Wallet["Wallet TransactionModel (read-only)"]
AMLReg["AML Regulatory Service"] --> Jur["JurisdictionProfile"]
AMLReg --> Rep["RegulatoryReport"]
AMLReg --> Ctr["CtrAlert"]
AMLReg --> Term["TerminatedEntity"]
AMLReg --> Org["OrganisationAmlProfile"]
AMLReg --> Mon["MonitoringScenario"]
AMLReg --> Ret["RetentionPolicy"]
KYC["KYC Tier Engine"] --> Profile["UserProfile"]
KYC --> Verify["IndividualVerification"]
KYC --> OrgKYB["OrganisationKYBService"]
```

**Diagram sources**
- [comprehensive_audit.py:56-518](file://app/audit/comprehensive_audit.py#L56-L518)
- [forensic_audit.py:39-300](file://app/audit/forensic_audit.py#L39-L300)
- [aml_service.py:122-313](file://app/compliance/aml_service.py#L122-L313)
- [aml_regulatory_service.py:300-380](file://app/compliance/aml_regulatory_service.py#L300-L380)
- [kyc_compliance.py:233-376](file://app/auth/kyc_compliance.py#L233-L376)

**Section sources**
- [comprehensive_audit.py:56-518](file://app/audit/comprehensive_audit.py#L56-L518)
- [forensic_audit.py:39-300](file://app/audit/forensic_audit.py#L39-L300)
- [aml_service.py:122-313](file://app/compliance/aml_service.py#L122-L313)
- [aml_regulatory_service.py:300-380](file://app/compliance/aml_regulatory_service.py#L300-L380)
- [kyc_compliance.py:233-376](file://app/auth/kyc_compliance.py#L233-L376)

## Performance Considerations
- Use direct connection.execute() for SecurityEventLog and DataChangeLog to avoid ORM autoflush warnings during flush events
- Indexes on frequently filtered columns (status, created_at, user_id, entity_type, entity_id) improve query performance
- Request-scoped caching in KYC tier calculation avoids redundant DB queries within a single request
- Read-only access to TransactionModel in AML regulatory service respects high-risk modification rules
- Paginated queries for role management audit logs prevent large result sets

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Invalid severity values in SecurityEventLog.log_event() default to INFO and log a warning
- Missing jurisdiction timezone or unapproved working calendars raise descriptive errors in compute_due_date()
- KYC limit calculations fail closed when calendar/configuration/database failures occur, preventing accidental widening of regulated limits
- Orphan screening references are detected via find_orphan_screening_refs() for compliance QA
- Role change logging wraps exceptions and rolls back sessions on failure

**Section sources**
- [comprehensive_audit.py:376-418](file://app/audit/comprehensive_audit.py#L376-L418)
- [aml_regulatory_service.py:219-276](file://app/compliance/aml_regulatory_service.py#L219-L276)
- [kyc_compliance.py:598-633](file://app/auth/kyc_compliance.py#L598-L633)
- [aml_regulatory_service.py:587-608](file://app/compliance/aml_regulatory_service.py#L587-L608)
- [comprehensive_audit.py:642-692](file://app/audit/comprehensive_audit.py#L642-L692)

## Conclusion
The Compliance & Audit subsystem delivers a robust, jurisdiction-aware foundation for regulatory compliance, forensic auditing, and security event tracking. Immutable audit trails, attempt/completion lifecycle tracking, AML screening and monitoring, KYC/KYB tier enforcement, regulatory reporting with SLA timers, and retention policies collectively satisfy core obligations across multiple jurisdictions. The system is designed for extensibility: live sanctions/PEP feeds, FIU submission transport, scheduled detection jobs, and tipping-off controls are identified as next steps to reach full audit readiness.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices
- AML/CFT implementation guide outlines obligations, gaps, and operational runbooks for compliance officers
- Jurisdiction seeding and default retention policies are provided for quick onboarding
- Compliance scorecard aggregates program maturity metrics for oversight

**Section sources**
- [AML_COMPLIANCE_GUIDE.md:1-392](file://Readme's/AML_COMPLIANCE_GUIDE.md#L1-L392)
- [aml_regulatory_service.py:87-115](file://app/compliance/aml_regulatory_service.py#L87-L115)
- [aml_regulatory_service.py:662-704](file://app/compliance/aml_regulatory_service.py#L662-L704)