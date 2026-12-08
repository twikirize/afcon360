# Audit & Compliance System

<cite>
**Referenced Files in This Document**
- [forensic_audit.py](file://app/audit/forensic_audit.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [models.py](file://app/audit/models.py)
- [__init__.py](file://app/audit/__init__.py)
- [payout_service.py](file://app/wallet/services/payout_service.py)
- [sessions.py](file://app/auth/sessions.py)
- [aml_regulatory_service.py](file://app/compliance/aml_regulatory_service.py)
- [regulator_service.py](file://app/wallet/services/regulator_service.py)
- [admin_routes.py](file://app/admin/routes.py)
- [auditor_routes.py](file://app/admin/auditor/routes.py)
- [generate_report.html](file://templates/admin/compliance/generate_report.html)
- [aml_reports.html](file://templates/admin/compliance/aml_reports.html)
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
This document describes the audit and compliance system with a focus on forensic audit trails, security event logging, and regulatory reporting. It explains how ForensicAuditService captures detailed user actions, system events, and security incidents; how comprehensive audit logging supports correlation IDs, IP tracking, and user agent capture; and how compliance reports are generated for audit summaries and regulatory documentation. It also covers data retention, query interfaces, real-time monitoring hooks, performance considerations, and integration points with compliance frameworks.

## Project Structure
The audit subsystem is organized under `app/audit` and integrates with wallet, auth, admin, and compliance modules:

```mermaid
graph TB
subgraph "Audit Core"
A["ForensicAuditService<br/>attempt / completion / blocked"]
B["Comprehensive Audit Models<br/>Financial / API / Data Access / Security / Change"]
C["Unified AuditLog Model"]
end
subgraph "Consumers"
W["Wallet Payout Service"]
S["Auth Sessions"]
R["Regulator Reporting"]
D["Admin Auditor Routes"]
end
A --> B
B --> C
W --> A
S --> B
R --> B
D --> B
```

**Diagram sources**
- [forensic_audit.py:39-460](file://app/audit/forensic_audit.py#L39-L460)
- [comprehensive_audit.py:56-517](file://app/audit/comprehensive_audit.py#L56-L517)
- [models.py:31-182](file://app/audit/models.py#L31-L182)
- [payout_service.py:281-295](file://app/wallet/services/payout_service.py#L281-L295)
- [sessions.py:129-167](file://app/auth/sessions.py#L129-L167)
- [regulator_service.py:241-274](file://app/wallet/services/regulator_service.py#L241-L274)
- [admin_routes.py:1765-1869](file://app/admin/routes.py#L1765-L1869)
- [auditor_routes.py:35-65](file://app/admin/auditor/routes.py#L35-L65)

**Section sources**
- [forensic_audit.py:1-460](file://app/audit/forensic_audit.py#L1-L460)
- [comprehensive_audit.py:1-823](file://app/audit/comprehensive_audit.py#L1-L823)
- [models.py:1-182](file://app/audit/models.py#L1-L182)
- [__init__.py:1-48](file://app/audit/__init__.py#L1-L48)

## Core Components
- ForensicAuditService: Centralized service for attempt/completion/blocked audit trails with correlation IDs, IP/user-agent/session capture, actor/effective identity, and risk scoring.
- Comprehensive Audit Models: FinancialAuditLog, APIAuditLog, DataAccessLog, SecurityEventLog, DataChangeLog, plus unified AuditLog model.
- AuditService: Unified interface routing to appropriate log tables and helpers for role changes and moderator views.
- Compliance Integration: Regulatory report creation, retention policies, and regulator-facing report generation.

Key responsibilities:
- Capture high-fidelity context (actor vs effective user, IP, user agent, session).
- Maintain immutable, indexed audit records across financial, API, access, security, and change domains.
- Provide query surfaces for timelines, pending reviews, blocked attempts, and suspicious patterns.
- Support compliance reporting and retention policy management.

**Section sources**
- [forensic_audit.py:39-460](file://app/audit/forensic_audit.py#L39-L460)
- [comprehensive_audit.py:56-517](file://app/audit/comprehensive_audit.py#L56-L517)
- [models.py:31-182](file://app/audit/models.py#L31-L182)
- [comprehensive_audit.py:524-823](file://app/audit/comprehensive_audit.py#L524-L823)

## Architecture Overview
The audit architecture separates concerns between forensic lifecycle tracking and domain-specific audit models.

```mermaid
classDiagram
class ForensicAuditService {
+log_attempt(...)
+log_completion(...)
+log_blocked(...)
+log_action(...)
+get_audit_timeline(...)
+get_pending_reviews(...)
+get_blocked_attempts(...)
+calculate_risk_score(...)
}
class DataChangeLog {
+log_change(...)
+query
}
class SecurityEventLog {
+log_event(...)
}
class FinancialAuditLog {
+log_transaction(...)
}
class APIAuditLog {
+log_api_call(...)
}
class DataAccessLog {
+log_access(...)
}
class AuditService {
+financial(...)
+api_call(...)
+data_access(...)
+security(...)
+data_change(...)
+compliance(...)
+log_role_change(...)
+moderator_view(...)
}
class AuditLog {
+log(...)
+log_instance(...)
+recent_audits(...)
}
ForensicAuditService --> DataChangeLog : "writes attempt/completion/blocked"
ForensicAuditService --> SecurityEventLog : "high-risk events"
AuditService --> FinancialAuditLog
AuditService --> APIAuditLog
AuditService --> DataAccessLog
AuditService --> SecurityEventLog
AuditService --> DataChangeLog
AuditService --> AuditLog
```

**Diagram sources**
- [forensic_audit.py:39-460](file://app/audit/forensic_audit.py#L39-L460)
- [comprehensive_audit.py:56-517](file://app/audit/comprehensive_audit.py#L56-L517)
- [comprehensive_audit.py:524-823](file://app/audit/comprehensive_audit.py#L524-L823)
- [models.py:31-182](file://app/audit/models.py#L31-L182)

## Detailed Component Analysis

### ForensicAuditService
ForensicAuditService provides an attempt/completion lifecycle for sensitive operations, capturing rich context and enabling compliance review.

- Attempt logging:
  - Captures actor and effective user via RequestContext when available.
  - Resolves IP address, user agent, and session ID from Flask request/session if present.
  - Writes a DataChangeLog entry with operation prefixed by action (e.g., `attempt_<action>`), status `pending`, and structured extra_data including correlation_id, attempted_at, details, actor/effective user IDs, and optional risk score.
  - If risk score exceeds threshold, logs a SecurityEventLog warning.

- Completion logging:
  - Records a separate DataChangeLog entry with operation `completion`, status updated, reviewed_by, review_notes, result_details, completed_at, and actor/effective user metadata.

- Blocked logging:
  - Records `blocked_<action>` with old/new values, reason, and associated SecurityEventLog warning.

- Convenience method:
  - `log_action` maps legacy resource_type/resource_id/details onto attempt+completion flow.

- Query helpers:
  - `get_audit_timeline`: returns ordered timeline for entity within days window.
  - `get_pending_reviews`: lists pending items with waiting hours calculation.
  - `get_blocked_attempts`: recent blocked attempts since timestamp.
  - `calculate_risk_score`: basic scoring logic for sensitive actions/entities.

```mermaid
sequenceDiagram
participant Caller as "Caller Code"
participant FAS as "ForensicAuditService"
participant DCL as "DataChangeLog"
participant SEL as "SecurityEventLog"
Caller->>FAS : log_attempt(entity_type, entity_id, action, ...)
FAS->>FAS : resolve actor/effective, ip, ua, session
FAS->>DCL : log_change(operation="attempt_*", extra_data={correlation_id,...})
alt risk_score > 70
FAS->>SEL : log_event(severity=WARNING, extra_data={audit_id,...})
end
Caller-->>FAS : audit_id
Caller->>FAS : log_completion(audit_id, status, reviewed_by, ...)
FAS->>DCL : log_change(operation="completion", extra_data={completed_at,...})
```

**Diagram sources**
- [forensic_audit.py:42-115](file://app/audit/forensic_audit.py#L42-L115)
- [forensic_audit.py:117-187](file://app/audit/forensic_audit.py#L117-L187)
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)

Practical usage examples:
- Wallet payout completion:
  - The payout service calls `ForensicAuditService.log_completion` with audit_id, status, reviewer, notes, and result payload. See [payout_service.py:281-295](file://app/wallet/services/payout_service.py#L281-L295).
- Session creation security event:
  - Auth sessions create a device session and emit a security event via `AuditService.security`. See [sessions.py:129-167](file://app/auth/sessions.py#L129-L167).

**Section sources**
- [forensic_audit.py:39-460](file://app/audit/forensic_audit.py#L39-L460)
- [payout_service.py:281-295](file://app/wallet/services/payout_service.py#L281-L295)
- [sessions.py:129-167](file://app/auth/sessions.py#L129-L167)

### Comprehensive Audit Models and AuditService
The comprehensive audit layer defines domain-specific immutable logs and a unified service facade.

- FinancialAuditLog: Immutable financial transaction audit with balances, fees, exchange rates, payment provider info, risk flags, and indexes for reconciliation and reporting.
- APIAuditLog: Third-party API call tracking with request/response payloads (sanitized), latency, retries, and correlation IDs.
- DataAccessLog: GDPR-sensitive access tracking with subject, accessor, purpose, legal basis, and fields accessed.
- SecurityEventLog: Security-relevant events with severity, description, response actions, and handling metadata.
- DataChangeLog: Generic change log with sanitized old/new values, public_id, and indexes for entity and actor queries.
- AuditService: Unified methods to route writes to appropriate tables, map legacy parameters, and provide helper utilities like role-change logging and moderator view logging.

```mermaid
flowchart TD
Start(["AuditService call"]) --> Type{"Which domain?"}
Type --> |Financial| Fin["FinancialAuditLog.log_transaction"]
Type --> |API| Api["APIAuditLog.log_api_call"]
Type --> |DataAccess| Acc["DataAccessLog.log_access"]
Type --> |Security| Sec["SecurityEventLog.log_event"]
Type --> |DataChange| Chg["DataChangeLog.log_change"]
Fin --> Commit["db.session.commit()"]
Api --> Commit
Acc --> Commit
Sec --> Direct["Direct INSERT bypasses ORM flush"]
Chg --> Direct
Commit --> End(["Done"])
Direct --> End
```

**Diagram sources**
- [comprehensive_audit.py:56-177](file://app/audit/comprehensive_audit.py#L56-L177)
- [comprehensive_audit.py:184-265](file://app/audit/comprehensive_audit.py#L184-L265)
- [comprehensive_audit.py:272-338](file://app/audit/comprehensive_audit.py#L272-L338)
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)

**Section sources**
- [comprehensive_audit.py:56-517](file://app/audit/comprehensive_audit.py#L56-L517)
- [comprehensive_audit.py:524-823](file://app/audit/comprehensive_audit.py#L524-L823)

### AuditLog Model
AuditLog is the canonical platform audit trail model with read-only aliases for compatibility and writers that do not commit automatically.

- Columns include user/org references, action, resource type/id, IP, user agent, device id, and structured meta.
- Read-only properties expose target_type/target_id, actor/actor_id, changes, and correlation_id.
- Writers:
  - `log(...)`: creates entry without committing; caller owns transaction.
  - `log_instance(...)`: instance-based writer deriving resource and actor from objects and optionally request context.
- Utility: `recent_audits(...)` for quick listing.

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
```

**Diagram sources**
- [models.py:31-182](file://app/audit/models.py#L31-L182)

**Section sources**
- [models.py:1-182](file://app/audit/models.py#L1-L182)

### Compliance Reporting and Retention
Compliance reporting spans regulatory report creation, retention policies, and regulator-facing exports.

- Regulatory report creation:
  - Builds structured payload, computes due dates using jurisdiction calendars, serializes goAML-style XML, and persists report state.
- Retention policies:
  - Default policies for KYC, transactions, regulatory reports, AML screening, and audit logs; summary utility calculates aged counts.
- Regulator service:
  - Generates full compliance reports, encrypts output when configured, and logs generation via `AuditService.compliance`.

```mermaid
sequenceDiagram
participant Admin as "Admin UI"
participant RegSvc as "RegulatorService"
participant Comp as "Compliance/Audit"
participant DB as "Database"
Admin->>RegSvc : generate(report_type, start, end)
RegSvc->>Comp : _generate_full_compliance_report(...)
Comp-->>RegSvc : report_data
RegSvc->>RegSvc : encrypt if fernet enabled
RegSvc->>Comp : AuditService.compliance(action="report_generated", ...)
RegSvc-->>Admin : success + encrypted payload
```

**Diagram sources**
- [aml_regulatory_service.py:306-379](file://app/compliance/aml_regulatory_service.py#L306-L379)
- [aml_regulatory_service.py:662-692](file://app/compliance/aml_regulatory_service.py#L662-L692)
- [regulator_service.py:241-274](file://app/wallet/services/regulator_service.py#L241-L274)

**Section sources**
- [aml_regulatory_service.py:306-379](file://app/compliance/aml_regulatory_service.py#L306-L379)
- [aml_regulatory_service.py:662-692](file://app/compliance/aml_regulatory_service.py#L662-L692)
- [regulator_service.py:241-274](file://app/wallet/services/regulator_service.py#L241-L274)

### Query Interfaces and Real-Time Monitoring Hooks
- Admin auditor dashboard:
  - Aggregates counts for financial, security, data access, and API audit logs; shows recent high-severity security events and large transactions.
- Export endpoints:
  - Filterable CSV export for financial, security, and data access logs with date range and user filters.
- Forensic logs page:
  - Paginated retrieval of forensic logs for auditors.

```mermaid
flowchart TD
QStart(["Admin Request"]) --> Filter["Apply filters:<br/>start_date, end_date, user_id"]
Filter --> Query["Query selected log table(s)"]
Query --> Limit["Limit results"]
Limit --> Render["Render dashboard or CSV"]
Render --> QEnd(["Response"])
```

**Diagram sources**
- [auditor_routes.py:35-65](file://app/admin/auditor/routes.py#L35-L65)
- [admin_routes.py:1765-1869](file://app/admin/routes.py#L1765-L1869)

**Section sources**
- [auditor_routes.py:35-65](file://app/admin/auditor/routes.py#L35-L65)
- [admin_routes.py:1765-1869](file://app/admin/routes.py#L1765-L1869)

## Dependency Analysis
- ForensicAuditService depends on:
  - DataChangeLog and SecurityEventLog from comprehensive_audit.
  - Optional Flask request/session/context for IP, user agent, session, and actor resolution.
- ComprehensiveAudit models depend on:
  - SQLAlchemy models and enums from app.utils.enums.
  - Database session/connection for direct inserts where needed.
- Consumers:
  - Wallet payout service uses ForensicAuditService for completion auditing.
  - Auth sessions emit security events via AuditService.
  - Admin routes and auditor dashboard query multiple audit tables for dashboards and exports.
  - Compliance services integrate with AuditService.compliance and generate regulatory reports.

```mermaid
graph LR
FAS["ForensicAuditService"] --> DCL["DataChangeLog"]
FAS --> SEL["SecurityEventLog"]
CAS["AuditService"] --> FIN["FinancialAuditLog"]
CAS --> API["APIAuditLog"]
CAS --> DAC["DataAccessLog"]
CAS --> SEC["SecurityEventLog"]
CAS --> CHG["DataChangeLog"]
CAS --> AUD["AuditLog"]
WAL["PayoutService"] --> FAS
AUTH["Sessions"] --> CAS
ADM["Admin Routes"] --> FIN
ADM --> SEC
ADM --> DAC
REG["RegulatorService"] --> CAS
```

**Diagram sources**
- [forensic_audit.py:39-460](file://app/audit/forensic_audit.py#L39-L460)
- [comprehensive_audit.py:56-517](file://app/audit/comprehensive_audit.py#L56-L517)
- [comprehensive_audit.py:524-823](file://app/audit/comprehensive_audit.py#L524-L823)
- [payout_service.py:281-295](file://app/wallet/services/payout_service.py#L281-L295)
- [sessions.py:129-167](file://app/auth/sessions.py#L129-L167)
- [admin_routes.py:1765-1869](file://app/admin/routes.py#L1765-L1869)
- [regulator_service.py:241-274](file://app/wallet/services/regulator_service.py#L241-L274)

**Section sources**
- [forensic_audit.py:39-460](file://app/audit/forensic_audit.py#L39-L460)
- [comprehensive_audit.py:56-517](file://app/audit/comprehensive_audit.py#L56-L517)
- [comprehensive_audit.py:524-823](file://app/audit/comprehensive_audit.py#L524-L823)
- [payout_service.py:281-295](file://app/wallet/services/payout_service.py#L281-L295)
- [sessions.py:129-167](file://app/auth/sessions.py#L129-L167)
- [admin_routes.py:1765-1869](file://app/admin/routes.py#L1765-L1869)
- [regulator_service.py:241-274](file://app/wallet/services/regulator_service.py#L241-L274)

## Performance Considerations
- High-volume logging:
  - SecurityEventLog and DataChangeLog use direct connection.execute inserts to avoid ORM autoflush warnings during flush events.
  - Indexes on key columns (entity_type, entity_id, changed_by, created_at, user_id, status, currency, aml_flagged) support efficient filtering and aggregation.
- Sanitization overhead:
  - DataChangeLog sanitizes sensitive keys in old_value/new_value dicts; ensure callers pass minimal necessary data to reduce CPU cost.
- Pagination and limits:
  - Admin and auditor endpoints apply limits (e.g., 100–1000 rows) to prevent heavy loads.
- Timezone-aware queries:
  - Ensure timestamps are timezone-aware before comparisons to avoid errors and ensure correct filtering.
- Archival strategies:
  - Use retention policies and scheduled tasks to archive or purge older logs according to compliance requirements.
  - Encrypt sensitive report outputs when exporting to regulators.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Missing Flask context:
  - ForensicAuditService gracefully handles missing request/session/context by skipping IP/user-agent/session resolution and continuing with provided parameters.
- Invalid severity values:
  - SecurityEventLog.log_event normalizes string severities and defaults to INFO when invalid; check logs for warnings.
- Role change logging failures:
  - AuditService.role change helpers catch exceptions, log errors, and rollback sessions; verify user lookups and permissions.
- Test coverage:
  - Unit tests validate blocked attempts and risk scoring behavior.

**Section sources**
- [forensic_audit.py:117-187](file://app/audit/forensic_audit.py#L117-L187)
- [comprehensive_audit.py:376-418](file://app/audit/comprehensive_audit.py#L376-L418)
- [comprehensive_audit.py:642-692](file://app/audit/comprehensive_audit.py#L642-L692)
- [test_forensic_audit.py:75-105](file://tests/test_forensic_audit.py#L75-L105)

## Conclusion
The audit and compliance system provides robust forensic audit trails, comprehensive security event logging, and strong regulatory reporting capabilities. ForensicAuditService ensures attempt/completion/blocked lifecycle tracking with rich context, while comprehensive audit models and AuditService offer domain-specific immutability and unified access. Admin and auditor interfaces enable querying, dashboards, and exports, and compliance services integrate retention policies and regulator-facing report generation. With careful indexing, sanitization, and archival strategies, the system scales to high-volume environments while meeting regulatory requirements.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Practical Examples

- Audit log queries:
  - Filter financial, security, and data access logs by date range and user, then limit results for dashboard display or CSV export. See [admin_routes.py:1765-1869](file://app/admin/routes.py#L1765-L1869).
  - Retrieve recent high-severity security events and large transactions for auditor dashboard. See [auditor_routes.py:35-65](file://app/admin/auditor/routes.py#L35-L65).

- Report generation:
  - Generate STR/CTR reports and compliance reports; encrypt output when configured; log generation via AuditService.compliance. See [regulator_service.py:241-274](file://app/wallet/services/regulator_service.py#L241-L274).
  - Create regulatory filings with structured payloads, due dates, and goAML XML serialization. See [aml_regulatory_service.py:306-379](file://app/compliance/aml_regulatory_service.py#L306-L379).

- Security event analysis:
  - Emit security events for device session creation and other security-relevant actions. See [sessions.py:129-167](file://app/auth/sessions.py#L129-L167).

- UI surfaces:
  - Compliance report generation and recent reports list. See [generate_report.html:104-139](file://templates/admin/compliance/generate_report.html#L104-L139).
  - Regulatory filings table with statuses and actions. See [aml_reports.html:1-32](file://templates/admin/compliance/aml_reports.html#L1-L32).

**Section sources**
- [admin_routes.py:1765-1869](file://app/admin/routes.py#L1765-L1869)
- [auditor_routes.py:35-65](file://app/admin/auditor/routes.py#L35-L65)
- [regulator_service.py:241-274](file://app/wallet/services/regulator_service.py#L241-L274)
- [aml_regulatory_service.py:306-379](file://app/compliance/aml_regulatory_service.py#L306-L379)
- [sessions.py:129-167](file://app/auth/sessions.py#L129-L167)
- [generate_report.html:104-139](file://templates/admin/compliance/generate_report.html#L104-L139)
- [aml_reports.html:1-32](file://templates/admin/compliance/aml_reports.html#L1-L32)