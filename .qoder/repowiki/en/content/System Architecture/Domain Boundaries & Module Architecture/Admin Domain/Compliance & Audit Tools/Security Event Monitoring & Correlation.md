# Security Event Monitoring & Correlation

<cite>
**Referenced Files in This Document**
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [forensic_audit.py](file://app/audit/forensic_audit.py)
- [models.py](file://app/audit/models.py)
- [routes.py](file://app/auth/routes.py)
- [services.py](file://app/auth/services.py)
- [security.py](file://app/utils/security.py)
- [aml_regulatory_service.py](file://app/compliance/aml_regulatory_service.py)
- [dashboard.html](file://templates/admin/compliance/dashboard.html)
- [aml_queue.html](file://templates/admin/compliance/aml_queue.html)
- [configure_fraud_detection.html](file://templates/owner/configure_fraud_detection.html)
- [test_forensic_audit.py](file://tests/test_forensic_audit.py)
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
This document describes the security event monitoring and correlation capabilities implemented in the application. It focuses on how authentication failures, authorization violations, privilege escalation attempts, and data access anomalies are ingested, classified, correlated, and surfaced for incident response. It also covers pattern recognition hooks, severity classification, alerting, dashboards, retention policies, secure storage, and forensic analysis tools.

## Project Structure
Security event monitoring spans several modules:
- Audit models and services define immutable logs for financial transactions, API calls, data access, security events, and data changes.
- Forensic audit service provides attempt/completion tracking, risk scoring, and blocked-action logging.
- Authentication routes emit security events on failed login attempts and integrate with rate limiting.
- Compliance and AML components generate alerts and manage retention policies.
- Admin and owner templates provide dashboards and configuration surfaces for fraud detection and suspicious patterns.

```mermaid
graph TB
subgraph "Audit Layer"
CA["Comprehensive Audit<br/>Financial / API / Data Access / Security / Change"]
FA["Forensic Audit Service<br/>Attempt / Completion / Blocked / Risk"]
AL["AuditLog Model<br/>Immutable audit trail"]
end
subgraph "Auth Layer"
AR["Auth Routes<br/>Login flow + Rate Limit"]
AS["Auth Services<br/>Emit auth events"]
end
subgraph "Compliance Layer"
AML["AML Regulatory Service<br/>Alerts + Retention"]
end
subgraph "UI Layer"
DASH["Compliance Dashboard"]
QUEUE["AML Queue"]
FCONF["Fraud Detection Config"]
end
AR --> CA
AR --> FA
AS --> CA
AS --> FA
CA --> AL
FA --> CA
AML --> DASH
AML --> QUEUE
FCONF --> AML
```

**Diagram sources**
- [comprehensive_audit.py:56-177](file://app/audit/comprehensive_audit.py#L56-L177)
- [comprehensive_audit.py:184-265](file://app/audit/comprehensive_audit.py#L184-L265)
- [comprehensive_audit.py:272-338](file://app/audit/comprehensive_audit.py#L272-L338)
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)
- [forensic_audit.py:39-115](file://app/audit/forensic_audit.py#L39-L115)
- [forensic_audit.py:117-187](file://app/audit/forensic_audit.py#L117-L187)
- [forensic_audit.py:189-254](file://app/audit/forensic_audit.py#L189-L254)
- [forensic_audit.py:256-300](file://app/audit/forensic_audit.py#L256-L300)
- [models.py:31-182](file://app/audit/models.py#L31-L182)
- [routes.py:922-944](file://app/auth/routes.py#L922-L944)
- [routes.py:1314-1350](file://app/auth/routes.py#L1314-L1350)
- [services.py:137-170](file://app/auth/services.py#L137-L170)
- [services.py:262-289](file://app/auth/services.py#L262-L289)
- [aml_regulatory_service.py:497-527](file://app/compliance/aml_regulatory_service.py#L497-L527)
- [aml_regulatory_service.py:662-692](file://app/compliance/aml_regulatory_service.py#L662-L692)
- [dashboard.html:1-258](file://templates/admin/compliance/dashboard.html#L1-L258)
- [aml_queue.html:126-181](file://templates/admin/compliance/aml_queue.html#L126-L181)
- [configure_fraud_detection.html:116-179](file://templates/owner/configure_fraud_detection.html#L116-L179)

**Section sources**
- [comprehensive_audit.py:56-177](file://app/audit/comprehensive_audit.py#L56-L177)
- [comprehensive_audit.py:184-265](file://app/audit/comprehensive_audit.py#L184-L265)
- [comprehensive_audit.py:272-338](file://app/audit/comprehensive_audit.py#L272-L338)
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)
- [forensic_audit.py:39-115](file://app/audit/forensic_audit.py#L39-L115)
- [forensic_audit.py:117-187](file://app/audit/forensic_audit.py#L117-L187)
- [forensic_audit.py:189-254](file://app/audit/forensic_audit.py#L189-L254)
- [forensic_audit.py:256-300](file://app/audit/forensic_audit.py#L256-L300)
- [models.py:31-182](file://app/audit/models.py#L31-L182)
- [routes.py:922-944](file://app/auth/routes.py#L922-L944)
- [routes.py:1314-1350](file://app/auth/routes.py#L1314-L1350)
- [services.py:137-170](file://app/auth/services.py#L137-L170)
- [services.py:262-289](file://app/auth/services.py#L262-L289)
- [aml_regulatory_service.py:497-527](file://app/compliance/aml_regulatory_service.py#L497-L527)
- [aml_regulatory_service.py:662-692](file://app/compliance/aml_regulatory_service.py#L662-L692)
- [dashboard.html:1-258](file://templates/admin/compliance/dashboard.html#L1-L258)
- [aml_queue.html:126-181](file://templates/admin/compliance/aml_queue.html#L126-L181)
- [configure_fraud_detection.html:116-179](file://templates/owner/configure_fraud_detection.html#L116-L179)

## Core Components
- SecurityEventLog: Immutable table for critical security events with severity classification and optional action_taken metadata.
- DataChangeLog: Immutable change log with redaction of sensitive fields and extra_data for correlation.
- AuditService: Unified interface to write financial, API, data access, security, and change logs.
- ForensicAuditService: Attempt/completion/blocked lifecycle, identity context capture, and basic risk scoring.
- Auth integration: Failed login attempts logged as security events; IP-based rate limiting and progressive delays.
- AML compliance: Alert generation and retention policy management.
- Dashboards: Compliance dashboard and AML queue display; owner-side fraud detection configuration.

Key responsibilities:
- Ingestion: Auth routes and services emit security events and change logs.
- Classification: Severity enum and risk score thresholds determine alerting.
- Correlation: audit_id and correlation_id link attempts to completions or blocks.
- Visibility: Dashboards and queues present alerts, pending reviews, and escalations.
- Retention: Default retention policies ensure long-term compliance storage.

**Section sources**
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)
- [forensic_audit.py:39-115](file://app/audit/forensic_audit.py#L39-L115)
- [forensic_audit.py:117-187](file://app/audit/forensic_audit.py#L117-L187)
- [forensic_audit.py:189-254](file://app/audit/forensic_audit.py#L189-L254)
- [forensic_audit.py:256-300](file://app/audit/forensic_audit.py#L256-L300)
- [routes.py:1314-1350](file://app/auth/routes.py#L1314-L1350)
- [services.py:262-289](file://app/auth/services.py#L262-L289)
- [aml_regulatory_service.py:662-692](file://app/compliance/aml_regulatory_service.py#L662-L692)
- [dashboard.html:1-258](file://templates/admin/compliance/dashboard.html#L1-L258)
- [aml_queue.html:126-181](file://templates/admin/compliance/aml_queue.html#L126-L181)
- [configure_fraud_detection.html:116-179](file://templates/owner/configure_fraud_detection.html#L116-L179)

## Architecture Overview
The system follows a layered architecture:
- Auth layer emits security events and integrates with Redis-based rate limiting.
- Audit layer persists immutable logs and provides unified interfaces.
- Forensic layer correlates attempts and completions, captures actor/effective identity, and computes risk scores.
- Compliance layer generates AML alerts and manages retention.
- UI layer exposes dashboards and configuration for operators.

```mermaid
sequenceDiagram
participant Client as "Client"
participant AuthRoutes as "Auth Routes"
participant AuthServices as "Auth Services"
participant Audit as "AuditService"
participant SecLog as "SecurityEventLog"
participant ChangeLog as "DataChangeLog"
participant Forensic as "ForensicAuditService"
participant AML as "AML Regulatory Service"
participant UI as "Dashboards"
Client->>AuthRoutes : POST /login
AuthRoutes->>AuthRoutes : Check IP rate limit
AuthRoutes->>AuthServices : authenticate_user()
AuthServices-->>AuthRoutes : result + payload
AuthRoutes->>Audit : security(event_type="failed_login_attempt")
Audit->>SecLog : log_event(severity=WARNING)
AuthRoutes->>AuthRoutes : Increment IP counter (Redis)
Note over AuthRoutes,SecLog : High-risk attempts may trigger Forensic logging
Forensic->>ChangeLog : log_change(operation="attempt_*")
Forensic->>SecLog : log_event(severity=WARNING if risk > 70)
AML->>UI : Alerts and patterns via AML queue
UI->>UI : Render compliance dashboard and AML queue
```

**Diagram sources**
- [routes.py:922-944](file://app/auth/routes.py#L922-L944)
- [routes.py:1314-1350](file://app/auth/routes.py#L1314-L1350)
- [services.py:137-170](file://app/auth/services.py#L137-L170)
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)
- [forensic_audit.py:39-115](file://app/audit/forensic_audit.py#L39-L115)
- [forensic_audit.py:117-187](file://app/audit/forensic_audit.py#L117-L187)
- [aml_regulatory_service.py:497-527](file://app/compliance/aml_regulatory_service.py#L497-L527)
- [dashboard.html:1-258](file://templates/admin/compliance/dashboard.html#L1-L258)
- [aml_queue.html:126-181](file://templates/admin/compliance/aml_queue.html#L126-L181)

## Detailed Component Analysis

### SecurityEventLog and AuditService
- SecurityEventLog stores event_type, severity, user context, description, extra_data, and optional action_taken/handled metadata.
- AuditService.security maps legacy parameters and delegates to SecurityEventLog.log_event.
- Severity validation ensures robustness against invalid inputs; critical events produce high-priority logs.

```mermaid
classDiagram
class SecurityEventLog {
+event_type : string
+severity : AuditSeverity
+user_id : int
+ip_address : string
+user_agent : string
+description : text
+extra_data : json
+action_taken : string
+handled_by : int
+handled_at : datetime
+log_event(event_type, severity, description, user_id, ip_address, **kwargs) void
}
class AuditService {
+financial(**kwargs) FinancialAuditLog
+api_call(**kwargs) APIAuditLog
+data_access(**kwargs) DataAccessLog
+security(**kwargs) void
+data_change(**kwargs) void
}
AuditService --> SecurityEventLog : "delegates security()"
```

**Diagram sources**
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)

**Section sources**
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)

### ForensicAuditService: Attempt/Completion/Blocked Lifecycle
- log_attempt records an attempted operation with actor/effective identity, request metadata, correlation_id, and optional risk_score.
- log_completion updates the audit trail with completion status and review details.
- log_blocked records blocked operations and emits a corresponding security event.
- get_suspicious_patterns is a placeholder for future pattern detection logic.

```mermaid
flowchart TD
Start([Start]) --> Attempt["log_attempt()<br/>Create audit_id<br/>Capture actor/effective<br/>Write DataChangeLog"]
Attempt --> RiskCheck{"risk_score > 70?"}
RiskCheck --> |Yes| EmitHigh["SecurityEventLog.log_event(severity=WARNING)"]
RiskCheck --> |No| SkipEmit["No high-risk event"]
EmitHigh --> Complete["log_completion()<br/>Update status<br/>Record reviewed_by"]
SkipEmit --> Complete
Complete --> End([End])
```

**Diagram sources**
- [forensic_audit.py:39-115](file://app/audit/forensic_audit.py#L39-L115)
- [forensic_audit.py:117-187](file://app/audit/forensic_audit.py#L117-L187)
- [forensic_audit.py:189-254](file://app/audit/forensic_audit.py#L189-L254)

**Section sources**
- [forensic_audit.py:39-115](file://app/audit/forensic_audit.py#L39-L115)
- [forensic_audit.py:117-187](file://app/audit/forensic_audit.py#L117-L187)
- [forensic_audit.py:189-254](file://app/audit/forensic_audit.py#L189-L254)
- [forensic_audit.py:256-300](file://app/audit/forensic_audit.py#L256-L300)

### Authentication Failure Ingestion and Rate Limiting
- Failed login attempts are logged as security events with WARNING severity.
- IP-based rate limiting uses Redis counters and progressive delays to mitigate brute force attacks.
- Account lockout messages inform users when thresholds are exceeded.

```mermaid
sequenceDiagram
participant Client as "Client"
participant AuthRoutes as "Auth Routes"
participant Redis as "Redis"
participant Audit as "AuditService"
participant SecLog as "SecurityEventLog"
Client->>AuthRoutes : POST /login
AuthRoutes->>Redis : GET login_ip : {ip}
Redis-->>AuthRoutes : attempts
AuthRoutes->>AuthRoutes : Apply progressive delay if needed
AuthRoutes->>Audit : security(event_type="failed_login_attempt", severity=WARNING)
Audit->>SecLog : log_event(...)
AuthRoutes->>Redis : INCR login_ip : {ip}, EXPIRE 900s
AuthRoutes-->>Client : Login failure message
```

**Diagram sources**
- [routes.py:922-944](file://app/auth/routes.py#L922-L944)
- [routes.py:1314-1350](file://app/auth/routes.py#L1314-L1350)
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)

**Section sources**
- [routes.py:922-944](file://app/auth/routes.py#L922-L944)
- [routes.py:1314-1350](file://app/auth/routes.py#L1314-L1350)
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)

### Data Access Anomalies and Sensitive Data Protection
- DataAccessLog tracks who accessed whose data, including purpose and legal basis.
- DataChangeLog sanitizes sensitive fields (passwords, secrets, account numbers) before persistence.
- Encryption utilities enforce environment-specific key requirements and provide hashing/masking helpers.

```mermaid
classDiagram
class DataAccessLog {
+accessed_by : int
+subject_user_id : int
+access_type : DataAccessType
+data_category : string
+resource_type : string
+resource_id : string
+fields_accessed : json
+purpose : string
+legal_basis : string
+ip_address : string
+user_agent : string
+log_access(accessed_by, subject_user_id, access_type, data_category, purpose, legal_basis, **kwargs) DataAccessLog
}
class DataChangeLog {
+public_id : string
+entity_type : string
+entity_id : string
+operation : string
+old_value : json
+new_value : json
+changed_by : int
+ip_address : string
+user_agent : string
+extra_data : json
+log_change(entity_type, entity_id, operation, old_value, new_value, changed_by, ip_address, user_agent, extra_data) void
}
class SecurityUtils {
+encrypt_field(data) string
+decrypt_field(encrypted_data) string
+hash_field(data, salt) tuple
+mask_sensitive_data(data, visible_chars) string
}
DataAccessLog --> SecurityUtils : "uses masking/hashing"
DataChangeLog --> SecurityUtils : "sanitization"
```

**Diagram sources**
- [comprehensive_audit.py:272-338](file://app/audit/comprehensive_audit.py#L272-L338)
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)
- [security.py:175-213](file://app/utils/security.py#L175-L213)
- [security.py:215-237](file://app/utils/security.py#L215-L237)
- [security.py:514-529](file://app/utils/security.py#L514-L529)

**Section sources**
- [comprehensive_audit.py:272-338](file://app/audit/comprehensive_audit.py#L272-L338)
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)
- [security.py:175-213](file://app/utils/security.py#L175-L213)
- [security.py:215-237](file://app/utils/security.py#L215-L237)
- [security.py:514-529](file://app/utils/security.py#L514-L529)

### Pattern Recognition and Threat Indicators
- ForensicAuditService.get_suspicious_patterns is a placeholder for implementing pattern detection such as brute force, account takeover, and insider threat indicators.
- Basic risk scoring in calculate_risk_score adds points for sensitive actions and entities; thresholds can be extended to detect anomalous behavior.
- Owner-side configuration enables toggles for velocity checks, unusual patterns, and new-account large transfer checks.

```mermaid
flowchart TD
Input["User Action Context<br/>action, entity_type, details"] --> Score["calculate_risk_score()<br/>Add points for sensitive actions/entities"]
Score --> Threshold{"Score >= threshold?"}
Threshold --> |Yes| Flag["Flag as suspicious<br/>Optionally emit SecurityEventLog"]
Threshold --> |No| Pass["Continue normal flow"]
Flag --> Review["Review in AML queue / Compliance dashboard"]
Pass --> End([End])
Review --> End
```

**Diagram sources**
- [forensic_audit.py:430-459](file://app/audit/forensic_audit.py#L430-L459)
- [configure_fraud_detection.html:116-179](file://templates/owner/configure_fraud_detection.html#L116-L179)

**Section sources**
- [forensic_audit.py:430-459](file://app/audit/forensic_audit.py#L430-L459)
- [configure_fraud_detection.html:116-179](file://templates/owner/configure_fraud_detection.html#L116-L179)

### Severity Classification and Automatic Alerting
- SecurityEventLog enforces AuditSeverity enum values and defaults to INFO for invalid inputs.
- Critical events produce high-priority logs; WARNING-level events are emitted for high-risk attempts from ForensicAuditService.
- AML regulatory service creates alerts and supports retention policies for long-term storage.

```mermaid
stateDiagram-v2
[*] --> Classified
Classified --> INFO : "Invalid or low-risk input"
Classified --> WARNING : "High-risk attempt detected"
Classified --> CRITICAL : "Critical security event"
WARNING --> Alerted : "Emit warning event"
CRITICAL --> Alerted : "Emit critical event"
Alerted --> Stored : "Persist in security_event_logs"
Stored --> [*]
```

**Diagram sources**
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)
- [forensic_audit.py:105-113](file://app/audit/forensic_audit.py#L105-L113)
- [aml_regulatory_service.py:497-527](file://app/compliance/aml_regulatory_service.py#L497-L527)

**Section sources**
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)
- [forensic_audit.py:105-113](file://app/audit/forensic_audit.py#L105-L113)
- [aml_regulatory_service.py:497-527](file://app/compliance/aml_regulatory_service.py#L497-L527)

### Security Dashboard and Real-Time Visibility
- The compliance dashboard displays KYC pending, payouts queue, AML alerts, open cases, and quick actions.
- The AML queue template renders pattern alerts with severity badges and timestamps.
- Auto-refresh is enabled for operational visibility.

```mermaid
graph TB
D["Compliance Dashboard"] --> Stats["Stats Grid<br/>KYC / Payouts / AML / Cases"]
D --> KYC["KYC Review Queue"]
D --> Payouts["Payouts Queue"]
D --> Escalations["Escalations"]
D --> QuickActions["Quick Actions"]
Q["AML Queue"] --> Patterns["Pattern Alerts<br/>Severity + Detected At"]
```

**Diagram sources**
- [dashboard.html:1-258](file://templates/admin/compliance/dashboard.html#L1-L258)
- [aml_queue.html:126-181](file://templates/admin/compliance/aml_queue.html#L126-L181)

**Section sources**
- [dashboard.html:1-258](file://templates/admin/compliance/dashboard.html#L1-L258)
- [aml_queue.html:126-181](file://templates/admin/compliance/aml_queue.html#L126-L181)

### Retention Policies and Secure Storage
- Default retention policies cover KYC, transaction, regulatory report, AML screening, and audit logs with configurable years.
- SecurityEventLog and DataChangeLog store immutable records with indexes for efficient querying.
- Encryption utilities require persistent keys in deployed environments and provide hashing/masking for sensitive data.

```mermaid
flowchart TD
Policy["ensure_default_retention_policies()"] --> Create["Create RetentionPolicy rows"]
Create --> Enabled["is_enabled = True"]
Enabled --> Summary["get_retention_summary()<br/>Compute aged counts"]
Summary --> Report["Retention summary for compliance"]
```

**Diagram sources**
- [aml_regulatory_service.py:662-692](file://app/compliance/aml_regulatory_service.py#L662-L692)
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)
- [security.py:102-127](file://app/utils/security.py#L102-L127)
- [security.py:175-213](file://app/utils/security.py#L175-L213)

**Section sources**
- [aml_regulatory_service.py:662-692](file://app/compliance/aml_regulatory_service.py#L662-L692)
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)
- [security.py:102-127](file://app/utils/security.py#L102-L127)
- [security.py:175-213](file://app/utils/security.py#L175-L213)

### Integration with External SIEM and Automated Response
- Security events are persisted with structured metadata suitable for export to external SIEM systems.
- ForensicAuditService links attempts and completions via audit_id/correlation_id, enabling automated workflows to correlate events across systems.
- Notification services support internal and external notifications for compliance cases and escalations.

```mermaid
sequenceDiagram
participant App as "Application"
participant SIEM as "External SIEM"
participant Notify as "NotificationService"
participant Case as "Compliance Case"
App->>SIEM : Export security_event_logs entries
App->>Notify : Send compliance case notifications
Notify->>Case : Update assigned_to / status
Case-->>Notify : Escalation events
Notify-->>App : Role-based alerts (owner/super_admin/admin)
```

**Diagram sources**
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)
- [forensic_audit.py:39-115](file://app/audit/forensic_audit.py#L39-L115)
- [notifications/services.py:2306-2395](file://app/notiﬁcations/services.py#L2306-L2395)

**Section sources**
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)
- [forensic_audit.py:39-115](file://app/audit/forensic_audit.py#L39-L115)
- [notifications/services.py:2306-2395](file://app/notiﬁcations/services.py#L2306-L2395)

### Forensic Analysis Tools
- ForensicAuditService.get_audit_timeline returns chronological records for an entity, including attempt/completion states and review notes.
- Tests validate that log_attempt/log_completion/log_blocked correctly interact with DataChangeLog and SecurityEventLog.
- Risk scoring tests confirm bounded integer outputs for audit events.

```mermaid
flowchart TD
Query["get_audit_timeline(entity_type, entity_id, days)"] --> Fetch["Fetch DataChangeLog entries"]
Fetch --> Map["Map extra_data fields<br/>audit_id, status, timestamps"]
Map --> Result["Return timeline list"]
```

**Diagram sources**
- [forensic_audit.py:301-335](file://app/audit/forensic_audit.py#L301-L335)
- [test_forensic_audit.py:1-105](file://tests/test_forensic_audit.py#L1-L105)

**Section sources**
- [forensic_audit.py:301-335](file://app/audit/forensic_audit.py#L301-L335)
- [test_forensic_audit.py:1-105](file://tests/test_forensic_audit.py#L1-L105)

## Dependency Analysis
- Auth routes depend on AuditService and Redis for rate limiting; they emit security events on failed login attempts.
- ForensicAuditService depends on DataChangeLog and SecurityEventLog; it optionally emits high-risk security events.
- Compliance module depends on RetentionPolicy and alert models; it provides retention summaries and alert creation.
- Dashboards depend on compliance data and AML queue endpoints.

```mermaid
graph TB
AR["Auth Routes"] --> AUD["AuditService"]
AR --> RED["Redis"]
AUD --> SEL["SecurityEventLog"]
AUD --> DCL["DataChangeLog"]
FA["ForensicAuditService"] --> DCL
FA --> SEL
AML["AML Regulatory Service"] --> RP["RetentionPolicy"]
DASH["Compliance Dashboard"] --> AML
QUEUE["AML Queue"] --> AML
```

**Diagram sources**
- [routes.py:1314-1350](file://app/auth/routes.py#L1314-L1350)
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)
- [forensic_audit.py:39-115](file://app/audit/forensic_audit.py#L39-L115)
- [aml_regulatory_service.py:662-692](file://app/compliance/aml_regulatory_service.py#L662-L692)
- [dashboard.html:1-258](file://templates/admin/compliance/dashboard.html#L1-L258)
- [aml_queue.html:126-181](file://templates/admin/compliance/aml_queue.html#L126-L181)

**Section sources**
- [routes.py:1314-1350](file://app/auth/routes.py#L1314-L1350)
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)
- [forensic_audit.py:39-115](file://app/audit/forensic_audit.py#L39-L115)
- [aml_regulatory_service.py:662-692](file://app/compliance/aml_regulatory_service.py#L662-L692)
- [dashboard.html:1-258](file://templates/admin/compliance/dashboard.html#L1-L258)
- [aml_queue.html:126-181](file://templates/admin/compliance/aml_queue.html#L126-L181)

## Performance Considerations
- Use direct SQL inserts for audit writes to avoid ORM autoflush warnings during flush events.
- Indexes on event_type, severity, user_id, ip_address, and entity/entity_id improve query performance for dashboards and timelines.
- Redis-backed rate limiting reduces database load during brute force mitigation.
- Sanitization and encryption should be applied selectively to minimize overhead on high-volume paths.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Invalid severity values default to INFO; check logs for warnings when callers pass unexpected types.
- If Redis is unavailable, auth routes continue without IP checks; verify REDIS_URL and client availability in production.
- Ensure ENCRYPTION_KEY is configured in deployed environments; otherwise, encryption utilities will raise errors or use development-only keys.
- For missing AML alerts, verify retention policies are created and AML alert generation runs successfully.

**Section sources**
- [comprehensive_audit.py:386-398](file://app/audit/comprehensive_audit.py#L386-L398)
- [routes.py:922-944](file://app/auth/routes.py#L922-L944)
- [security.py:102-127](file://app/utils/security.py#L102-L127)
- [aml_regulatory_service.py:662-692](file://app/compliance/aml_regulatory_service.py#L662-L692)

## Conclusion
The security event monitoring and correlation system provides robust ingestion, classification, and persistence of security-relevant events. Forensic auditing links attempts to completions or blocks, while dashboards and AML queues offer operational visibility. Retention policies and secure storage mechanisms support compliance and post-incident analysis. Extending pattern recognition and SIEM integrations will further strengthen threat detection and automated response.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices
- Security utilities include password hashing, token generation, CSRF validation, and input sanitization helpers used across security-sensitive flows.

**Section sources**
- [security.py:358-368](file://app/utils/security.py#L358-L368)
- [security.py:370-397](file://app/utils/security.py#L370-L397)
- [security.py:399-433](file://app/utils/security.py#L399-L433)
- [security.py:435-479](file://app/utils/security.py#L435-L479)
- [security.py:481-512](file://app/utils/security.py#L481-L512)
- [security.py:514-529](file://app/utils/security.py#L514-L529)
- [security.py:531-544](file://app/utils/security.py#L531-L544)
- [security.py:546-573](file://app/utils/security.py#L546-L573)