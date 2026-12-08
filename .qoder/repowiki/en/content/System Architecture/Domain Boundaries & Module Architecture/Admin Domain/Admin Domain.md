# Admin Domain

<cite>
**Referenced Files in This Document**
- [app/admin/__init__.py](file://app/admin/__init__.py)
- [app/admin/routes.py](file://app/admin/routes.py)
- [app/admin/decorators.py](file://app/admin/decorators.py)
- [app/admin/models.py](file://app/admin/models.py)
- [app/admin/models/core.py](file://app/admin/models/core.py)
- [app/admin/services.py](file://app/admin/services.py)
- [app/admin/compliance/services.py](file://app/admin/compliance/services.py)
- [app/admin/auditor/routes.py](file://app/admin/auditor/routes.py)
- [app/wallet/models/admin_audit.py](file://app/wallet/models/admin_audit.py)
- [app/identity/models/user.py](file://app/identity/models/user.py)
- [app/transport/api/settings_routes.py](file://app/transport/api/settings_routes.py)
- [templates/admin/moderator/README.md](file://templates/admin/moderator/README.md)
- [Readme's/USER_ROLE_MGT.MD](file://Readme's/USER_ROLE_MGT.MD)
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
The Admin domain provides platform administration, user management, content moderation, compliance workflows, audit logging, and system monitoring capabilities. It exposes role-based dashboards and endpoints that allow super admins, owners, moderators, support staff, and auditors to oversee the platform while maintaining clear separation of concerns across business domains such as accommodation, transport, events, and user-generated content. The module integrates with authentication, identity, wallet, KYC, and notification subsystems to enforce permissions, track actions, and provide operational visibility.

## Project Structure
The admin module is organized around a central blueprint that registers role-based sub-modules (owner, moderator, compliance, support, auditor), plus shared models, services, decorators, and route modules. Key responsibilities:
- Blueprint registration and modular composition
- Role-based access control via decorators
- User management endpoints
- Content moderation and flagging
- Compliance case lifecycle
- Auditor views for financial, security, data access, and API logs
- System configuration and feature flags

```mermaid
graph TB
A["Admin Blueprint<br/>app/admin/__init__.py"] --> B["Owner Module"]
A --> C["Moderator Module"]
A --> D["Compliance Module"]
A --> E["Support Module"]
A --> F["Auditor Module"]
A --> G["Trust Settings"]
A --> H["Route Modules"]
A --> I["Classification Manager"]
A --> J["Shared Models<br/>models.py / core.py"]
A --> K["Services<br/>services.py"]
A --> L["Decorators<br/>decorators.py"]
```

**Diagram sources**
- [app/admin/__init__.py:14-134](file://app/admin/__init__.py#L14-L134)

**Section sources**
- [app/admin/__init__.py:1-134](file://app/admin/__init__.py#L1-L134)

## Core Components
- Role-based dashboards: owner, moderator, compliance, support, auditor
- User management: list, verify, activate/deactivate, suspend, delete, promote/demote, impersonation, bulk operations
- Content moderation: flag creation, SLA tracking, resolution workflow, moderation logs
- Compliance: case creation, assignment, status updates, notifications, risk tiers
- Audit and reporting: financial, security, data access, API audit logs; CSV export
- Configuration: system settings, feature flags, rate limiting, security policies

**Section sources**
- [app/admin/routes.py:107-268](file://app/admin/routes.py#L107-L268)
- [app/admin/routes.py:309-800](file://app/admin/routes.py#L309-L800)
- [app/admin/services.py:33-119](file://app/admin/services.py#L33-L119)
- [app/admin/compliance/services.py:20-200](file://app/admin/compliance/services.py#L20-L200)
- [app/admin/auditor/routes.py:12-200](file://app/admin/auditor/routes.py#L12-L200)

## Architecture Overview
The admin layer composes multiple blueprints under a single admin namespace. Access is enforced by auth decorators and admin-specific decorators that support emergency access for critical incidents. Data flows through services that encapsulate business logic and integrate with audit and notification systems.

```mermaid
sequenceDiagram
participant Client as "Admin UI"
participant Routes as "admin routes.py"
participant Services as "admin services.py"
participant DB as "Database"
participant Audit as "AuditService"
participant Notify as "NotificationService"
Client->>Routes : POST /admin/users/{id}/verify
Routes->>DB : Update user verification
Routes->>Audit : Log action (user verification)
Routes-->>Client : Redirect + flash message
Client->>Routes : POST /admin/content/flag
Routes->>Services : create_flag(...)
Services->>DB : Create ContentFlag with SLA
Services->>Audit : Log flag.create
Services-->>Routes : Flag object
Routes-->>Client : Success response
```

**Diagram sources**
- [app/admin/routes.py:329-347](file://app/admin/routes.py#L329-L347)
- [app/admin/services.py:33-119](file://app/admin/services.py#L33-L119)

## Detailed Component Analysis

### Admin Role Hierarchy and Permissions
The platform defines a role hierarchy from owner down to user. Super admin can manage admins and roles but cannot assign the owner role. Admin can manage regular users and lower roles. Moderator can suspend users for content violations but cannot delete or manage roles. Support is read-heavy. Auditor has read-only access to logs. Compliance officer handles AML/KYC reviews without general user management.

Key rules:
- Owner: full control over users and roles, including creating/deleting role definitions and assigning owner
- Super admin: manage admins and roles except owner; cannot create/delete role definitions unless explicitly allowed
- Admin: manage regular users; assign/revoke moderator, support, user only
- Moderator: suspend users for content violations; no role management
- Support: read-only; no modifications
- Auditor: read-only logs; no modifications
- Compliance officer: review AML flags, approve/reject KYC documents; limited user modification for compliance overrides

**Section sources**
- [Readme's/USER_ROLE_MGT.MD:26-65](file://Readme's/USER_ROLE_MGT.MD#L26-L65)
- [Readme's/USER_ROLE_MGT.MD:221-241](file://Readme's/USER_ROLE_MGT.MD#L221-L241)

### User Management Interface
Endpoints cover listing users, verifying, activating/deactivating, suspending, deleting, promoting/demoting, signing in as another user (impersonation), and bulk operations. Tenure-based protections prevent self-harm and unauthorized escalations. Deletion may require approval depending on policy. Impersonation is logged for accountability.

Common tasks:
- Verify unverified accounts
- Activate or deactivate accounts
- Suspend accounts for policy violations
- Delete accounts (with approvals when required)
- Promote/demote within hierarchy constraints
- Bulk verify/activate/deactivate selected users
- Impersonate a user for troubleshooting

```mermaid
flowchart TD
Start(["User Management Request"]) --> CheckAuth["Check login_required + admin_required"]
CheckAuth --> Action{"Action Type?"}
Action --> |Verify| Verify["Set is_verified=True<br/>Update profile mark_verified"]
Action --> |Activate| Activate["Set is_active=True"]
Action --> |Deactivate| Deactivate["Set is_active=False"]
Action --> |Suspend| Suspend["Enforce tenure protections<br/>Set is_active=False"]
Action --> |Delete| Delete["Enforce tenure + approval checks<br/>Authorize privileged deletion"]
Action --> |Promote/Demote| Roles["Validate hierarchy<br/>Assign/Revoke global roles"]
Action --> |Impersonate| Impersonate["Store session context<br/>Login target user"]
Verify --> Commit["Commit transaction"]
Activate --> Commit
Deactivate --> Commit
Suspend --> Commit
Delete --> Commit
Roles --> Commit
Impersonate --> End(["Redirect + Flash"])
Commit --> End
```

**Diagram sources**
- [app/admin/routes.py:309-800](file://app/admin/routes.py#L309-L800)

**Section sources**
- [app/admin/routes.py:309-800](file://app/admin/routes.py#L309-L800)

### Content Moderation System
Content moderation supports flagging entities across accommodation, transport, events, and user profiles. Flags include priority, category, SLA due time, and status. Moderators can resolve flags with notes and actions. Moderation logs record actions for accountability. Templates document best practices for reviewing content and handling flags.

Key behaviors:
- Permission check for flag creation
- SLA calculation based on priority
- Mapping entity types to content types
- Default category for general review
- Audit logging of flag creation and resolution

```mermaid
flowchart TD
FlagStart["Create Flag"] --> Perm["has_global_permission('content.flag')?"]
Perm --> |No| Deny["Return Not authorized"]
Perm --> |Yes| SLA["Calculate SLA due time by priority"]
SLA --> Map["Map entity_type to content_type"]
Map --> Create["Persist ContentFlag with status=open"]
Create --> Audit["Log flag.create via OwnerAuditLog"]
Audit --> Return["Return flag object"]
```

**Diagram sources**
- [app/admin/services.py:33-119](file://app/admin/services.py#L33-L119)

**Section sources**
- [app/admin/services.py:33-119](file://app/admin/services.py#L33-L119)
- [templates/admin/moderator/README.md:220-274](file://templates/admin/moderator/README.md#L220-L274)

### Compliance Workflows
Compliance cases are created with unique numbers, SLA priorities, and optional escalation metadata. Cases can be assigned, have status updates, and generate activity notes. Notifications inform concerned parties. Risk tier and compliance level calculations help prioritize work.

Lifecycle highlights:
- Case creation with SLA based on priority
- Assignment to a handler
- Status transitions with resolution notes
- Activity timeline entries
- Forensic audit logging
- Notification dispatch

```mermaid
sequenceDiagram
participant Admin as "Compliance Officer"
participant Service as "ComplianceCaseService"
participant DB as "Database"
participant Audit as "ForensicAuditService"
participant Notify as "NotificationService"
Admin->>Service : create_case(type, title, description, creator, ...)
Service->>DB : Insert ComplianceCase + Note
Service->>Audit : log_action(create_compliance_case)
Service->>Notify : notify_compliance_case_event(created)
Service-->>Admin : Case object
Admin->>Service : assign_case(case_id, assigned_to, assigned_by)
Service->>DB : Update assignment + Note
Service->>Audit : log_action(assign_compliance_case)
Service->>Notify : notify_compliance_case_event(assigned)
Service-->>Admin : Updated case
```

**Diagram sources**
- [app/admin/compliance/services.py:20-200](file://app/admin/compliance/services.py#L20-L200)

**Section sources**
- [app/admin/compliance/services.py:20-200](file://app/admin/compliance/services.py#L20-L200)

### Audit Logging and Reporting
The auditor module provides dashboards and endpoints for financial audits, security events, data access logs, and API audit logs. Reports can be exported to CSV with filters for date ranges and user IDs. Administrative actions are tracked via dedicated audit models and comprehensive audit services.

Capabilities:
- Dashboard statistics for last 30 days
- Filtering by severity, event type, transaction type, status
- Pagination for large datasets
- CSV export for compliance reporting

```mermaid
flowchart TD
Req["Export Logs Request"] --> Type{"log_type?"}
Type --> |financial| QF["Query FinancialAuditLog"]
Type --> |security| QS["Query SecurityEventLog"]
Type --> |data_access| QD["Query DataAccessLog"]
Type --> |api_audit| QA["Query APIAuditLog"]
QF --> Filter["Apply date/user filters"]
QS --> Filter
QD --> Filter
QA --> Filter
Filter --> Build["Build CSV output"]
Build --> Resp["Return CSV file"]
```

**Diagram sources**
- [app/admin/auditor/routes.py:196-200](file://app/admin/auditor/routes.py#L196-L200)
- [app/admin/routes.py:1827-1869](file://app/admin/routes.py#L1827-L1869)

**Section sources**
- [app/admin/auditor/routes.py:12-200](file://app/admin/auditor/routes.py#L12-L200)
- [app/admin/routes.py:1827-1869](file://app/admin/routes.py#L1827-L1869)
- [app/wallet/models/admin_audit.py:1-37](file://app/wallet/models/admin_audit.py#L1-L37)

### System Monitoring Dashboard
Monitoring includes health checks for database and Redis, system metrics, uptime indicators, and alerts. Feature flags and module toggles are visible in the super admin dashboard. Rate limiting and audit logging status are displayed for operational awareness.

Highlights:
- Overall system status card
- Database and Redis connectivity and latency
- Metrics: settings count, last check timestamp, uptime, API status
- Configuration overview: environment, debug mode, cache, rate limiting, audit logging

**Section sources**
- [templates/owner/compliance_settings.html:528-553](file://templates/owner/compliance_settings.html#L528-L553)
- [templates/owner/compliance_settings.html:2561-2784](file://templates/owner/compliance_settings.html#L2561-L2784)

### Configuration Management
System configuration is stored in the database with keys, values, types, categories, and public visibility flags. Transport settings expose read/write APIs gated by admin roles. Feature flags are managed centrally and reflected in dashboards.

Key aspects:
- SystemConfiguration model for key/value/type/category/public flags
- TransportSetting API for reading/updating settings with admin gating
- Super admin dashboard shows module flags and feature toggles

**Section sources**
- [app/admin/models/core.py:110-125](file://app/admin/models/core.py#L110-L125)
- [app/transport/api/settings_routes.py:239-280](file://app/transport/api/settings_routes.py#L239-L280)
- [app/admin/routes.py:107-268](file://app/admin/routes.py#L107-L268)

### Escalation Workflows
Escalation rules define automatic transitions between moderation levels based on triggers like high risk scores or appeals. When conditions are met, flags are escalated, SLA breaches are noted, and legal review requirements are flagged. Results include actions taken, escalations, and notifications sent.

```mermaid
flowchart TD
Start["Process Flag Resolution"] --> Rules["Check escalation rules"]
Rules --> Auto{"auto_escalate?"}
Auto --> |Yes| Esc["Escalate flag to next level"]
Auto --> |No| Skip["Skip auto-escalation"]
Esc --> SLA{"sla_breached?"}
Skip --> SLA
SLA --> |Yes| NotifySLA["Mark SLA breached notified"]
SLA --> |No| Legal{"legal_review_required?"}
NotifySLA --> Legal
Legal --> |Yes| MarkLegal["Mark legal review required"]
Legal --> |No| Done["Finalize results"]
MarkLegal --> Done
```

**Diagram sources**
- [app/admin/admin_services/escalation_workflow.py:435-470](file://app/admin/admin_services/escalation_workflow.py#L435-L470)

**Section sources**
- [app/admin/admin_services/escalation_workflow.py:41-470](file://app/admin/admin_services/escalation_workflow.py#L41-L470)

### Emergency Access and Security Controls
Emergency access allows privileged actions during critical incidents while maintaining audit trails. Decorators enforce either normal role permissions or valid emergency access with action-specific validation. Highly sensitive operations require explicit emergency access.

Controls:
- require_emergency_access_or_role: normal role OR valid emergency access
- emergency_access_required: strict emergency access only
- owner_or_emergency_access_required: owner OR full-privilege emergency access
- Audit logging of emergency access usage

**Section sources**
- [app/admin/decorators.py:1-159](file://app/admin/decorators.py#L1-L159)

## Dependency Analysis
The admin module depends on:
- Authentication and authorization decorators
- Identity models for users and roles
- Wallet commission services and repositories
- Event service integration (optional)
- KYC models and services
- Accommodation booking models for readiness stats
- Audit services for comprehensive logging
- Notification services for compliance events

```mermaid
graph TB
AdminRoutes["admin/routes.py"] --> AuthDec["auth.decorators"]
AdminRoutes --> AdminDec["admin.decorators"]
AdminRoutes --> Identity["identity.models.user"]
AdminRoutes --> WalletSvc["wallet.services.commission_service"]
AdminRoutes --> EventsSvc["events.services.EventService"]
AdminRoutes --> KYC["kyc.models.KycRecord"]
AdminRoutes --> Accommodation["accommodation.models.booking"]
AdminServices["admin/services.py"] --> Audit["audit.comprehensive_audit.AuditService"]
AdminServices --> OwnerAudit["wallet.models.admin_audit.AdminAuditLog"]
AdminCompliance["admin/compliance/services.py"] --> Forensic["audit.forensic_audit.ForensicAuditService"]
AdminCompliance --> Notify["notifications.services.NotificationService"]
```

**Diagram sources**
- [app/admin/routes.py:1-800](file://app/admin/routes.py#L1-L800)
- [app/admin/services.py:33-119](file://app/admin/services.py#L33-L119)
- [app/admin/compliance/services.py:20-200](file://app/admin/compliance/services.py#L20-L200)

**Section sources**
- [app/admin/routes.py:1-800](file://app/admin/routes.py#L1-L800)
- [app/admin/services.py:33-119](file://app/admin/services.py#L33-L119)
- [app/admin/compliance/services.py:20-200](file://app/admin/compliance/services.py#L20-L200)

## Performance Considerations
- Use pagination for large audit log queries to avoid memory pressure
- Limit result sets in dashboard queries (e.g., recent events, pending items)
- Cache frequently accessed configuration and feature flags where appropriate
- Avoid heavy joins in user listing; use helper functions to map roles efficiently
- Ensure indexes exist on commonly filtered columns (created_at, status, severity)

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Import errors in super dashboard: ensure optional modules (events, kyc, accommodation) are available; fallbacks log warnings and redirect gracefully
- Email service not configured: resend activation falls back to warning messages
- Tenure-based protections blocking actions: verify user tenure and policy constraints before attempting suspend/delete
- Emergency access denied: confirm active emergency access and action permission; audit logs capture usage details

**Section sources**
- [app/admin/routes.py:107-268](file://app/admin/routes.py#L107-L268)
- [app/admin/routes.py:462-486](file://app/admin/routes.py#L462-L486)
- [app/admin/decorators.py:1-159](file://app/admin/decorators.py#L1-L159)

## Conclusion
The Admin domain delivers a robust, role-based administrative surface with strong separation of concerns. It integrates user management, content moderation, compliance workflows, audit logging, and system monitoring into a cohesive platform oversight toolset. Emergency access and tenure-based protections enhance security during critical incidents while preserving accountability. Configuration management and feature flags enable dynamic control over system behavior across domains.

[No sources needed since this section summarizes without analyzing specific files]