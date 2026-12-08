# Content Moderation System

<cite>
**Referenced Files in This Document**
- [Moderation.md](file://Readme's/Moderation.md)
- [routes.py](file://app/admin/moderator/routes.py)
- [pipeline.py](file://app/admin/moderator/pipeline.py)
- [registry.py](file://app/admin/moderator/registry.py)
- [services.py](file://app/admin/services.py)
- [content_moderator.py](file://app/media/utils/content_moderator.py)
- [escalation_workflow.py](file://app/admin/admin_services/escalation_workflow.py)
- [compliance_services.py](file://app/admin/compliance/services.py)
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
This document describes the Content Moderation System that enables reviewing, flagging, and managing user-generated content across platform domains including accommodation listings, transport services, events, and media uploads. It covers the end-to-end moderation workflow from discovery to final disposition (approval, rejection, escalation), the AI-assisted detection layer for inappropriate material, the moderator dashboard for queue management and batch operations, the flagging system for users and automated systems, appeals and escalation workflows, integration with external content safety services and fallbacks, and audit trails for compliance reporting.

## Project Structure
The moderation system is implemented as a modular Flask application with:
- A universal registry for entity types and review URLs
- A unified queue API and moderator routes
- A pipeline for submission validation and priority scoring
- Flag creation and resolution services
- Media content moderation utilities
- Escalation workflow and compliance case handling
- Audit logging and metrics

```mermaid
graph TB
subgraph "Moderator UI"
D["Dashboard"]
Q["Unified Queue"]
end
subgraph "API Layer"
R["Routes<br/>/moderator/*"]
UQ["Unified Queue API"]
end
subgraph "Core Services"
Svc["Flag Services<br/>create_flag / resolve_flag"]
Reg["Registry<br/>register_module"]
Pip["Pipeline<br/>submit_for_moderation"]
end
subgraph "Domain Modules"
Acc["Accommodation"]
Tr["Transport"]
Ev["Events"]
Tour["Tourism"]
KYC["KYC"]
end
subgraph "Media & Safety"
CM["Content Moderator<br/>Image heuristics"]
Ext["External Safety APIs"]
end
subgraph "Escalation & Compliance"
EW["Escalation Workflow"]
CS["Compliance Cases"]
end
subgraph "Audit & Metrics"
AL["OwnerAuditLog"]
ML["ModerationLog"]
end
D --> R
Q --> UQ
R --> Svc
R --> Reg
R --> Pip
Pip --> Svc
Svc --> AL
Svc --> ML
R --> EW
EW --> CS
Acc --> Pip
Tr --> Pip
Ev --> Pip
Tour --> Pip
KYC --> Pip
CM --> Svc
Ext --> CM
```

**Diagram sources**
- [routes.py](file://app/admin/moderator/routes.py)
- [registry.py](file://app/admin/moderator/registry.py)
- [pipeline.py](file://app/admin/moderator/pipeline.py)
- [services.py](file://app/admin/services.py)
- [content_moderator.py](file://app/media/utils/content_moderator.py)
- [escalation_workflow.py](file://app/admin/admin_services/escalation_workflow.py)
- [compliance_services.py](file://app/admin/compliance/services.py)

**Section sources**
- [Moderation.md](file://Readme's/Moderation.md)
- [routes.py](file://app/admin/moderator/routes.py)
- [registry.py](file://app/admin/moderator/registry.py)
- [pipeline.py](file://app/admin/moderator/pipeline.py)
- [services.py](file://app/admin/services.py)

## Core Components
- Universal Module Registry: Central mapping of entity types to display names, icons, and review URLs; auto-registers core modules at startup.
- Unified Queue and Routes: Provides endpoints for listing flags, filtering by module/priority/SLA, and performing approve/reject/assign actions.
- Submission Pipeline: Validates submissions per domain and computes initial priority before creating a flag.
- Flag Services: Creates and resolves flags with SLA calculation, permission checks, and audit logging.
- Media Content Moderator: Lightweight image analysis (dimensions, aspect ratio, brightness, color variance) with optional extension points for external ML services.
- Escalation Workflow: Rules-based escalation across moderation levels triggered by risk score, appeal count, SLA breach, or legal requirements.
- Compliance Integration: Case escalation and notes with updated priorities and SLAs.

**Section sources**
- [registry.py](file://app/admin/moderator/registry.py)
- [routes.py](file://app/admin/moderator/routes.py)
- [pipeline.py](file://app/admin/moderator/pipeline.py)
- [services.py](file://app/admin/services.py)
- [content_moderator.py](file://app/media/utils/content_moderator.py)
- [escalation_workflow.py](file://app/admin/admin_services/escalation_workflow.py)
- [compliance_services.py](file://app/admin/compliance/services.py)

## Architecture Overview
The moderation architecture follows a layered design:
- Presentation: Moderator dashboard and unified queue views.
- Routing: Blueprinted routes for moderation tasks and JSON helpers.
- Service Layer: Flag lifecycle (create, resolve), SLA computation, and audit logging.
- Domain Integration: Each module registers itself and can submit items for moderation via the pipeline.
- Safety Layer: Image heuristics and optional external safety APIs.
- Escalation & Compliance: Rule-based escalation and compliance case updates.

```mermaid
sequenceDiagram
participant User as "Moderator"
participant UI as "Dashboard/Queue"
participant Routes as "Moderator Routes"
participant Svc as "Flag Services"
participant Reg as "Registry"
participant DB as "Database"
participant AL as "Audit Log"
User->>UI : Open Dashboard
UI->>Routes : GET /moderator/dashboard
Routes->>DB : Query open flags, stats
Routes-->>UI : Render metrics + queues
User->>UI : Filter/Sort Flags
UI->>Routes : GET /moderator/flagged?filters...
Routes->>Reg : get_review_url(entity_type, id)
Reg-->>Routes : Review URL or None
Routes->>Svc : create_flag(...) or resolve_flag(...)
Svc->>AL : log_action(flag.create/resolve)
Svc->>DB : Persist flag state
Routes-->>UI : Updated queue
```

**Diagram sources**
- [routes.py](file://app/admin/moderator/routes.py)
- [registry.py](file://app/admin/moderator/registry.py)
- [services.py](file://app/admin/services.py)

## Detailed Component Analysis

### Universal Module Registry
- Purpose: Single source of truth for modifiable content types, display metadata, and review URLs.
- Behavior: Auto-registers core modules (Users, Events, Transport, Accommodation, Tourism, KYC) on import; provides lookup functions for display name, icon, and review URL.
- Extensibility: Modules call register_module during initialization to appear in the unified queue and dashboard filters.

```mermaid
classDiagram
class Registry {
+register_module(entity_type, display_name, review_url_fn, module_name, icon)
+get_registry() dict
+get_modules() dict
+get_review_url(entity_type, entity_id) str|None
+get_entity_display(entity_type) str
+get_entity_icon(entity_type) str
}
```

**Diagram sources**
- [registry.py](file://app/admin/moderator/registry.py)

**Section sources**
- [registry.py](file://app/admin/moderator/registry.py)

### Submission Pipeline and Validation
- Purpose: Standardize how modules submit content for moderation and compute initial priority.
- Behavior: Validates domain-specific data (vehicle, property, event, driver) and delegates to create_flag with computed priority if none provided.

```mermaid
flowchart TD
Start([Submit for Moderation]) --> Validate["Validate Data by Category"]
Validate --> Valid{"Valid?"}
Valid --> |No| ReturnErrors["Return Validation Errors"]
Valid --> |Yes| ScorePriority["Compute Priority<br/>(user verification, defaults)"]
ScorePriority --> CreateFlag["Create Flag via Services"]
CreateFlag --> End([Done])
```

**Diagram sources**
- [pipeline.py](file://app/admin/moderator/pipeline.py)
- [services.py](file://app/admin/services.py)

**Section sources**
- [pipeline.py](file://app/admin/moderator/pipeline.py)

### Flag Creation and Resolution Services
- Purpose: Provide transactional, audited operations for creating and resolving flags with SLA tracking.
- Behavior:
  - create_flag: Checks permissions, calculates SLA due time based on priority, maps entity_type to content_type, persists flag, logs audit entry.
  - resolve_flag: Marks flag resolved, records resolver, action, notes, timestamp, and logs audit entry.

```mermaid
flowchart TD
A([create_flag]) --> Perm{"Has 'content.flag'?"}
Perm --> |No| Deny["Return Unauthorized"]
Perm --> |Yes| SLA["Compute SLA Due Time"]
SLA --> Map["Map entity_type -> content_type"]
Map --> Persist["Persist ContentFlag"]
Persist --> Audit["Log OwnerAuditLog"]
Audit --> Done([Return Flag])
B([resolve_flag]) --> Find["Find Flag"]
Find --> Exists{"Found & Not Resolved?"}
Exists --> |No| Fail["Return Error"]
Exists --> |Yes| Update["Set status/resolver/action/notes/time"]
Update --> Audit2["Log OwnerAuditLog"]
Audit2 --> Done2([Return Flag])
```

**Diagram sources**
- [services.py](file://app/admin/services.py)

**Section sources**
- [services.py](file://app/admin/services.py)

### Moderator Dashboard and Unified Queue
- Purpose: Provide a single pane for all flagged content across modules with filtering, sorting, and actions.
- Features:
  - Dashboard metrics: critical/high flags, SLA breaches, AI performance, response times, compliance rates, workload, escalation metrics.
  - Flagged list: filter by status, priority, entity type, detection source, moderation level, SLA status; sort by priority or date.
  - Enrichment: attach review URLs via registry for each flag row.
  - Actions: claim, approve, reject, request changes, assign, bulk actions.

```mermaid
sequenceDiagram
participant Mod as "Moderator"
participant View as "Dashboard/Flagged Views"
participant Routes as "Moderator Routes"
participant Svc as "Flag Services"
participant Reg as "Registry"
Mod->>View : Load /moderator/dashboard
View->>Routes : GET dashboard
Routes->>Routes : Build stats (flags, SLA, AI, workload)
Routes-->>View : Render dashboard
Mod->>View : Open /moderator/flagged?filters
View->>Routes : GET flagged
Routes->>Reg : get_review_url(type,id)
Reg-->>Routes : URL or None
Routes-->>View : Paginated flags + enrichment
Mod->>Routes : POST approve/reject/request-changes/assign
Routes->>Svc : update submission/flag state
Svc-->>Routes : Success
Routes-->>View : Redirect/JSON result
```

**Diagram sources**
- [routes.py](file://app/admin/moderator/routes.py)
- [registry.py](file://app/admin/moderator/registry.py)
- [services.py](file://app/admin/services.py)

**Section sources**
- [routes.py](file://app/admin/moderator/routes.py)

### AI-Assisted Content Detection and External Integrations
- Purpose: Detect inappropriate material in media uploads and integrate with external safety services when available.
- Behavior:
  - Local heuristics: dimension limits, extreme aspect ratios, brightness thresholds, color variance checks.
  - Extension point: designed to be extended with external APIs (e.g., AWS Rekognition).
  - Fallback: fail-open on exceptions for brightness/color checks to avoid blocking legitimate uploads.

```mermaid
flowchart TD
Upload([Upload Image]) --> Heuristics["Run Heuristics<br/>Dimensions, Aspect Ratio, Brightness, Color Variance"]
Heuristics --> Safe{"Safe?"}
Safe --> |Yes| Store["Store Asset"]
Safe --> |No| Reject["Reject with Reason"]
Store --> OptionalExt["Optional External Safety API"]
OptionalExt --> Result["Final Decision"]
```

**Diagram sources**
- [content_moderator.py](file://app/media/utils/content_moderator.py)

**Section sources**
- [content_moderator.py](file://app/media/utils/content_moderator.py)

### Appeals and Escalation Workflow
- Purpose: Handle appeals and escalate complex cases automatically based on rules.
- Behavior:
  - Appeal processing increments appeal count and triggers escalation rules.
  - Escalation rules include high risk score, appeal thresholds, SLA breach hours, and legal requirements.
  - Logs escalation actions and updates moderation level.

```mermaid
flowchart TD
Appeal([File Appeal]) --> Incr["Increment Appeal Count"]
Incr --> CheckRules["Check Escalation Rules"]
CheckRules --> Trigger{"Any Rule Matches?"}
Trigger --> |Yes| Escalate["Escalate to Higher Level"]
Trigger --> |No| Keep["Keep Current Level"]
Escalate --> Log["Log Escalation Action"]
Keep --> End([Done])
Log --> End
```

**Diagram sources**
- [escalation_workflow.py](file://app/admin/admin_services/escalation_workflow.py)

**Section sources**
- [escalation_workflow.py](file://app/admin/admin_services/escalation_workflow.py)

### Compliance Case Escalation
- Purpose: Update compliance cases with new priorities and SLAs, and record escalation notes.
- Behavior: Adjusts case priority and recalculates SLA due time based on priority; appends system note; logs forensic audit.

```mermaid
flowchart TD
Start([Escalate Compliance Case]) --> Update["Update Priority & SLA"]
Update --> Note["Append Case Note"]
Note --> Commit["Commit Transaction"]
Commit --> Audit["Log Forensic Audit"]
Audit --> End([Done])
```

**Diagram sources**
- [compliance_services.py](file://app/admin/compliance/services.py)

**Section sources**
- [compliance_services.py](file://app/admin/compliance/services.py)

## Dependency Analysis
- Routes depend on:
  - Flag services for create/resolve operations
  - Registry for review URL resolution
  - Models for queries and pagination
  - Audit logging for compliance
- Pipeline depends on:
  - Validation per category
  - Flag services for creation
- Media moderator is independent but integrates into upload flows and can trigger flag creation via services.
- Escalation workflow depends on:
  - Moderation logs and flag states
  - Compliance services for case updates

```mermaid
graph LR
Routes["Moderator Routes"] --> Services["Flag Services"]
Routes --> Registry["Registry"]
Routes --> Models["Models"]
Routes --> Audit["Audit Log"]
Pipeline["Submission Pipeline"] --> Services
Pipeline --> Validators["Category Validators"]
Media["Content Moderator"] --> Services
Escalation["Escalation Workflow"] --> Compliance["Compliance Services"]
Escalation --> Audit
```

**Diagram sources**
- [routes.py](file://app/admin/moderator/routes.py)
- [services.py](file://app/admin/services.py)
- [registry.py](file://app/admin/moderator/registry.py)
- [pipeline.py](file://app/admin/moderator/pipeline.py)
- [content_moderator.py](file://app/media/utils/content_moderator.py)
- [escalation_workflow.py](file://app/admin/admin_services/escalation_workflow.py)
- [compliance_services.py](file://app/admin/compliance/services.py)

**Section sources**
- [routes.py](file://app/admin/moderator/routes.py)
- [services.py](file://app/admin/services.py)
- [registry.py](file://app/admin/moderator/registry.py)
- [pipeline.py](file://app/admin/moderator/pipeline.py)
- [content_moderator.py](file://app/media/utils/content_moderator.py)
- [escalation_workflow.py](file://app/admin/admin_services/escalation_workflow.py)
- [compliance_services.py](file://app/admin/compliance/services.py)

## Performance Considerations
- Dashboard and flagged lists use paginated queries and group-by counts to minimize overhead.
- SLA calculations are performed at flag creation time to avoid repeated computations.
- Image moderation uses downsampled images for brightness and color variance checks to reduce CPU usage.
- Registry lookups are in-memory dictionaries for fast review URL resolution.
- Bulk actions process only pending items and commit once to reduce transaction overhead.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Entity not showing in dashboard:
  - Ensure the module calls register_module with correct entity_type and review_url_fn.
  - Verify auto-registration did not fail due to missing dependencies.
- Review URL returns 404:
  - Implement the admin view endpoint referenced by review_url_fn.
- Permissions denied:
  - Confirm the user has the required role or global permission (e.g., content.flag).
- SLA not updating:
  - Check priority passed to create_flag; SLA due time is computed based on priority.
- External safety service unavailable:
  - The content moderator fails open on exceptions; ensure fallback logic handles safe decisions gracefully.

**Section sources**
- [Moderation.md](file://Readme's/Moderation.md)
- [registry.py](file://app/admin/moderator/registry.py)
- [services.py](file://app/admin/services.py)
- [content_moderator.py](file://app/media/utils/content_moderator.py)

## Conclusion
The Content Moderation System provides a comprehensive, extensible framework for discovering, flagging, reviewing, and resolving user-generated content across multiple platform domains. It combines local heuristics with optional external safety services, enforces SLA-driven prioritization, supports appeals and rule-based escalations, and maintains robust audit trails for compliance. The universal registry and pipeline enable seamless integration of new modules while keeping the moderator experience unified and efficient.