# AML Compliance & Transaction Monitoring

<cite>
**Referenced Files in This Document**
- [aml_service.py](file://app/compliance/aml_service.py)
- [suspicious_activity_service.py](file://app/wallet/services/suspicious_activity_service.py)
- [compliance_engine.py](file://app/wallet/services/compliance_engine.py)
- [regulatory_reporting.py](file://app/wallet/services/regulatory_reporting.py)
- [aml_regulatory_models.py](file://app/compliance/aml_regulatory_models.py)
- [aml_regulatory_service.py](file://app/compliance/aml_regulatory_service.py)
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
This document explains the Anti-Money Laundering and transaction monitoring capabilities implemented across the platform. It focuses on suspicious activity detection, structuring and rapid-succession pattern analysis, daily reporting thresholds, Suspicious Transaction Report generation, jurisdiction-aware compliance rules, risk scoring, audit trail maintenance, and integration points for regulatory submission. The goal is to make the system understandable for both technical implementers and compliance operators.

## Project Structure
The AML functionality spans two layers:

- Detection and triage layer under `app/wallet/services`:
  - Suspicious activity scoring and alert creation.
  - Cross-border compliance checks and a lightweight AML monitor.
  - STR/CTR report generation utilities.

- Regulatory submission and program governance layer under `app/compliance`:
  - Jurisdiction profiles with thresholds, SLAs, identifiers, and retention.
  - Regulatory reports with due-date computation and goAML-style XML.
  - CTR and structuring detection engine.
  - Terminated-entity screening, scenario calibration, back-testing, training, attestations, and retention policies.

```mermaid
graph TB
subgraph "Wallet Services"
SAS["SuspiciousActivityService"]
CE["ComplianceEngine"]
ATM["AMLTransactionMonitor (wallet)"]
RRS["RegulatoryReportingService"]
end
subgraph "Compliance Layer"
ASM["AMLService + AMLTransactionMonitor (compliance)"]
ARS["AML Regulatory Service"]
ARM["AML Regulatory Models"]
end
TXN["TransactionModel"]
DB["Database"]
SAS --> TXN
CE --> ATM
ATM --> TXN
RRS --> TXN
ASM --> TXN
ARS --> ARM
ARS --> TXN
SAS --> DB
CE --> DB
RRS --> DB
ASM --> DB
ARS --> DB
```

**Diagram sources**
- [suspicious_activity_service.py:21-259](file://app/wallet/services/suspicious_activity_service.py#L21-L259)
- [compliance_engine.py:193-374](file://app/wallet/services/compliance_engine.py#L193-L374)
- [regulatory_reporting.py:43-328](file://app/wallet/services/regulatory_reporting.py#L43-L328)
- [aml_service.py:70-313](file://app/compliance/aml_service.py#L70-L313)
- [aml_regulatory_service.py:219-506](file://app/compliance/aml_regulatory_service.py#L219-L506)
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)

**Section sources**
- [AML_COMPLIANCE_GUIDE.md:207-259](file://Readme's/AML_COMPLIANCE_GUIDE.md#L207-L259)

## Core Components
- SuspiciousActivityService: Real-time anomaly scoring based on amount vs average, new recipient, rapid transactions, new IP/device, off-hours, and KYC-limit breach. Produces alerts and optional notifications.
- AMLTransactionMonitor (wallet): Volume aggregation, structuring near threshold, rapid succession within short windows, and STR eligibility decision.
- AMLService and AMLTransactionMonitor (compliance): User and transaction screening, sanctions/PEP placeholder checks, risk scoring, high-frequency/large-amount/structuring flags, SAR-eligible retrieval.
- RegulatoryReportingService: STR and CTR report generation with period selection, pattern identification, and JSON export.
- AML Regulatory Service and Models: Jurisdiction configuration, working-day SLA calculation, regulatory report creation with payload and goAML XML, CTR/structuring detection, terminated-entity screening, scenario evaluation/back-testing, retention summary, and compliance scorecard.

Key responsibilities:
- Detect structuring patterns by aggregating per-user daily totals and comparing against configured bands.
- Detect rapid succession by counting recent transactions within short time windows.
- Enforce volume-based alerts using configurable thresholds.
- Compute STR due dates using approved business calendars.
- Generate goAML-style XML payloads ready for FIU submission.
- Maintain audit-ready records via BaseModel conventions and retention policies.

**Section sources**
- [suspicious_activity_service.py:21-259](file://app/wallet/services/suspicious_activity_service.py#L21-L259)
- [compliance_engine.py:193-374](file://app/wallet/services/compliance_engine.py#L193-L374)
- [aml_service.py:70-313](file://app/compliance/aml_service.py#L70-L313)
- [regulatory_reporting.py:43-328](file://app/wallet/services/regulatory_reporting.py#L43-L328)
- [aml_regulatory_service.py:219-506](file://app/compliance/aml_regulatory_service.py#L219-L506)
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)

## Architecture Overview
The architecture separates detection from regulatory submission:

- Detection path:
  - Wallet services analyze each transaction or batch for anomalies.
  - Alerts are created and surfaced through UI queues.
  - AML monitors compute volumes and flag structuring/rapid succession.

- Regulatory path:
  - Jurisdiction profiles define thresholds, SLAs, supported report types, and identifier schemes.
  - Due dates are computed using approved working calendars.
  - Reports are persisted with structured payloads and goAML XML.
  - CTR/structuring detection aggregates completed transactions per user per day.

```mermaid
sequenceDiagram
participant Client as "Client"
participant SAS as "SuspiciousActivityService"
participant ATM as "AMLTransactionMonitor (wallet)"
participant RRS as "RegulatoryReportingService"
participant ARS as "AML Regulatory Service"
participant DB as "Database"
Client->>SAS : Analyze transaction
SAS->>DB : Query history / KYC limits
SAS-->>Client : Risk score + patterns + action
Client->>ATM : Check suspicious patterns
ATM->>DB : Aggregate daily volume
ATM-->>Client : Structuring/rapid alerts + STR eligibility
Client->>RRS : Generate STR/CTR
RRS->>DB : Query completed transactions
RRS-->>Client : Report object (JSON)
Client->>ARS : Create regulatory report
ARS->>ARS : Compute due date (approved calendar)
ARS->>DB : Persist report + payload + XML
ARS-->>Client : Report number + due_at
```

**Diagram sources**
- [suspicious_activity_service.py:29-96](file://app/wallet/services/suspicious_activity_service.py#L29-L96)
- [compliance_engine.py:193-249](file://app/wallet/services/compliance_engine.py#L193-L249)
- [regulatory_reporting.py:52-128](file://app/wallet/services/regulatory_reporting.py#L52-L128)
- [aml_regulatory_service.py:306-417](file://app/compliance/aml_regulatory_service.py#L306-L417)

## Detailed Component Analysis

### AMLTransactionMonitor (wallet)
Responsibilities:
- Calculate user volume over a configurable window.
- Detect structuring when multiple transactions sit just below the reporting threshold.
- Detect rapid succession by counting transactions within a short time window.
- Decide whether an STR should be filed based on high-severity alerts or threshold exceedance.

Complexity:
- Volume calculation scans completed transactions within the window; O(n) in number of transactions.
- Structuring check groups by day and counts near-threshold amounts; O(n).
- Rapid succession scan uses a fixed window; O(n).

Optimization opportunities:
- Pre-aggregate daily totals in a materialized view or scheduled job.
- Index by user_id and created_at for faster range queries.
- Cache recent transaction counts for hot users.

Error handling:
- Graceful fallback if no transactions exist.
- Avoid division-by-zero when computing averages elsewhere.

```mermaid
flowchart TD
Start(["Start"]) --> Volume["Calculate user volume<br/>completed txns in window"]
Volume --> ThresholdCheck{"Amount near reporting threshold?"}
ThresholdCheck --> |Yes| Structuring["Count near-threshold txns<br/>if >= 3 -> structuring alert"]
ThresholdCheck --> |No| RapidCheck
Structuring --> RapidCheck{"Rapid succession?<br/>>= 5 txns in 5 minutes"}
RapidCheck --> |Yes| RapidAlert["Add rapid_succession alert"]
RapidCheck --> |No| StrDecision
RapidAlert --> StrDecision{"High severity or amount >= threshold?"}
StrDecision --> |Yes| FileSTR["should_file_str = True"]
StrDecision --> |No| NoSTR["should_file_str = False"]
FileSTR --> End(["End"])
NoSTR --> End
```

**Diagram sources**
- [compliance_engine.py:193-249](file://app/wallet/services/compliance_engine.py#L193-L249)

**Section sources**
- [compliance_engine.py:193-249](file://app/wallet/services/compliance_engine.py#L193-L249)

### AMLTransactionMonitor (compliance) and AMLService
Responsibilities:
- Screen users and transactions for sanctions/PEP placeholders.
- Compute risk scores and levels based on factors such as age, country, sanctions confidence, PEP confidence.
- Monitor user transactions for high frequency, large amounts, and structuring.
- Provide SAR-eligible transactions filtered by risk level and review status.

Risk scoring:
- Additive scoring with thresholds mapping to LOW/MEDIUM/HIGH/PROHIBITED.
- Flags include high_frequency_flag, large_transactions_count, unusual_pattern_flag, rounding_flag, structuring_flag.

Alert generation:
- High-frequency alerts when count exceeds configured thresholds.
- Large-transaction alerts when total amount exceeds configured limits.
- Structuring alerts when similar amounts are detected.

Integration:
- Decorator enforces screening before financial operations and blocks high-risk users.

```mermaid
classDiagram
class AMLService {
+screen_user(user_id) AMLScreeningResult
+screen_transaction(user_id, transaction_data) AMLScreeningResult
+monitor_user_transactions(user_id, period) AMLTransactionMonitor
+get_sar_eligible_transactions(days) List
-_check_sanctions(user) Dict
-_check_pep(user) Dict
-_calculate_user_risk(user, sanctions_result, pep_result) Tuple
-_generate_user_alerts(user, risk_factors) List
-_convert_to_usd(amount, currency) float
-_is_rounded_amount(amount) bool
-_detect_structuring(transactions) bool
}
class AMLTransactionMonitor {
+user_id
+monitoring_date
+period_type
+total_transactions
+total_amount
+average_amount
+max_amount
+large_transactions_count
+high_frequency_flag
+unusual_pattern_flag
+rounding_flag
+structuring_flag
+countries_involved
+high_risk_countries
+alert_level
+alerts_generated
}
AMLService --> AMLTransactionMonitor : "creates and updates"
```

**Diagram sources**
- [aml_service.py:38-313](file://app/compliance/aml_service.py#L38-L313)

**Section sources**
- [aml_service.py:38-313](file://app/compliance/aml_service.py#L38-L313)

### SuspiciousActivityService
Responsibilities:
- Analyze individual transactions for suspicious patterns.
- Compute risk score and determine action (block/flag/monitor/allow).
- Create fraud alerts and optionally notify users.

Patterns evaluated:
- Amount significantly above average.
- New recipient.
- Rapid consecutive transactions.
- New device/IP.
- Off-hours activity.
- Exceeding KYC per-transaction limit.

Alert lifecycle:
- Open alerts stored with risk score, patterns, and details.
- Notifications sent asynchronously where available.

```mermaid
flowchart TD
Entry(["Analyze transaction"]) --> Avg["Compute avg amount (30 days)"]
Avg --> AmountCheck{"Amount > 3x avg?"}
AmountCheck --> |Yes| Score1["+20, pattern 'amount_3x_avg'"]
AmountCheck --> |No| RecipientCheck
Score1 --> RecipientCheck{"New recipient?"}
RecipientCheck --> |Yes| Score2["+15, pattern 'new_recipient'"]
RecipientCheck --> |No| RapidCheck
Score2 --> RapidCheck{"Recent txns > 5 in 5 min?"}
RapidCheck --> |Yes| Score3["+25, pattern 'rapid_transactions'"]
RapidCheck --> |No| DeviceCheck
Score3 --> DeviceCheck{"New IP/device?"}
DeviceCheck --> |Yes| Score4["+10, pattern 'new_device'"]
DeviceCheck --> |No| HoursCheck
Score4 --> HoursCheck{"Off-hours?"}
HoursCheck --> |Yes| Score5["+10, pattern 'off_hours'"]
HoursCheck --> |No| KycCheck
Score5 --> KycCheck{"Exceeds KYC limit?"}
KycCheck --> |Yes| Score6["+20, pattern 'amount_exceeds_kyc'"]
KycCheck --> |No| Decision
Score6 --> Decision["Determine status/action"]
Decision --> Exit(["Return risk_score, patterns, status, action"])
```

**Diagram sources**
- [suspicious_activity_service.py:29-96](file://app/wallet/services/suspicious_activity_service.py#L29-L96)

**Section sources**
- [suspicious_activity_service.py:29-259](file://app/wallet/services/suspicious_activity_service.py#L29-L259)

### RegulatoryReportingService
Responsibilities:
- Generate STR reports identifying suspicious patterns over a period.
- Generate CTR reports for large transactions above a configurable threshold.
- Identify structuring (multiple near-threshold transactions), rapid succession, and large transactions.
- Export reports as dictionaries for API/JSON consumption.

Detection logic:
- Group transactions by user and day.
- Flag structuring when multiple transactions fall within a band below the threshold.
- Flag rapid succession when multiple transactions occur within a short interval.
- Flag large transactions exceeding the threshold.

```mermaid
flowchart TD
Start(["Generate STR/CTR"]) --> Period["Set period defaults"]
Period --> Query["Query completed transactions"]
Query --> Group["Group by user + day"]
Group --> Structuring{"Near-threshold band?"}
Structuring --> |Yes| FlagStruct["Flag structuring"]
Structuring --> |No| Rapid{"Rapid succession?"}
FlagStruct --> Rapid
Rapid --> |Yes| FlagRapid["Flag rapid_succession"]
Rapid --> |No| Large{"Above threshold?"}
FlagRapid --> Large
Large --> |Yes| FlagLarge["Flag large_transaction"]
Large --> |No| BuildReport
FlagLarge --> BuildReport["Build report object"]
BuildReport --> Export["Export to dict"]
Export --> End(["Return report"])
```

**Diagram sources**
- [regulatory_reporting.py:52-128](file://app/wallet/services/regulatory_reporting.py#L52-L128)
- [regulatory_reporting.py:130-221](file://app/wallet/services/regulatory_reporting.py#L130-L221)

**Section sources**
- [regulatory_reporting.py:52-328](file://app/wallet/services/regulatory_reporting.py#L52-L328)

### AML Regulatory Service and Models
Responsibilities:
- Jurisdiction configuration with thresholds, SLAs, supported report types, identifier schemes, and retention years.
- Working-day SLA computation using approved calendars.
- Regulatory report creation with structured payload and goAML XML.
- CTR and structuring detection aggregated per user per day.
- Terminated-entity screening for organisations.
- Scenario evaluation and back-testing for TMS calibration.
- Retention policy summaries and compliance scorecard.

Key models:
- JurisdictionProfile: Country-specific thresholds, SLAs, identifiers, retention.
- RegulatoryReport: Filing record with due date, payload, and XML.
- CtrAlert: Large-cash or structuring alert.
- TerminatedEntity: Registry for MATCH/VMSS equivalent screening.
- OrganisationAmlProfile: PEP/UBO/EDD profile with enforced FK to screening result.
- MonitoringScenario: Configurable rule with risk weight and threshold.
- AmlBacktestRun: Back-test results for QA.
- AmlTrainingRecord, AmlAttestation, RetentionPolicy: Program governance.

```mermaid
classDiagram
class JurisdictionProfile {
+country_code
+cash_threshold_amount
+str_sla_working_days
+structuring_band_percent
+supported_report_types
+identifier_types
+retention_years
}
class RegulatoryReport {
+report_number
+jurisdiction_id
+report_type
+status
+subject_type
+subject_identifier
+risk_score
+narrative
+amount
+currency_code
+suspicion_formed_at
+due_at
+payload
+xml_content
}
class CtrAlert {
+user_id
+jurisdiction_id
+alert_type
+period_date
+aggregated_amount
+transaction_count
+threshold_amount
+status
+details
}
class TerminatedEntity {
+entity_type
+name
+registration_number
+national_id
+source
+reason_code
+terminated_at
+is_active
}
class OrganisationAmlProfile {
+organisation_id
+is_pep
+ubo_json
+nin
+ursb_registration
+edd_status
+screening_result_id
}
class MonitoringScenario {
+name
+category
+risk_weight
+threshold_value
+is_enabled
+parameters
}
class AmlBacktestRun {
+scenario_id
+window_start
+window_end
+transactions_scored
+alerts_generated
}
class AmlTrainingRecord
class AmlAttestation
class RetentionPolicy
JurisdictionProfile --> RegulatoryReport : "SLA + thresholds"
RegulatoryReport --> CtrAlert : "reported"
OrganisationAmlProfile --> TerminatedEntity : "screening hits"
MonitoringScenario --> AmlBacktestRun : "back-tested"
```

**Diagram sources**
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)
- [aml_regulatory_service.py:219-506](file://app/compliance/aml_regulatory_service.py#L219-L506)

**Section sources**
- [aml_regulatory_models.py:33-300](file://app/compliance/aml_regulatory_models.py#L33-L300)
- [aml_regulatory_service.py:219-506](file://app/compliance/aml_regulatory_service.py#L219-L506)

## Dependency Analysis
- Wallet services depend on TransactionModel and AuditLogModel for historical context and IP/device signals.
- Compliance service depends on AMLScreeningResult and AMLTransactionMonitor for screening and monitoring state.
- Regulatory service depends on JurisdictionProfile, RegulatoryReport, CtrAlert, TerminatedEntity, OrganisationAmlProfile, MonitoringScenario, AmlBacktestRun, RetentionPolicy.
- All components use BaseModel conventions for IDs, timestamps, and soft delete.

```mermaid
graph LR
TXN["TransactionModel"] --> SAS["SuspiciousActivityService"]
TXN --> ATM["AMLTransactionMonitor (wallet)"]
TXN --> RRS["RegulatoryReportingService"]
TXN --> ARS["AML Regulatory Service"]
ASM["AMLService"] --> TXN
ASM --> ASM_M["AMLScreeningResult"]
ASM --> ATM_C["AMLTransactionMonitor (compliance)"]
ARS --> ARM["AML Regulatory Models"]
ARM --> DB["Database"]
```

**Diagram sources**
- [suspicious_activity_service.py:14-18](file://app/wallet/services/suspicious_activity_service.py#L14-L18)
- [compliance_engine.py:14-17](file://app/wallet/services/compliance_engine.py#L14-L17)
- [regulatory_reporting.py:11-13](file://app/wallet/services/regulatory_reporting.py#L11-L13)
- [aml_service.py:10-16](file://app/compliance/aml_service.py#L10-L16)
- [aml_regulatory_service.py:16-25](file://app/compliance/aml_regulatory_service.py#L16-L25)

**Section sources**
- [AML_COMPLIANCE_GUIDE.md:207-259](file://Readme's/AML_COMPLIANCE_GUIDE.md#L207-L259)

## Performance Considerations
- Aggregation queries:
  - Use indexes on user_id and created_at to optimize daily aggregation.
  - Consider materialized views or scheduled jobs for high-volume environments.
- Pattern detection:
  - Limit scanning windows (e.g., 5 minutes for rapid succession) to reduce CPU usage.
  - Batch processing for STR/CTR generation during off-peak hours.
- Caching:
  - Cache sanctions screening results for short periods.
  - Cache recent transaction counts for hot users.
- Database load:
  - Avoid full table scans by filtering on status and date ranges.
  - Use group-by queries efficiently and avoid unnecessary joins.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing jurisdiction configuration:
  - Ensure an active JurisdictionProfile exists and has an IANA timezone.
  - Approved working calendars must include approval flag, source, approver, approval date, version, valid_from, valid_until, working_weekdays, and public_holidays.
- SLA computation failures:
  - Validate suspicion_formed_at is timezone-aware.
  - Confirm calendar coverage includes the due date.
- CTR/structuring detection not firing:
  - Verify jurisdiction cash_threshold_amount and structuring_band_percent.
  - Ensure transactions are completed and within the correct UTC bounds for the jurisdiction’s local day.
- STR generation empty:
  - Confirm period defaults and filters match expected data.
  - Check that suspicious pattern thresholds are met.
- Screening references:
  - Use validation helpers to ensure screening_result_id links are valid.
  - Run orphan reference checks periodically.

**Section sources**
- [aml_regulatory_service.py:148-276](file://app/compliance/aml_regulatory_service.py#L148-L276)
- [aml_regulatory_service.py:427-506](file://app/compliance/aml_regulatory_service.py#L427-L506)
- [aml_regulatory_service.py:569-608](file://app/compliance/aml_regulatory_service.py#L569-L608)

## Conclusion
The platform implements a layered AML system:
- Real-time detection and triage via wallet services.
- Robust regulatory submission and governance via the compliance layer.
- Jurisdiction-aware thresholds, SLAs, and identifiers enable international compliance.
- Structured payloads and goAML XML support FIU submission readiness.
- Retention policies and program governance provide auditability.

To reach audit-ready maturity, connect live sanctions/PEP feeds, automate CTR/structuring scheduling, enforce tipping-off controls, and integrate FIU submission transport.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Daily Reporting Thresholds and STR Generation
- Daily reporting threshold:
  - Wallet AML monitor uses a constant threshold to decide STR filing when combined with high-severity alerts.
  - Regulatory reporting service identifies large transactions above its own threshold.
- STR generation:
  - RegulatoryReportingService builds STR reports with suspicious transactions, counts, and totals.
  - AML Regulatory Service creates RegulatoryReport records with due dates and goAML XML.

**Section sources**
- [compliance_engine.py:193-249](file://app/wallet/services/compliance_engine.py#L193-L249)
- [regulatory_reporting.py:52-128](file://app/wallet/services/regulatory_reporting.py#L52-L128)
- [aml_regulatory_service.py:306-417](file://app/compliance/aml_regulatory_service.py#L306-L417)

### Country-Specific AML Requirements
- Jurisdiction profiles define:
  - Cash threshold amounts and currency point values.
  - STR/SAR filing SLAs in working days.
  - Supported report types.
  - Identifier types (NIN, URSB, TIN, BVN, etc.).
  - Retention years.
- Default FATF baseline applies to unknown jurisdictions.

**Section sources**
- [aml_regulatory_models.py:33-69](file://app/compliance/aml_regulatory_models.py#L33-L69)
- [aml_regulatory_service.py:33-84](file://app/compliance/aml_regulatory_service.py#L33-L84)

### Transaction Pattern Analysis and Risk Scoring Algorithms
- Patterns:
  - Amount relative to average.
  - New recipient.
  - Rapid succession.
  - New device/IP.
  - Off-hours.
  - KYC-limit breach.
- Risk scoring:
  - Additive weights mapped to risk levels.
  - Flags for high frequency, large amounts, structuring.
  - Sanctions/PEP confidence contributes to overall risk.

**Section sources**
- [suspicious_activity_service.py:29-96](file://app/wallet/services/suspicious_activity_service.py#L29-L96)
- [aml_service.py:375-444](file://app/compliance/aml_service.py#L375-L444)

### Automated Alert Generation and Audit Trail Maintenance
- Alerts:
  - FraudAlert instances created with risk score, patterns, and details.
  - Notifications sent where available.
- Audit trail:
  - BaseModel conventions ensure timestamps and soft delete.
  - Retention policies track aged records.
  - Compliance scorecard provides program-level metrics.

**Section sources**
- [suspicious_activity_service.py:194-259](file://app/wallet/services/suspicious_activity_service.py#L194-L259)
- [aml_regulatory_service.py:662-723](file://app/compliance/aml_regulatory_service.py#L662-L723)

### Integration with Regulatory Systems
- GoAML-style XML:
  - Generated immediately upon report creation.
  - Includes header, subject, activity, narrative, and metadata.
- Submission workflow:
  - Reports marked with external reference after FIU acknowledgement.
  - SLA timers ensure timely filing.

**Section sources**
- [aml_regulatory_service.py:306-417](file://app/compliance/aml_regulatory_service.py#L306-L417)