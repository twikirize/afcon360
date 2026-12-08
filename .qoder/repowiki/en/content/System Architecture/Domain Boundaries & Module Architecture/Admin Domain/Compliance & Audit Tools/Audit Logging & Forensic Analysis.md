# Audit Logging & Forensic Analysis

<cite>
**Referenced Files in This Document**
- [forensic_audit.py](file://app/audit/forensic_audit.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [models.py](file://app/audit/models.py)
- [user.py](file://app/audit/user.py)
- [__init__.py](file://app/audit/__init__.py)
- [enums.py](file://app/utils/enums.py)
- [routes.py](file://app/admin/auditor/routes.py)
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
This document describes the forensic audit and compliance logging system that tracks administrative actions, security events, and data changes across the platform. It focuses on:
- Attempt vs completion timestamp tracking for regulatory compliance (Bank of Uganda and FIA Uganda).
- Immutable audit trail generation with user attribution, entity context, and action categorization.
- Severity classification and event type categorization.
- Forensic log querying interface with pagination and filtering.
- Data retention and archival considerations.
- Auditor dashboard integration and export functionality.
- Performance characteristics for high-volume audit logging.

## Project Structure
The audit subsystem is organized into focused modules:
- Core models and unified service interfaces live under app/audit.
- The forensic service provides attempt/completion lifecycle tracking.
- Enums define severity and transaction types centrally.
- Auditor routes expose dashboards and query endpoints.

```mermaid
graph TB
subgraph "Audit Module"
A["comprehensive_audit.py<br/>Models + Unified Service"]
B["forensic_audit.py<br/>ForensicAuditService"]
C["models.py<br/>AuditLog"]
D["user.py<br/>Re-export"]
E["__init__.py<br/>Public API"]
end
subgraph "Shared Enums"
F["utils/enums.py<br/>AuditSeverity, TransactionType, etc."]
end
subgraph "Auditor UI"
G["admin/auditor/routes.py<br/>Dashboard + Query Endpoints"]
end
A --> F
B --> A
E --> A
E --> C
G --> A
G --> B
```

**Diagram sources**
- [comprehensive_audit.py:1-800](file://app/audit/comprehensive_audit.py#L1-L800)
- [forensic_audit.py:1-460](file://app/audit/forensic_audit.py#L1-L460)
- [models.py:1-182](file://app/audit/models.py#L1-L182)
- [user.py:1-10](file://app/audit/user.py#L1-L10)
- [__init__.py:1-49](file://app/audit/__init__.py#L1-L49)
- [enums.py:280-355](file://app/utils/enums.py#L280-L355)
- [routes.py:1-205](file://app/admin/auditor/routes.py#L1-L205)

**Section sources**
- [comprehensive_audit.py:1-800](file://app/audit/comprehensive_audit.py#L1-L800)
- [forensic_audit.py:1-460](file://app/audit/forensic_audit.py#L1-L460)
- [models.py:1-182](file://app/audit/models.py#L1-L182)
- [user.py:1-10](file://app/audit/user.py#L1-L10)
- [__init__.py:1-49](file://app/audit/__init__.py#L1-L49)
- [enums.py:280-355](file://app/utils/enums.py#L280-L355)
- [routes.py:1-205](file://app/admin/auditor/routes.py#L1-L205)

## Core Components
- ForensicAuditService: Provides attempt/completion/blocked lifecycle logging with correlation IDs, actor/effective identity capture, IP/User-Agent/session metadata, and optional risk scoring.
- Comprehensive audit models: FinancialAuditLog, APIAuditLog, DataAccessLog, SecurityEventLog, DataChangeLog, plus a unified AuditService facade.
- AuditLog: Canonical immutable audit model used by role management and legacy compatibility.
- Enums: AuditSeverity, AuditTransactionType, APICallStatus, DataAccessType.
- Auditor routes: Dashboard statistics, paginated views, and filters for financial, security, data access, and API logs; placeholder export endpoint.

Key responsibilities:
- Attempt vs completion timestamps ensure compliance reporting windows.
- Immutability enforced via append-only writes and explicit redaction of sensitive fields.
- Severity classification drives alerting and review workflows.
- Pagination and filtering support auditor queries.

**Section sources**
- [forensic_audit.py:39-460](file://app/audit/forensic_audit.py#L39-L460)
- [comprehensive_audit.py:56-518](file://app/audit/comprehensive_audit.py#L56-L518)
- [models.py:31-182](file://app/audit/models.py#L31-L182)
- [enums.py:284-355](file://app/utils/enums.py#L284-L355)
- [routes.py:12-205](file://app/admin/auditor/routes.py#L12-L205)

## Architecture Overview
The system uses a layered approach:
- Service layer (ForensicAuditService) orchestrates attempt/completion flows and enriches context.
- Model layer (DataChangeLog, SecurityEventLog, FinancialAuditLog, etc.) persists immutable records.
- Unified facade (AuditService) standardizes calls across domains.
- Auditor routes render dashboards and provide filtered, paginated queries.

```mermaid
sequenceDiagram
participant Caller as "Business Code"
participant FAS as "ForensicAuditService"
participant DCL as "DataChangeLog"
participant SEL as "SecurityEventLog"
Caller->>FAS : log_attempt(entity_type, entity_id, action, ...)
FAS->>DCL : log_change(operation="attempt_<action>", extra_data={...})
alt High risk score > 70
FAS->>SEL : log_event(severity=WARNING, description=...)
end
Caller->>FAS : log_completion(audit_id, status, reviewed_by, ...)
FAS->>DCL : log_change(operation="completion", extra_data={completed_at,...})
```

**Diagram sources**
- [forensic_audit.py:42-187](file://app/audit/forensic_audit.py#L42-L187)
- [comprehensive_audit.py:425-518](file://app/audit/comprehensive_audit.py#L425-L518)
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)

## Detailed Component Analysis

### ForensicAuditService
Purpose:
- Track attempt vs completion timestamps for compliance.
- Capture actor vs effective user identity.
- Enrich logs with request metadata (IP, User-Agent, session).
- Optional risk scoring and high-risk alerts.

Key methods:
- log_attempt: Creates an attempt record with pending status and attempted_at timestamp. Optionally logs a high-risk security event.
- log_completion: Records completion with completed_at timestamp and reviewer attribution.
- log_blocked: Records blocked attempts with reason and compliance context.
- log_action: Convenience wrapper that emits attempt + completion.
- get_audit_timeline / get_pending_reviews / get_blocked_attempts: Query helpers for forensics.

```mermaid
flowchart TD
Start(["log_attempt"]) --> CaptureCtx["Capture actor/effective user,<br/>IP, UA, session"]
CaptureCtx --> WriteAttempt["Write DataChangeLog<br/>operation='attempt_<action>'<br/>extra_data.status='pending'<br/>attempted_at=now(UTC)"]
WriteAttempt --> RiskCheck{"risk_score > 70?"}
RiskCheck --> |Yes| LogHighRisk["SecurityEventLog.log_event(severity=WARNING)"]
RiskCheck --> |No| ReturnID["Return audit_id"]
LogHighRisk --> ReturnID
```

**Diagram sources**
- [forensic_audit.py:42-115](file://app/audit/forensic_audit.py#L42-L115)
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)

**Section sources**
- [forensic_audit.py:42-187](file://app/audit/forensic_audit.py#L42-L187)
- [forensic_audit.py:189-254](file://app/audit/forensic_audit.py#L189-L254)
- [forensic_audit.py:256-299](file://app/audit/forensic_audit.py#L256-L299)
- [forensic_audit.py:301-460](file://app/audit/forensic_audit.py#L301-L460)

### Comprehensive Audit Models and Unified Service
- FinancialAuditLog: Immutable financial transaction audit with balances, fees, exchange rates, AML flags, and review state.
- APIAuditLog: Third-party API call tracking with sanitized payloads and response metrics.
- DataAccessLog: GDPR-sensitive data access tracking with purpose and legal basis.
- SecurityEventLog: Security-relevant events with severity classification and handling metadata.
- DataChangeLog: Append-only change log with sanitization of sensitive fields and public_id indexing.
- AuditService: Facade to route calls to appropriate models, normalizing enums and parameters.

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
+aml_flagged
+requires_review
+reviewed_by
+reviewed_at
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
+response_status
+response_time_ms
+status
+error_message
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
}
AuditService --> FinancialAuditLog : "uses"
AuditService --> APIAuditLog : "uses"
AuditService --> DataAccessLog : "uses"
AuditService --> SecurityEventLog : "uses"
AuditService --> DataChangeLog : "uses"
```

**Diagram sources**
- [comprehensive_audit.py:56-177](file://app/audit/comprehensive_audit.py#L56-L177)
- [comprehensive_audit.py:184-265](file://app/audit/comprehensive_audit.py#L184-L265)
- [comprehensive_audit.py:272-338](file://app/audit/comprehensive_audit.py#L272-L338)
- [comprehensive_audit.py:345-418](file://app/audit/comprehensive_audit.py#L345-L418)
- [comprehensive_audit.py:425-518](file://app/audit/comprehensive_audit.py#L425-L518)
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)

**Section sources**
- [comprehensive_audit.py:56-518](file://app/audit/comprehensive_audit.py#L56-L518)
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)

### AuditLog (Canonical Model)
- Immutable audit trail with meta JSON for structured details.
- Read-only aliases for actor/target compatibility.
- Writers do not commit; callers own transactions.
- Recent audits helper for admin surfaces.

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
+recent_audits(limit, action)
}
```

**Diagram sources**
- [models.py:31-182](file://app/audit/models.py#L31-L182)

**Section sources**
- [models.py:31-182](file://app/audit/models.py#L31-L182)

### Severity Classification System
- Centralized enum values include info, low, medium, high, warning, critical, security.
- SecurityEventLog enforces valid severity and defaults to INFO when invalid.
- ForensicAuditService uses WARNING for high-risk attempts based on risk score thresholds.

```mermaid
flowchart TD
SStart["Incoming severity"] --> CheckEnum{"Is it AuditSeverity?"}
CheckEnum --> |Yes| UseValue["Use provided value"]
CheckEnum --> |No| TryString{"Is string?"}
TryString --> |Yes| Convert["Convert to enum"]
TryString --> |No| DefaultInfo["Default to INFO"]
Convert --> Valid{"Valid enum?"}
Valid --> |Yes| UseValue
Valid --> |No| DefaultInfo
```

**Diagram sources**
- [enums.py:284-291](file://app/utils/enums.py#L284-L291)
- [comprehensive_audit.py:376-418](file://app/audit/comprehensive_audit.py#L376-L418)
- [forensic_audit.py:104-113](file://app/audit/forensic_audit.py#L104-L113)

**Section sources**
- [enums.py:284-291](file://app/utils/enums.py#L284-L291)
- [comprehensive_audit.py:376-418](file://app/audit/comprehensive_audit.py#L376-L418)
- [forensic_audit.py:104-113](file://app/audit/forensic_audit.py#L104-L113)

### Forensic Log Querying Interface
- Auditor dashboard aggregates counts for financial, security, data access, and API logs over the last 30 days.
- Paginated endpoints for each log type with filters:
  - Financial: transaction_type, status.
  - Security: severity, event_type.
  - Data Access: access_type.
  - API Audit: service_name, status.
- Placeholder export endpoint for CSV generation.

```mermaid
sequenceDiagram
participant Admin as "Auditor"
participant Routes as "auditor routes"
participant DB as "Audit tables"
Admin->>Routes : GET /auditor/dashboard
Routes->>DB : Count recent logs (30 days)
DB-->>Routes : Counts
Routes-->>Admin : Dashboard stats
Admin->>Routes : GET /auditor/security-events?page&per_page&severity&event_type
Routes->>DB : Filter + paginate
DB-->>Routes : Events page
Routes-->>Admin : Rendered list
```

**Diagram sources**
- [routes.py:12-57](file://app/admin/auditor/routes.py#L12-L57)
- [routes.py:81-107](file://app/admin/auditor/routes.py#L81-L107)
- [routes.py:109-135](file://app/admin/auditor/routes.py#L109-L135)
- [routes.py:137-158](file://app/admin/auditor/routes.py#L137-L158)
- [routes.py:160-186](file://app/admin/auditor/routes.py#L160-L186)
- [routes.py:196-205](file://app/admin/auditor/routes.py#L196-L205)

**Section sources**
- [routes.py:12-205](file://app/admin/auditor/routes.py#L12-L205)

### Data Retention and Archival Policies
- FinancialAuditLog: Permanent retention (never delete).
- APIAuditLog: Minimum 2 years.
- DataAccessLog: Minimum 3 years.
- SecurityEventLog: 7 years.
- DataChangeLog: 7 years.

These policies are documented in model docstrings and should be enforced by operational processes and database retention jobs.

**Section sources**
- [comprehensive_audit.py:56-68](file://app/audit/comprehensive_audit.py#L56-L68)
- [comprehensive_audit.py:184-195](file://app/audit/comprehensive_audit.py#L184-L195)
- [comprehensive_audit.py:272-283](file://app/audit/comprehensive_audit.py#L272-L283)
- [comprehensive_audit.py:345-355](file://app/audit/comprehensive_audit.py#L345-L355)
- [comprehensive_audit.py:425-430](file://app/audit/comprehensive_audit.py#L425-L430)

### Export Functionality
- The auditor export endpoint is defined but currently returns a flash message and redirects.
- Implementations can extend this to generate CSV or other standard formats per log_type.

**Section sources**
- [routes.py:196-205](file://app/admin/auditor/routes.py#L196-L205)

## Dependency Analysis
- ForensicAuditService depends on comprehensive_audit models (DataChangeLog, SecurityEventLog) and central enums (AuditSeverity).
- AuditService unifies calls across multiple models and re-exports enums.
- Auditor routes depend on comprehensive models and enums for filtering and rendering.

```mermaid
graph LR
FAS["ForensicAuditService"] --> DCL["DataChangeLog"]
FAS --> SEL["SecurityEventLog"]
FAS --> ENUMS["AuditSeverity"]
ASvc["AuditService"] --> DCL
ASvc --> SEL
ASvc --> FIN["FinancialAuditLog"]
ASvc --> API["APIAuditLog"]
ASvc --> DAL["DataAccessLog"]
R["Auditor Routes"] --> ASvc
R --> FIN
R --> SEL
R --> DAL
R --> API
```

**Diagram sources**
- [forensic_audit.py:10-36](file://app/audit/forensic_audit.py#L10-L36)
- [forensic_audit.py:42-187](file://app/audit/forensic_audit.py#L42-L187)
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)
- [routes.py:1-205](file://app/admin/auditor/routes.py#L1-L205)

**Section sources**
- [forensic_audit.py:10-36](file://app/audit/forensic_audit.py#L10-L36)
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)
- [routes.py:1-205](file://app/admin/auditor/routes.py#L1-L205)

## Performance Considerations
- Direct SQL inserts bypass ORM autoflush to avoid warnings during flush events, improving write performance for high-volume logs.
- Sanitization of sensitive fields occurs before persistence; keep payloads minimal to reduce storage and I/O.
- Indexes on key columns (e.g., created_at, entity_type, entity_id, changed_by) support efficient filtering and pagination.
- Avoid storing secrets or full PII in meta/extra_data to minimize payload size and protect privacy.
- For high-throughput scenarios, consider batching or asynchronous workers for non-critical logs while keeping critical financial and security events synchronous.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and mitigations:
- Invalid severity values: SecurityEventLog defaults to INFO and logs a warning; validate inputs at the caller.
- Timezone-awareness: Ensure datetime comparisons use UTC-aware datetimes; helpers normalize naive datetimes to UTC.
- Missing Flask context: Methods gracefully handle absence of request/session context and continue logging where possible.
- Database errors: Writers catch exceptions and log errors; callers should implement retries for transient failures.

Operational checks:
- Verify indexes exist on created_at and filter columns for fast queries.
- Confirm retention jobs archive or purge according to policy without deleting immutable records.
- Validate that export endpoints are extended to produce required formats for regulators.

**Section sources**
- [comprehensive_audit.py:376-418](file://app/audit/comprehensive_audit.py#L376-L418)
- [forensic_audit.py:126-187](file://app/audit/forensic_audit.py#L126-L187)
- [forensic_audit.py:337-378](file://app/audit/forensic_audit.py#L337-L378)
- [forensic_audit.py:380-428](file://app/audit/forensic_audit.py#L380-L428)

## Conclusion
The forensic audit and compliance logging system provides robust, immutable trails with clear attempt vs completion tracking, strong user attribution, and categorized severity levels. The auditor dashboard offers paginated, filtered views for investigation and reporting. Retention policies are explicitly defined per log type. To meet regulatory requirements fully, ensure:
- Export endpoints generate standard formats.
- Retention/archival jobs enforce minimums and permanent retention rules.
- High-volume logging remains performant through direct inserts, careful payload design, and proper indexing.

[No sources needed since this section summarizes without analyzing specific files]