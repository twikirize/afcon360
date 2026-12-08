# Fraud Detection & Prevention

<cite>
**Referenced Files in This Document**
- [fraud_detection_service.py](file://app/wallet/services/fraud_detection_service.py)
- [fraud_detection.py](file://app/wallet/models/fraud_detection.py)
- [aml_service.py](file://app/compliance/aml_service.py)
- [aml_regulatory_models.py](file://app/compliance/aml_regulatory_models.py)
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
This document explains the fraud detection and prevention system implemented in the repository, focusing on real-time risk scoring, alert generation, investigation workflows, AML screening, regulatory reporting, and program governance. It maps concrete code to operational processes such as suspicious transaction identification, account takeover signals, money laundering patterns, escalation procedures, manual review, automated blocking, evidence collection, and regulatory filing requirements.

## Project Structure
The fraud and compliance capabilities are primarily located under:
- Wallet services for real-time fraud scoring and regulatory report generation
- Compliance services for AML screening, monitoring, and reporting models
- Documentation that maps obligations to implementation status and gaps

```mermaid
graph TB
subgraph "Wallet Layer"
FDS["FraudDetectionService<br/>score_transaction()"]
FRM["FraudDetectionConfig<br/>thresholds + flags"]
RRS["RegulatoryReportingService<br/>STR / CTR"]
end
subgraph "Compliance Layer"
AMS["AMLService<br/>screen_user(), screen_transaction()<br/>monitor_user_transactions()"]
ARM["AML Regulatory Models<br/>JurisdictionProfile, RegulatoryReport,<br/>MonitoringScenario, RetentionPolicy"]
end
subgraph "External Integrations (planned)"
GEO["GeoIP / Device Fingerprint"]
SAN["Sanctions / PEP Lists"]
FIU["FIU goAML Portal"]
end
FDS --> FRM
FDS --> RRS
AMS --> ARM
RRS --> AMS
FDS -.-> GEO
AMS -.-> SAN
RRS -.-> FIU
```

**Diagram sources**
- [fraud_detection_service.py:71-189](file://app/wallet/services/fraud_detection_service.py#L71-L189)
- [fraud_detection.py:11-67](file://app/wallet/models/fraud_detection.py#L11-L67)
- [aml_service.py:102-313](file://app/compliance/aml_service.py#L102-L313)
- [aml_regulatory_models.py:33-117](file://app/compliance/aml_regulatory_models.py#L33-L117)
- [regulatory_reporting.py:43-128](file://app/wallet/services/regulatory_reporting.py#L43-L128)

**Section sources**
- [fraud_detection_service.py:1-189](file://app/wallet/services/fraud_detection_service.py#L1-L189)
- [fraud_detection.py:1-124](file://app/wallet/models/fraud_detection.py#L1-L124)
- [aml_service.py:1-548](file://app/compliance/aml_service.py#L1-L548)
- [aml_regulatory_models.py:1-300](file://app/compliance/aml_regulatory_models.py#L1-L300)
- [regulatory_reporting.py:1-328](file://app/wallet/services/regulatory_reporting.py#L1-L328)
- [AML_COMPLIANCE_GUIDE.md:1-392](file://Readme's/AML_COMPLIANCE_GUIDE.md#L1-L392)

## Core Components
- Real-time fraud scoring service with configurable thresholds and action decisions
- AML screening and transaction monitoring service
- Regulatory reporting service for STR and CTR
- Jurisdiction-aware regulatory models for SLA, thresholds, retention, and scenario calibration

Key responsibilities:
- Score transactions and decide allow/review/block
- Screen users and transactions against sanctions/PEP and detect structuring and high-frequency activity
- Generate STR and CTR reports with pattern detection
- Maintain jurisdiction profiles, monitoring scenarios, and retention policies

**Section sources**
- [fraud_detection_service.py:15-189](file://app/wallet/services/fraud_detection_service.py#L15-L189)
- [aml_service.py:102-548](file://app/compliance/aml_service.py#L102-L548)
- [regulatory_reporting.py:43-328](file://app/wallet/services/regulatory_reporting.py#L43-L328)
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)

## Architecture Overview
The system combines a rule-based scoring engine with AML screening and regulatory reporting. Scoring is fast and configurable; AML adds sanctions/PEP checks, large-transaction and structuring detection, and user-level risk aggregation. Reporting produces STR and CTR outputs suitable for internal triage and external filing.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Wallet as "Wallet Service"
participant Fraud as "FraudDetectionService"
participant Config as "FraudDetectionConfig"
participant AML as "AMLService"
participant Reg as "RegulatoryReportingService"
Client->>Wallet : Initiate transaction
Wallet->>Fraud : score_transaction(user_id, amount, currency, ip_address)
Fraud->>Config : Read thresholds and flags
Fraud->>Fraud : Apply rules (amount, velocity, behavioral)
alt High risk and auto-block enabled
Fraud-->>Wallet : {action : block}
Wallet-->>Client : Transaction blocked
else Review or allow
Fraud-->>Wallet : {action : review|allow}
Wallet->>AML : screen_transaction(...)
AML-->>Wallet : Risk level + alerts
Wallet->>Reg : generate_str_report()/generate_ctr_report()
Reg-->>Wallet : Report payload
Wallet-->>Client : Proceed or route to manual review
end
```

**Diagram sources**
- [fraud_detection_service.py:71-189](file://app/wallet/services/fraud_detection_service.py#L71-L189)
- [aml_service.py:164-313](file://app/compliance/aml_service.py#L164-L313)
- [regulatory_reporting.py:52-128](file://app/wallet/services/regulatory_reporting.py#L52-L128)

## Detailed Component Analysis

### Real-Time Fraud Scoring
The fraud scoring service evaluates a transaction using configured thresholds and optional behavioral checks. It returns a score, risk level, contributing factors, and an action decision.

- Inputs: user_id, amount, currency, recipient_id, ip_address
- Rules evaluated:
  - High amount vs threshold
  - Velocity (recent transaction counts)
  - Geographic/device fingerprinting hooks (integration points)
  - Behavioral checks (new account large transfer, multiple failed attempts)
- Decision logic:
  - Compare score to low/medium/auto_block thresholds
  - Determine risk_level and action (allow, review, block)
- Error handling:
  - On exception, logs error and returns safe default (score 0, risk unknown, action allow)

```mermaid
flowchart TD
Start(["Start score_transaction"]) --> LoadConfig["Load FraudDetectionConfig"]
LoadConfig --> Enabled{"Enabled?"}
Enabled --> |No| ReturnLow["Return low risk, allow"]
Enabled --> |Yes| ScoreInit["Initialize score=0, factors=[]"]
ScoreInit --> HighAmount{"amount > max_amount_per_transaction?"}
HighAmount --> |Yes| AddHigh["+0.3, factor 'high_amount'"]
HighAmount --> |No| Next1["Continue"]
AddHigh --> Next1
Next1 --> Velocity{"check_velocity?"}
Velocity --> |Yes| CheckVelocity["Count recent txns<br/>+0.4 if per-minute exceeded<br/>+0.3 if per-hour exceeded"]
Velocity --> |No| GeoCheck["Geographic check (hook)"]
CheckVelocity --> GeoCheck
GeoCheck --> Behavior{"check_unusual_patterns?"}
Behavior --> |Yes| CheckBehavior["New account large transfer?<br/>Multiple failed attempts?"]
Behavior --> |No| DeviceCheck["Device fingerprint hook"]
CheckBehavior --> DeviceCheck
DeviceCheck --> Thresholds{"Compare score to thresholds"}
Thresholds --> Action["Set risk_level and action"]
Action --> End(["Return result"])
ReturnLow --> End
```

**Diagram sources**
- [fraud_detection_service.py:71-189](file://app/wallet/services/fraud_detection_service.py#L71-L189)

**Section sources**
- [fraud_detection_service.py:71-189](file://app/wallet/services/fraud_detection_service.py#L71-L189)

### Fraud Configuration Model
The configuration model centralizes thresholds, feature toggles, alert settings, and ML placeholders. It supports audit snapshots for changes.

Key fields:
- Algorithm type and enable flag
- Low/medium/auto-block thresholds
- Velocity limits and amount caps
- Feature toggles for IP/device checks, velocity, unusual patterns, new-account transfers, failed attempts
- Alert and action controls
- Audit snapshot method for change tracking

```mermaid
classDiagram
class FraudDetectionConfig {
+BigInteger id
+Boolean enabled
+String algorithm_type
+Float low_risk_threshold
+Float medium_risk_threshold
+Float auto_block_threshold
+Integer max_transactions_per_minute
+Integer max_transactions_per_hour
+Float max_amount_per_transaction
+Float max_amount_per_hour
+Boolean check_ip_location
+Boolean check_device_fingerprint
+Boolean check_velocity
+Boolean check_unusual_patterns
+Boolean check_new_account_large_transfer
+Boolean check_multiple_failed_attempts
+Boolean alert_on_high_risk
+Boolean alert_on_medium_risk
+Text alert_email_recipients
+Boolean auto_block_high_risk
+Boolean require_manual_review_medium_risk
+Boolean allow_override
+String model_name
+String model_version
+Integer retrain_interval_hours
+Text description
+DateTime created_at
+DateTime updated_at
+to_dict() dict
+to_audit_dict() dict
}
```

**Diagram sources**
- [fraud_detection.py:11-124](file://app/wallet/models/fraud_detection.py#L11-L124)

**Section sources**
- [fraud_detection.py:11-124](file://app/wallet/models/fraud_detection.py#L11-L124)

### AML Screening and Monitoring
The AML service provides:
- User screening (sanctions and PEP)
- Transaction screening (large amounts, rounding, high-risk countries)
- Periodic monitoring (daily/weekly/monthly) with alerts for high frequency, large totals, and structuring
- Risk calculation and alert generation
- Helper utilities for USD conversion, rounded amounts, and structuring detection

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
- [aml_service.py:38-100](file://app/compliance/aml_service.py#L38-L100)
- [aml_service.py:102-313](file://app/compliance/aml_service.py#L102-L313)

**Section sources**
- [aml_service.py:38-100](file://app/compliance/aml_service.py#L38-L100)
- [aml_service.py:102-548](file://app/compliance/aml_service.py#L102-L548)

### Regulatory Reporting (STR and CTR)
The reporting service generates Suspicious Transaction Reports and Currency Transaction Reports by identifying suspicious patterns and large transactions within a date range.

Patterns detected:
- Structuring: multiple transactions just below threshold
- Rapid succession: many transactions close together
- Large transactions above threshold

Outputs:
- STR report with suspicious transactions and summary
- CTR report with large transactions and threshold used

```mermaid
flowchart TD
S(["Start generate_*_report"]) --> Range["Determine start/end dates"]
Range --> Query["Query completed transactions"]
Query --> Detect["Detect patterns:<br/>structuring, rapid succession, large"]
Detect --> Build["Build report object<br/>(summary + transactions)"]
Build --> Log["Log generated report"]
Log --> E(["Return report"])
```

**Diagram sources**
- [regulatory_reporting.py:52-128](file://app/wallet/services/regulatory_reporting.py#L52-L128)
- [regulatory_reporting.py:130-258](file://app/wallet/services/regulatory_reporting.py#L130-L258)

**Section sources**
- [regulatory_reporting.py:1-328](file://app/wallet/services/regulatory_reporting.py#L1-L328)

### Jurisdiction-Aware Regulatory Models
These models define the governance layer:
- Jurisdiction profiles with thresholds, SLAs, identifiers, retention
- Regulatory reports with types, statuses, due dates, payloads
- CTR alerts for large cash and structuring
- Terminated entity registry (MATCH/VMSS equivalent)
- Organisation AML profile (PEP, UBO, EDD)
- Monitoring scenarios for TMS calibration
- Backtest runs, training records, attestations, retention policies

```mermaid
classDiagram
class JurisdictionProfile {
+String country_code
+String country_name
+String currency_code
+String timezone_name
+Numeric cash_threshold_amount
+Numeric currency_point_value
+Numeric cash_threshold_points
+Integer str_sla_working_days
+Integer structuring_band_percent
+JSON supported_report_types
+JSON identifier_types
+Integer retention_years
+Boolean is_default
+Boolean is_active
+Text notes
}
class RegulatoryReport {
+String public_id
+String report_number
+BigInteger jurisdiction_id
+String report_type
+String status
+String subject_type
+BigInteger subject_user_id
+BigInteger subject_org_id
+String subject_identifier
+String subject_name
+String related_transaction_id
+Float risk_score
+Text narrative
+Numeric amount
+String currency_code
+DateTime suspicion_formed_at
+DateTime due_at
+DateTime filed_at
+BigInteger filed_by
+String external_reference
+JSON payload
+Text xml_content
}
class CtrAlert {
+String public_id
+BigInteger user_id
+BigInteger jurisdiction_id
+String alert_type
+Date period_date
+Numeric aggregated_amount
+Integer transaction_count
+Numeric threshold_amount
+String status
+BigInteger reported_report_id
+JSON details
}
class TerminatedEntity {
+String public_id
+String entity_type
+String name
+String registration_number
+String national_id
+String source
+String reason_code
+Text reason_text
+DateTime terminated_at
+BigInteger added_by
+Boolean is_active
}
class OrganisationAmlProfile {
+String public_id
+BigInteger organisation_id
+Boolean is_pep
+JSON pep_details
+JSON ubo_json
+String nin
+String ursb_registration
+String edd_status
+Text edd_rationale
+BigInteger edd_approved_by
+DateTime edd_approved_at
+BigInteger screening_result_id
}
class MonitoringScenario {
+String public_id
+String name
+Text description
+String category
+Integer risk_weight
+Numeric threshold_value
+Boolean is_enabled
+JSON parameters
+DateTime last_calibrated_at
+BigInteger last_calibrated_by
}
class AmlBacktestRun {
+String public_id
+BigInteger scenario_id
+DateTime run_at
+DateTime window_start
+DateTime window_end
+Integer transactions_scored
+Integer alerts_generated
+Integer true_positives
+Integer false_positives
+Float precision_score
+Float recall_score
+Text notes
}
class AmlTrainingRecord {
+String public_id
+BigInteger user_id
+String training_module
+DateTime completed_at
+Integer score
+String certificate_ref
+DateTime expires_at
+String delivered_by
}
class AmlAttestation {
+String public_id
+String attestation_type
+DateTime period_start
+DateTime period_end
+BigInteger attested_by
+DateTime attested_at
+Text statement
+String status
+String document_ref
}
class RetentionPolicy {
+String public_id
+String resource_type
+Integer retention_years
+Boolean auto_purge
+Boolean is_enabled
+DateTime last_reviewed_at
+BigInteger reviewed_by
+Text notes
}
```

**Diagram sources**
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)

**Section sources**
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)

### Investigation Workflows and Escalation
Operational flow:
- Real-time scoring decides allow/review/block
- High-risk or flagged transactions trigger AML screening and alerts
- Compliance team reviews alerts, escalates to SAR/STR when warranted
- Reports are generated and prepared for submission with SLA timers

```mermaid
sequenceDiagram
participant Ops as "Compliance Officer"
participant Queue as "AML Queue"
participant Case as "ComplianceCase"
participant Report as "RegulatoryReport"
Ops->>Queue : Open queue item
Queue->>Case : Create case with SLA
Case->>Report : Draft SAR/STR
Report->>Report : Compute due_at from jurisdiction SLA
Ops->>Report : File report (external reference)
Report-->>Ops : Filed confirmation
```

[No diagram sources needed since this diagram shows conceptual workflow, not actual code structure]

## Dependency Analysis
- FraudDetectionService depends on FraudDetectionConfig and optionally SuspiciousActivityService for behavioral checks
- AMLService creates and persists AMLScreeningResult and AMLTransactionMonitor
- RegulatoryReportingService queries wallet transactions and can be called after AML screening
- JurisdictionProfile drives thresholds and SLAs for RegulatoryReport due dates and CTR structuring bands

```mermaid
graph LR
FDS["FraudDetectionService"] --> FRM["FraudDetectionConfig"]
FDS --> SAS["SuspiciousActivityService (optional)"]
AMS["AMLService"] --> ASR["AMLScreeningResult"]
AMS --> ATM["AMLTransactionMonitor"]
RRS["RegulatoryReportingService"] --> TXN["TransactionModel (read-only)"]
RRS --> AMS
ARM["AML Regulatory Models"] --> JRP["JurisdictionProfile"]
RRS --> JRP
```

**Diagram sources**
- [fraud_detection_service.py:71-189](file://app/wallet/services/fraud_detection_service.py#L71-L189)
- [aml_service.py:102-313](file://app/compliance/aml_service.py#L102-L313)
- [regulatory_reporting.py:52-128](file://app/wallet/services/regulatory_reporting.py#L52-L128)
- [aml_regulatory_models.py:33-117](file://app/compliance/aml_regulatory_models.py#L33-L117)

**Section sources**
- [fraud_detection_service.py:71-189](file://app/wallet/services/fraud_detection_service.py#L71-L189)
- [aml_service.py:102-313](file://app/compliance/aml_service.py#L102-L313)
- [regulatory_reporting.py:52-128](file://app/wallet/services/regulatory_reporting.py#L52-L128)
- [aml_regulatory_models.py:33-117](file://app/compliance/aml_regulatory_models.py#L33-L117)

## Performance Considerations
- Keep scoring lightweight: use indexed config reads and avoid heavy I/O in hot paths
- Cache frequently accessed thresholds and jurisdiction profiles where appropriate
- Use efficient queries for velocity checks and daily aggregations
- Offload report generation and back-testing to background jobs
- Ensure database indexes exist on foreign keys and filter columns (e.g., user_id, created_at)

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Scoring errors: The service logs errors and returns a safe default; verify configuration and dependencies
- Missing config: If no FraudDetectionConfig exists, ensure initialization and seeding
- AML screening failures: Validate user existence and required fields; confirm sanctions/PEP integrations are wired
- Reporting anomalies: Confirm date ranges, transaction filters, and thresholds; validate structuring detection logic
- SLA miscalculations: Verify jurisdiction profile settings and working-day calendars

**Section sources**
- [fraud_detection_service.py:167-174](file://app/wallet/services/fraud_detection_service.py#L167-L174)
- [aml_service.py:122-162](file://app/compliance/aml_service.py#L122-L162)
- [regulatory_reporting.py:130-258](file://app/wallet/services/regulatory_reporting.py#L130-L258)

## Conclusion
The platform implements a robust foundation for fraud detection and AML compliance:
- Real-time, configurable fraud scoring with clear allow/review/block actions
- AML screening and monitoring with structured alerts and risk levels
- Regulatory reporting for STR and CTR with pattern detection
- Jurisdiction-aware governance including SLAs, thresholds, retention, and scenario calibration

To reach full audit readiness, integrate live sanctions/PEP feeds, automate CTR/structuring scheduling, implement FIU goAML submission, enforce retention policies, and maintain continuous TMS calibration and independent QA.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Fraud Pattern Recognition Examples
- High amount exceeding configured threshold
- High velocity (per-minute/per-hour)
- New account performing large transfer
- Multiple failed attempts indicating potential account takeover
- Structuring: multiple near-threshold transactions
- Rapid succession: many transactions within short time windows
- Large transactions above reporting threshold

**Section sources**
- [fraud_detection_service.py:106-145](file://app/wallet/services/fraud_detection_service.py#L106-L145)
- [regulatory_reporting.py:153-219](file://app/wallet/services/regulatory_reporting.py#L153-L219)

### Risk Assessment Workflow
- Load configuration and apply rules
- Aggregate behavioral and velocity signals
- Classify risk level and determine action
- Route to AML screening and reporting as needed

**Section sources**
- [fraud_detection_service.py:71-189](file://app/wallet/services/fraud_detection_service.py#L71-L189)
- [aml_service.py:164-313](file://app/compliance/aml_service.py#L164-L313)

### Automated Blocking Mechanisms
- Auto-block when score meets or exceeds auto_block_threshold and auto_block_high_risk is enabled
- Manual review when score meets medium threshold and require_manual_review_medium_risk is enabled

**Section sources**
- [fraud_detection_service.py:147-166](file://app/wallet/services/fraud_detection_service.py#L147-L166)

### Evidence Collection and Regulatory Reporting
- Collect transaction details, risk factors, and alerts
- Generate STR and CTR reports with summaries and transaction lists
- Prepare payloads and XML content for FIU submission

**Section sources**
- [regulatory_reporting.py:52-128](file://app/wallet/services/regulatory_reporting.py#L52-L128)
- [regulatory_reporting.py:267-301](file://app/wallet/services/regulatory_reporting.py#L267-L301)

### Compliance Status and Gaps
- Implementation covers detection, triage, screening, and reporting scaffolding
- Gaps include live sanctions/PEP feeds, FIU submission transport, scheduled CTR/structuring, approved calendars, tipping-off controls, and explicit retention enforcement

**Section sources**
- [AML_COMPLIANCE_GUIDE.md:269-392](file://Readme's/AML_COMPLIANCE_GUIDE.md#L269-L392)