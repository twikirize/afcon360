# Compliance & Security

<cite>
**Referenced Files in This Document**
- [AML_COMPLIANCE_GUIDE.md](file://Readme's/AML_COMPLIANCE_GUIDE.md)
- [aml_regulatory_models.py](file://app/compliance/aml_regulatory_models.py)
- [aml_regulatory_service.py](file://app/compliance/aml_regulatory_service.py)
- [aml_service.py](file://app/compliance/aml_service.py)
- [travel_rule_service.py](file://app/wallet/services/travel_rule_service.py)
- [fraud_detection.py](file://app/wallet/models/fraud_detection.py)
- [suspicious_activity_service.py](file://app/wallet/services/suspicious_activity_service.py)
- [compliance_engine.py](file://app/wallet/services/compliance_engine.py)
- [regulator_service.py](file://app/wallet/services/regulator_service.py)
- [regulatory_reporting.py](file://app/wallet/services/regulatory_reporting.py)
- [routes.py](file://app/admin/compliance/routes.py)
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
This document explains the Compliance & Security system that supports Anti-Money Laundering (AML), Know Your Customer (KYC) integration, fraud detection, travel rule compliance for cross-border transactions, and regulatory reporting. It focuses on:
- The compliance engine for transaction monitoring, risk scoring, and suspicious activity detection.
- Fraud detection algorithms, alert generation, and investigation workflows.
- Travel rule enforcement and regulatory report generation.
- Data protection measures, encryption standards, access controls, audit trails, and security best practices.

The implementation is jurisdiction-aware and designed to satisfy FATF-aligned requirements across multiple markets while keeping the wallet subsystem read-only for compliance logic.

## Project Structure
The compliance and security features are implemented across several modules:
- `app/compliance` — AML regulatory models, service, and screening utilities.
- `app/wallet/services` — Travel rule, suspicious activity, compliance engine, regulator reporting, and regulatory reports.
- `app/wallet/models` — Fraud detection configuration model.
- `app/admin/compliance` — Admin routes exposing compliance dashboards and actions.
- `app/audit` — Comprehensive data access auditing.
- `Readme's/AML_COMPLIANCE_GUIDE.md` — End-to-end AML program guide and operational runbook.

```mermaid
graph TB
subgraph "Compliance Core"
AMLModels["AML Regulatory Models"]
AMLService["AML Screening Service"]
AMLRegSvc["AML Regulatory Service"]
end
subgraph "Wallet Compliance"
TravelRule["Travel Rule Service"]
SuspActivity["Suspicious Activity Service"]
CompEngine["Compliance Engine"]
RegSvc["Regulator Service"]
RegReport["Regulatory Reporting Service"]
FraudCfg["Fraud Detection Config Model"]
end
subgraph "Admin & Audit"
AdminRoutes["Admin Compliance Routes"]
AuditLog["Data Access Audit Log"]
end
AMLModels --> AMLRegSvc
AMLService --> AMLRegSvc
TravelRule --> AdminRoutes
SuspActivity --> AdminRoutes
CompEngine --> RegSvc
RegSvc --> RegReport
FraudCfg --> SuspActivity
AdminRoutes --> AMLRegSvc
AuditLog --> AdminRoutes
```

**Diagram sources**
- [aml_regulatory_models.py:1-300](file://app/compliance/aml_regulatory_models.py#L1-L300)
- [aml_regulatory_service.py:1-723](file://app/compliance/aml_regulatory_service.py#L1-L723)
- [aml_service.py:1-548](file://app/compliance/aml_service.py#L1-L548)
- [travel_rule_service.py:1-330](file://app/wallet/services/travel_rule_service.py#L1-L330)
- [suspicious_activity_service.py:174-214](file://app/wallet/services/suspicious_activity_service.py#L174-L214)
- [compliance_engine.py:234-373](file://app/wallet/services/compliance_engine.py#L234-L373)
- [regulator_service.py:241-274](file://app/wallet/services/regulator_service.py#L241-L274)
- [regulatory_reporting.py:1-327](file://app/wallet/services/regulatory_reporting.py#L1-L327)
- [fraud_detection.py:1-124](file://app/wallet/models/fraud_detection.py#L1-L124)
- [routes.py:488-520](file://app/admin/compliance/routes.py#L488-L520)
- [comprehensive_audit.py:289-325](file://app/audit/comprehensive_audit.py#L289-L325)

**Section sources**
- [AML_COMPLIANCE_GUIDE.md:1-392](file://Readme's/AML_COMPLIANCE_GUIDE.md#L1-L392)
- [aml_regulatory_models.py:1-300](file://app/compliance/aml_regulatory_models.py#L1-L300)
- [aml_regulatory_service.py:1-723](file://app/compliance/aml_regulatory_service.py#L1-L723)
- [aml_service.py:1-548](file://app/compliance/aml_service.py#L1-L548)
- [travel_rule_service.py:1-330](file://app/wallet/services/travel_rule_service.py#L1-L330)
- [fraud_detection.py:1-124](file://app/wallet/models/fraud_detection.py#L1-L124)
- [suspicious_activity_service.py:174-214](file://app/wallet/services/suspicious_activity_service.py#L174-L214)
- [compliance_engine.py:234-373](file://app/wallet/services/compliance_engine.py#L234-L373)
- [regulator_service.py:241-274](file://app/wallet/services/regulator_service.py#L241-L274)
- [regulatory_reporting.py:1-327](file://app/wallet/services/regulatory_reporting.py#L1-L327)
- [routes.py:488-520](file://app/admin/compliance/routes.py#L488-L520)
- [comprehensive_audit.py:289-325](file://app/audit/comprehensive_audit.py#L289-L325)

## Core Components
- AML Regulatory Models: Jurisdiction profiles, regulatory reports (STR/SAR/CTR/LCTR/IWTR/TFR), CTR alerts, terminated entities, organisation AML profiles, monitoring scenarios, backtests, training records, attestations, retention policies.
- AML Screening Service: User and transaction screening, sanctions/PEP checks, risk scoring, alert generation, SAR eligibility queries.
- AML Regulatory Service: Jurisdiction resolution, working-day SLA computation, goAML XML generation, CTR/structuring detection, terminated-entity screening, scenario evaluation/backtesting, retention summary, compliance scorecard.
- Travel Rule Service: Threshold checks, transfer record creation, verification/rejection, VASP reporting, config management with audit logging.
- Fraud Detection Configuration: Algorithm type, thresholds, velocity/geographic/behavioral checks, alert/action settings, ML model metadata.
- Suspicious Activity Service: KYC tier integration, per-txn limits, fraud alert creation.
- Compliance Engine: Country-specific rules, sanctions checks, AML monitoring, STR decision logic.
- Regulator Service: Report generation, suspicious activity aggregation, encryption of sensitive outputs, audit logging.
- Regulatory Reporting Service: STR/CTR report dataclasses and generation helpers.
- Admin Compliance Routes: Pattern alert aggregation, risk-score mapping, UI exposure for triage.
- Data Access Audit: Sensitive data access logging with purpose and legal basis.

**Section sources**
- [aml_regulatory_models.py:1-300](file://app/compliance/aml_regulatory_models.py#L1-L300)
- [aml_service.py:1-548](file://app/compliance/aml_service.py#L1-L548)
- [aml_regulatory_service.py:1-723](file://app/compliance/aml_regulatory_service.py#L1-L723)
- [travel_rule_service.py:1-330](file://app/wallet/services/travel_rule_service.py#L1-L330)
- [fraud_detection.py:1-124](file://app/wallet/models/fraud_detection.py#L1-L124)
- [suspicious_activity_service.py:174-214](file://app/wallet/services/suspicious_activity_service.py#L174-L214)
- [compliance_engine.py:234-373](file://app/wallet/services/compliance_engine.py#L234-L373)
- [regulator_service.py:241-274](file://app/wallet/services/regulator_service.py#L241-L274)
- [regulatory_reporting.py:1-327](file://app/wallet/services/regulatory_reporting.py#L1-L327)
- [routes.py:488-520](file://app/admin/compliance/routes.py#L488-L520)
- [comprehensive_audit.py:289-325](file://app/audit/comprehensive_audit.py#L289-L325)

## Architecture Overview
The system layers compliance logic above the wallet layer without modifying wallet state. Jurisdiction profiles drive thresholds, SLAs, and supported report types. Detection engines produce alerts; administrative routes expose triage and filing workflows. Reports can be serialized to goAML-style XML and optionally encrypted before export.

```mermaid
sequenceDiagram
participant Client as "Client"
participant AdminRoutes as "Admin Compliance Routes"
participant AMLRegSvc as "AML Regulatory Service"
participant AMLModels as "AML Regulatory Models"
participant WalletTxn as "Wallet TransactionModel (read-only)"
participant TravelRule as "Travel Rule Service"
participant RegSvc as "Regulator Service"
participant RegReport as "Regulatory Reporting Service"
Client->>AdminRoutes : "Open AML Queue / Run CTR Detection"
AdminRoutes->>AMLRegSvc : "detect_cash_and_structuring(user_id, day, jurisdiction_code)"
AMLRegSvc->>WalletTxn : "Aggregate completed txns per user/day"
AMLRegSvc-->>AdminRoutes : "List of CtrAlert objects"
AdminRoutes->>AMLRegSvc : "create_regulatory_report(report_type, subject, amount, narrative)"
AMLRegSvc->>AMLModels : "Persist RegulatoryReport + payload"
AMLRegSvc->>AMLModels : "Generate goAML XML"
Client->>TravelRule : "Check if travel rule applies"
TravelRule-->>Client : "required/action"
Client->>RegSvc : "Generate compliance report"
RegSvc->>RegReport : "generate_str_report/generate_ctr_report"
RegSvc-->>Client : "Encrypted JSON or plaintext report"
```

**Diagram sources**
- [aml_regulatory_service.py:306-379](file://app/compliance/aml_regulatory_service.py#L306-L379)
- [aml_regulatory_service.py:427-506](file://app/compliance/aml_regulatory_service.py#L427-L506)
- [aml_regulatory_models.py:71-118](file://app/compliance/aml_regulatory_models.py#L71-L118)
- [travel_rule_service.py:72-126](file://app/wallet/services/travel_rule_service.py#L72-L126)
- [regulator_service.py:241-274](file://app/wallet/services/regulator_service.py#L241-L274)
- [regulatory_reporting.py:305-321](file://app/wallet/services/regulatory_reporting.py#L305-L321)
- [routes.py:488-520](file://app/admin/compliance/routes.py#L488-L520)

## Detailed Component Analysis

### AML Regulatory Models
These models define the regulatory submission and governance schema:
- JurisdictionProfile: country code, currency, timezone, cash threshold, SLA, structuring band, supported report types, identifier types, retention years.
- RegulatoryReport: report number, status, subject details, risk score, narrative, amounts, suspicion/due/filed timestamps, payload, XML content.
- CtrAlert: alert type (ctr/structuring), period date, aggregated amount/count, threshold, status, details.
- TerminatedEntity: entity type, name, registration/national ID, source, reason codes, termination timestamp.
- OrganisationAmlProfile: PEP flag, UBO JSON, NIN/URSB identifiers, EDD workflow fields, enforced FK to screening result.
- MonitoringScenario: category, risk weight, threshold, parameters, calibration metadata.
- AmlBacktestRun: window, scored/alert counts, precision/recall metrics.
- AmlTrainingRecord/AmlAttestation: staff training and MLRO attestation records.
- RetentionPolicy: resource-type retention years, auto-purge flags, review metadata.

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
JurisdictionProfile "1" o-- "*" RegulatoryReport : "jurisdiction_id"
JurisdictionProfile "1" o-- "*" CtrAlert : "jurisdiction_id"
OrganisationAmlProfile "1" o-- "1" AmlScreeningResult : "screening_result_id"
MonitoringScenario "1" o-- "*" AmlBacktestRun : "scenario_id"
```

**Diagram sources**
- [aml_regulatory_models.py:33-69](file://app/compliance/aml_regulatory_models.py#L33-L69)
- [aml_regulatory_models.py:71-118](file://app/compliance/aml_regulatory_models.py#L71-L118)
- [aml_regulatory_models.py:120-145](file://app/compliance/aml_regulatory_models.py#L120-L145)
- [aml_regulatory_models.py:147-172](file://app/compliance/aml_regulatory_models.py#L147-L172)
- [aml_regulatory_models.py:174-201](file://app/compliance/aml_regulatory_models.py#L174-L201)
- [aml_regulatory_models.py:203-223](file://app/compliance/aml_regulatory_models.py#L203-L223)
- [aml_regulatory_models.py:225-241](file://app/compliance/aml_regulatory_models.py#L225-L241)
- [aml_regulatory_models.py:243-255](file://app/compliance/aml_regulatory_models.py#L243-L255)
- [aml_regulatory_models.py:257-280](file://app/compliance/aml_regulatory_models.py#L257-L280)
- [aml_regulatory_models.py:282-300](file://app/compliance/aml_regulatory_models.py#L282-L300)

**Section sources**
- [aml_regulatory_models.py:1-300](file://app/compliance/aml_regulatory_models.py#L1-L300)

### AML Screening Service
Provides user and transaction screening with sanctions and PEP checks, risk scoring, alert generation, and SAR eligibility queries. Includes a decorator to enforce screening for financial operations.

```mermaid
flowchart TD
Start(["Start screen_user"]) --> LoadUser["Load User by id"]
LoadUser --> CreateRecord["Create AMLScreeningResult"]
CreateRecord --> SanctionsCheck["Check sanctions list"]
SanctionsCheck --> PepCheck["Check PEP list"]
PepCheck --> RiskCalc["Calculate risk score and level"]
RiskCalc --> Alerts["Generate alerts from risk factors"]
Alerts --> Persist["Persist screening record"]
Persist --> End(["Return screening result"])
```

**Diagram sources**
- [aml_service.py:122-162](file://app/compliance/aml_service.py#L122-L162)
- [aml_service.py:164-231](file://app/compliance/aml_service.py#L164-L231)
- [aml_service.py:315-373](file://app/compliance/aml_service.py#L315-L373)
- [aml_service.py:375-418](file://app/compliance/aml_service.py#L375-L418)
- [aml_service.py:420-444](file://app/compliance/aml_service.py#L420-L444)
- [aml_service.py:491-512](file://app/compliance/aml_service.py#L491-L512)
- [aml_service.py:516-546](file://app/compliance/aml_service.py#L516-L546)

**Section sources**
- [aml_service.py:1-548](file://app/compliance/aml_service.py#L1-L548)

### AML Regulatory Service
Implements jurisdiction resolution, working-day SLA computation, goAML XML generation, CTR/structuring detection, terminated-entity screening, scenario evaluation/backtesting, retention summary, and compliance scorecard.

Key responsibilities:
- Jurisdiction seeding and lookup with IANA timezone validation.
- Approved working calendars for SLA calculation.
- Regulatory report creation with structured payload and XML serialization.
- Aggregation of daily completed transactions per user to raise CTR or structuring alerts.
- Termination registry screening against organisation identifiers.
- Scenario evaluation and historical backtesting for TMS calibration.
- Default retention policies and aged-record summaries.

```mermaid
flowchart TD
Start(["create_regulatory_report"]) --> ResolveJurisdiction["Resolve jurisdiction profile"]
ResolveJurisdiction --> ComputeDueDate["Compute due date using approved calendar"]
ComputeDueDate --> BuildPayload["Build structured payload"]
BuildPayload --> PersistReport["Persist RegulatoryReport"]
PersistReport --> GenerateXML["Generate goAML XML"]
GenerateXML --> Commit["Commit session"]
Commit --> End(["Return report"])
```

**Diagram sources**
- [aml_regulatory_service.py:306-379](file://app/compliance/aml_regulatory_service.py#L306-L379)
- [aml_regulatory_service.py:382-417](file://app/compliance/aml_regulatory_service.py#L382-L417)
- [aml_regulatory_service.py:219-276](file://app/compliance/aml_regulatory_service.py#L219-L276)
- [aml_regulatory_service.py:427-506](file://app/compliance/aml_regulatory_service.py#L427-L506)
- [aml_regulatory_service.py:537-563](file://app/compliance/aml_regulatory_service.py#L537-L563)
- [aml_regulatory_service.py:614-656](file://app/compliance/aml_regulatory_service.py#L614-L656)
- [aml_regulatory_service.py:662-704](file://app/compliance/aml_regulatory_service.py#L662-L704)
- [aml_regulatory_service.py:707-722](file://app/compliance/aml_regulatory_service.py#L707-L722)

**Section sources**
- [aml_regulatory_service.py:1-723](file://app/compliance/aml_regulatory_service.py#L1-L723)

### Travel Rule Compliance
Enforces FATF Travel Rule thresholds for crypto/fiat transfers, creates transfer records, supports verification/rejection, and logs VASP reporting. All changes are audited via admin audit service.

```mermaid
sequenceDiagram
participant Client as "Client"
participant TravelRule as "TravelRuleService"
participant DB as "Database"
participant Audit as "AdminAuditService"
Client->>TravelRule : "check_travel_rule_required(amount, currency, is_crypto)"
TravelRule->>DB : "Query TravelRuleConfig"
DB-->>TravelRule : "Config (enabled, thresholds)"
TravelRule-->>Client : "required/action"
Client->>TravelRule : "create_travel_rule_transfer(transaction_id, originator, beneficiary, amount, currency)"
TravelRule->>DB : "Insert TravelRuleTransfer"
DB-->>TravelRule : "Created record"
TravelRule-->>Client : "Transfer object"
Client->>TravelRule : "verify_travel_rule_transfer(transfer_id, score, admin info, status)"
TravelRule->>DB : "Update status/score/reason"
TravelRule->>Audit : "log_action(old/new snapshots)"
Audit-->>TravelRule : "Logged"
TravelRule-->>Client : "Updated transfer"
Client->>TravelRule : "report_to_vasp(transfer_id, vasp_response, admin info)"
TravelRule->>DB : "Mark reported + response + timestamp"
TravelRule->>Audit : "log_action(old/new snapshots)"
Audit-->>TravelRule : "Logged"
TravelRule-->>Client : "Updated transfer"
```

**Diagram sources**
- [travel_rule_service.py:18-70](file://app/wallet/services/travel_rule_service.py#L18-L70)
- [travel_rule_service.py:72-126](file://app/wallet/services/travel_rule_service.py#L72-L126)
- [travel_rule_service.py:128-186](file://app/wallet/services/travel_rule_service.py#L128-L186)
- [travel_rule_service.py:188-256](file://app/wallet/services/travel_rule_service.py#L188-L256)
- [travel_rule_service.py:258-318](file://app/wallet/services/travel_rule_service.py#L258-L318)
- [travel_rule_service.py:320-330](file://app/wallet/services/travel_rule_service.py#L320-L330)

**Section sources**
- [travel_rule_service.py:1-330](file://app/wallet/services/travel_rule_service.py#L1-L330)

### Fraud Detection Configuration
Defines algorithm type, thresholds, velocity/geographic/behavioral checks, alert/action settings, and ML model metadata. Provides audit-safe snapshots for configuration changes.

```mermaid
classDiagram
class FraudDetectionConfig {
+BigInteger id
+boolean enabled
+string algorithm_type
+float low_risk_threshold
+float medium_risk_threshold
+float auto_block_threshold
+integer max_transactions_per_minute
+integer max_transactions_per_hour
+float max_amount_per_transaction
+float max_amount_per_hour
+boolean check_ip_location
+boolean check_device_fingerprint
+boolean check_velocity
+boolean check_unusual_patterns
+boolean check_new_account_large_transfer
+boolean check_multiple_failed_attempts
+boolean alert_on_high_risk
+boolean alert_on_medium_risk
+text alert_email_recipients
+boolean auto_block_high_risk
+boolean require_manual_review_medium_risk
+boolean allow_override
+string model_name
+string model_version
+integer retrain_interval_hours
+text description
+datetime created_at
+datetime updated_at
+to_dict()
+to_audit_dict()
}
```

**Diagram sources**
- [fraud_detection.py:11-124](file://app/wallet/models/fraud_detection.py#L11-L124)

**Section sources**
- [fraud_detection.py:1-124](file://app/wallet/models/fraud_detection.py#L1-L124)

### Suspicious Activity Service and Compliance Engine
Suspicious activity service integrates KYC tiers and per-transaction limits, creating fraud alerts with patterns and risk scores. The compliance engine orchestrates country-specific rules, sanctions checks, AML monitoring, and STR decision logic.

```mermaid
flowchart TD
Txn(["Transaction context"]) --> KYCLookup["Lookup KYC tier and limit"]
KYCLookup --> VelocityCheck["Velocity and pattern checks"]
VelocityCheck --> RiskScore["Compute risk score"]
RiskScore --> AlertDecision{"High severity?"}
AlertDecision --> |Yes| CreateAlert["Create FraudAlert"]
AlertDecision --> |No| Proceed["Proceed"]
CreateAlert --> End(["End"])
Proceed --> End
```

**Diagram sources**
- [suspicious_activity_service.py:174-214](file://app/wallet/services/suspicious_activity_service.py#L174-L214)
- [compliance_engine.py:234-373](file://app/wallet/services/compliance_engine.py#L234-L373)

**Section sources**
- [suspicious_activity_service.py:174-214](file://app/wallet/services/suspicious_activity_service.py#L174-L214)
- [compliance_engine.py:234-373](file://app/wallet/services/compliance_engine.py#L234-L373)

### Regulatory Reporting and Encryption
Regulator service generates compliance reports, aggregates suspicious activities, encrypts sensitive outputs when configured, and logs report generation. Regulatory reporting service provides STR/CTR dataclasses and convenience functions.

```mermaid
sequenceDiagram
participant Client as "Client"
participant RegSvc as "Regulator Service"
participant RegReport as "Regulatory Reporting Service"
participant Crypto as "Encryption (Fernet)"
participant Audit as "AuditService"
Client->>RegSvc : "Generate compliance report (type, dates, zone)"
RegSvc->>RegReport : "generate_str_report/generate_ctr_report"
RegReport-->>RegSvc : "Report data"
alt Fernet available
RegSvc->>Crypto : "Encrypt JSON report"
Crypto-->>RegSvc : "Encrypted bytes"
else No encryption
RegSvc-->>RegSvc : "Use plaintext"
end
RegSvc->>Audit : "Log report generation"
RegSvc-->>Client : "Report payload"
```

**Diagram sources**
- [regulator_service.py:241-274](file://app/wallet/services/regulator_service.py#L241-L274)
- [regulatory_reporting.py:305-321](file://app/wallet/services/regulatory_reporting.py#L305-L321)

**Section sources**
- [regulator_service.py:241-274](file://app/wallet/services/regulator_service.py#L241-L274)
- [regulatory_reporting.py:1-327](file://app/wallet/services/regulatory_reporting.py#L1-L327)

### Admin Compliance Routes
Admin routes aggregate active fraud alerts by pattern, map risk scores to severities, and provide drill-downs for investigations. They are role-gated and extend base compliance templates.

**Section sources**
- [routes.py:488-520](file://app/admin/compliance/routes.py#L488-L520)

### Data Protection and Access Controls
- Data access logs capture who accessed what, data categories, purposes, legal basis, IP/user-agent, and indexes for subject/accessor/date.
- Reports may be encrypted with Fernet when available; otherwise, plaintext is returned.
- Role-based gating on compliance routes ensures only authorized users can access sensitive compliance data.

**Section sources**
- [comprehensive_audit.py:289-325](file://app/audit/comprehensive_audit.py#L289-L325)
- [regulator_service.py:241-274](file://app/wallet/services/regulator_service.py#L241-L274)
- [AML_COMPLIANCE_GUIDE.md:337-355](file://Readme's/AML_COMPLIANCE_GUIDE.md#L337-L355)

## Dependency Analysis
- AML Regulatory Service depends on:
  - JurisdictionProfile for thresholds, SLAs, supported report types, identifiers, retention.
  - TransactionModel (read-only) for CTR/structuring aggregation.
  - AMLScreeningResult for logical reference integrity checks.
- Travel Rule Service depends on:
  - TravelRuleConfig for thresholds and enablement.
  - AdminAuditService for change and action logging.
- Regulator Service depends on:
  - RegulatoryReportingService for STR/CTR generation.
  - Optional Fernet encryption for sensitive outputs.
  - AuditService for report generation logging.
- Admin Compliance Routes depend on:
  - FraudAlert and pattern aggregation logic.
  - AML Regulatory Service for report creation and SLA computation.

```mermaid
graph TB
AMLRegSvc["AML Regulatory Service"] --> Juris["JurisdictionProfile"]
AMLRegSvc --> Txn["TransactionModel (read-only)"]
AMLRegSvc --> Screen["AMLScreeningResult (logical ref)"]
TravelRule["Travel Rule Service"] --> TRLCfg["TravelRuleConfig"]
TravelRule --> AuditSrv["AdminAuditService"]
RegSvc["Regulator Service"] --> RegReport["Regulatory Reporting Service"]
RegSvc --> Fernet["Fernet (optional)"]
RegSvc --> AuditSvc["AuditService"]
AdminRoutes["Admin Compliance Routes"] --> FraudAlert["FraudAlert"]
AdminRoutes --> AMLRegSvc
```

**Diagram sources**
- [aml_regulatory_service.py:1-723](file://app/compliance/aml_regulatory_service.py#L1-L723)
- [travel_rule_service.py:1-330](file://app/wallet/services/travel_rule_service.py#L1-L330)
- [regulator_service.py:241-274](file://app/wallet/services/regulator_service.py#L241-L274)
- [routes.py:488-520](file://app/admin/compliance/routes.py#L488-L520)

**Section sources**
- [aml_regulatory_service.py:1-723](file://app/compliance/aml_regulatory_service.py#L1-L723)
- [travel_rule_service.py:1-330](file://app/wallet/services/travel_rule_service.py#L1-L330)
- [regulator_service.py:241-274](file://app/wallet/services/regulator_service.py#L241-L274)
- [routes.py:488-520](file://app/admin/compliance/routes.py#L488-L520)

## Performance Considerations
- CTR/structuring detection uses SQL aggregation grouped by user and day within jurisdiction-local UTC bounds; ensure indexes on `created_at`, `status`, and `user_id` for performance.
- Working-day SLA computation iterates days based on approved calendars; keep calendar coverage tight and validated to avoid excessive loops.
- Backtesting scans historical transactions; consider windowed queries and pagination for large datasets.
- Encryption adds CPU overhead; enable only where required and cache encrypted outputs when appropriate.
- Admin route pattern aggregation builds sets and maps in memory; limit query scope and use server-side filters.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing jurisdiction or invalid timezone: Ensure an active jurisdiction with a valid IANA timezone is seeded and configured.
- No approved working calendar: Configure `AML_APPROVED_WORKING_CALENDARS` with approval flag, source, approver, approval date, version, valid_from, valid_until, working_weekdays, and public_holidays.
- CTR detection returns no alerts: Verify jurisdiction thresholds, period date resolution, and completed transaction status; confirm time bounds align with jurisdiction timezone.
- GoAML XML empty: Check payload population and XML generation path; ensure dependencies are available.
- Travel rule check fails: Confirm `TravelRuleConfig` exists and is enabled; validate thresholds and FX conversion assumptions.
- Report encryption not applied: Ensure Fernet key is configured; otherwise, plaintext is returned.
- Audit logs missing: Confirm admin audit service is invoked around write operations and snapshots include allowed fields.

**Section sources**
- [aml_regulatory_service.py:148-216](file://app/compliance/aml_regulatory_service.py#L148-L216)
- [aml_regulatory_service.py:219-276](file://app/compliance/aml_regulatory_service.py#L219-L276)
- [aml_regulatory_service.py:382-417](file://app/compliance/aml_regulatory_service.py#L382-L417)
- [travel_rule_service.py:72-126](file://app/wallet/services/travel_rule_service.py#L72-L126)
- [regulator_service.py:241-274](file://app/wallet/services/regulator_service.py#L241-L274)
- [comprehensive_audit.py:289-325](file://app/audit/comprehensive_audit.py#L289-L325)

## Conclusion
The Compliance & Security system provides a robust foundation for AML/CFT compliance, KYC integration, fraud detection, travel rule enforcement, and regulatory reporting. It is jurisdiction-aware, enforces SLAs with approved calendars, generates goAML-ready XML, and maintains strong audit trails. To reach full audit readiness, integrate live sanctions/PEP feeds, automate CTR/structuring scheduling, implement FIU submission transport, and strengthen tipping-off controls and independent TMS audits.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices
- Operational runbook highlights: seed jurisdictions, daily AML queue review, KYB screening, monthly scenario calibration, quarterly training/attestations, retention reviews, and strict 2-working-day STR SLA.
- Suggested roadmap includes goAML submission client, automated scheduling, holiday calendars, and long-term cleanup of legacy models.

**Section sources**
- [AML_COMPLIANCE_GUIDE.md:319-392](file://Readme's/AML_COMPLIANCE_GUIDE.md#L319-L392)