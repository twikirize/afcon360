# Data Isolation & Security Boundaries

<cite>
**Referenced Files in This Document**
- [context.py](file://app/auth/context.py)
- [context.py](file://app/core/context.py)
- [identity_service.py](file://app/accommodation/services/identity_service.py)
- [UNIFIED_IDENTITY_CONTEXT_SPEC.md](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md)
- [Events_Phase1_Identity_Context_Spec.md](file://app/events/Events_Phase1_Identity_Context_Spec.md)
- [Events_Phase4_Ownership_Authority_Consistency_Investigation.md](file://app/events/Events_Phase4_Ownership_Authority_Consistency_Investigation.md)
- [STAGE_4A_UNIVERSAL_PROVIDER_ARCHITECTURE_DECISION_REPORT.md](file://STAGE_4A_UNIVERSAL_PROVIDER_ARCHITECTURE_DECISION_REPORT.md)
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
This document explains how the application enforces data isolation and security boundaries in multi-tenant environments. It focuses on organization-level segregation, context-aware query scoping, cross-tenant access prevention, permission evaluation, privilege escalation prevention, audit trail requirements, performance considerations, and practical secure access patterns. The guidance is grounded in the canonical operating-context resolution system and related domain specifications.

## Project Structure
The multi-tenant boundary logic is centered around:
- A canonical context resolver that derives eligible contexts from live assignments.
- Request-scoped identity helpers that separate actor from effective user.
- Domain-specific eligibility checks for accommodation hosting and event ownership.
- Documentation contracts that define how organization context relates to resources such as events.

```mermaid
graph TB
subgraph "Auth Context Layer"
AC["auth.context<br/>ContextType, ContextDescriptor,<br/>get_available_contexts,<br/>validate_context,<br/>switch_context,<br/>resolve_request_context"]
RC["core.context<br/>RequestContext<br/>actor vs effective_user"]
end
subgraph "Domain Eligibility"
AIS["accommodation.identity_service<br/>can_org_host()"]
end
subgraph "Domain Contracts"
UIC["UNIFIED_IDENTITY_CONTEXT_SPEC.md<br/>organization_id usage"]
E1["Events_Phase1_Identity_Context_Spec.md<br/>organization_id semantics"]
E4["Events_Phase4_Ownership_Authority_Consistency_Investigation.md<br/>ownership vs org membership"]
end
AC --> AIS
AC --> UIC
AC --> E1
AC --> E4
RC --> AC
```

**Diagram sources**
- [context.py:19-105](file://app/auth/context.py#L19-L105)
- [context.py:587-632](file://app/auth/context.py#L587-L632)
- [context.py:648-721](file://app/auth/context.py#L648-L721)
- [context.py:780-800](file://app/auth/context.py#L780-L800)
- [context.py:20-25](file://app/core/context.py#L20-L25)
- [identity_service.py:55-60](file://app/accommodation/services/identity_service.py#L55-L60)
- [UNIFIED_IDENTITY_CONTEXT_SPEC.md:280-295](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L280-L295)
- [Events_Phase1_Identity_Context_Spec.md:70-120](file://app/events/Events_Phase1_Identity_Context_Spec.md#L70-L120)
- [Events_Phase4_Ownership_Authority_Consistency_Investigation.md:20-40](file://app/events/Events_Phase4_Ownership_Authority_Consistency_Investigation.md#L20-L40)

**Section sources**
- [context.py:1-105](file://app/auth/context.py#L1-L105)
- [context.py:587-800](file://app/auth/context.py#L587-L800)
- [context.py:20-40](file://app/core/context.py#L20-L40)
- [identity_service.py:55-60](file://app/accommodation/services/identity_service.py#L55-L60)
- [UNIFIED_IDENTITY_CONTEXT_SPEC.md:280-295](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L280-L295)
- [Events_Phase1_Identity_Context_Spec.md:70-120](file://app/events/Events_Phase1_Identity_Context_Spec.md#L70-L120)
- [Events_Phase4_Ownership_Authority_Consistency_Investigation.md:20-40](file://app/events/Events_Phase4_Ownership_Authority_Consistency_Investigation.md#L20-L40)

## Core Components
- Canonical context types and descriptors define safe, public-facing context boundaries.
- Context resolution validates against live database-backed assignments before allowing a workspace switch or request-local override.
- Organization membership, event roles, platform roles, driver profiles, and host eligibility are all revalidated at selection time.
- Request-scoped identity separates the real actor from the effective user to prevent impersonation leakage across requests.

Key responsibilities:
- Derive eligible contexts from assignments rather than capability rows alone.
- Enforce lifecycle state checks (e.g., blocked event states, suspended organizations).
- Provide both session-wide and request-local context switching with strict validation.
- Expose metadata for downstream permission lookups without leaking internal IDs.

**Section sources**
- [context.py:19-105](file://app/auth/context.py#L19-L105)
- [context.py:204-287](file://app/auth/context.py#L204-L287)
- [context.py:308-493](file://app/auth/context.py#L308-L493)
- [context.py:587-632](file://app/auth/context.py#L587-L632)
- [context.py:648-721](file://app/auth/context.py#L648-L721)
- [context.py:780-800](file://app/auth/context.py#L780-L800)
- [context.py:20-40](file://app/core/context.py#L20-L40)

## Architecture Overview
The system uses a two-layer approach:
- Auth layer resolves and validates operating contexts derived from live assignments.
- Core layer exposes actor/effective-user separation for forensically safe auditing and policy decisions.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Flask Route"
participant Ctx as "auth.context"
participant DB as "Database"
participant Policy as "Permission/Evaluator"
participant Core as "core.context"
Client->>Route : "Request with target context"
Route->>Ctx : "validate_context(user, requested)"
Ctx->>DB : "Load memberships, roles, event roles, driver/host records"
DB-->>Ctx : "Live assignment rows"
Ctx-->>Route : "ContextDescriptor or None"
Route->>Core : "set_actor / set_effective_user"
Core-->>Route : "Actor and effective user"
Route->>Policy : "Evaluate permissions using descriptor metadata"
Policy-->>Route : "Allow/Deny"
Route-->>Client : "Response scoped to tenant"
```

**Diagram sources**
- [context.py:613-632](file://app/auth/context.py#L613-L632)
- [context.py:648-721](file://app/auth/context.py#L648-L721)
- [context.py:780-800](file://app/auth/context.py#L780-L800)
- [context.py:20-40](file://app/core/context.py#L20-L40)

## Detailed Component Analysis

### Context Types and Descriptors
Context types include personal, organisation, event, driver, accommodation_host, and platform. Each descriptor carries a stable public identifier, label, role, optional workspace URL, and permission lookup metadata. This design ensures downstream components receive only what they need to scope queries and enforce policies.

```mermaid
classDiagram
class ContextType {
+PERSONAL
+ORGANISATION
+EVENT
+DRIVER
+ACCOMMODATION_HOST
+PLATFORM
}
class ContextDescriptor {
+type
+public_id
+label
+role
+workspace_url
+permission_lookup_metadata
+to_dict()
}
class RequestContext {
+set_actor(user)
+set_effective_user(user)
+get_actor()
+get_effective_user()
}
ContextDescriptor --> ContextType : "uses"
RequestContext ..> ContextDescriptor : "operates within"
```

**Diagram sources**
- [context.py:19-25](file://app/auth/context.py#L19-L25)
- [context.py:64-92](file://app/auth/context.py#L64-L92)
- [context.py:20-40](file://app/core/context.py#L20-L40)

**Section sources**
- [context.py:19-92](file://app/auth/context.py#L19-L92)
- [context.py:20-40](file://app/core/context.py#L20-L40)

### Context Resolution and Validation
Context resolution performs fresh database-backed validation:
- Personal context is always available for live users.
- Platform contexts derive from global roles with scope filtering.
- Organisation contexts require active membership and live organization lifecycle.
- Event contexts combine EventRole assignments, individual ownership, and organization-owned events where the user holds org_owner/org_admin.
- Driver and host contexts depend on live profile/state checks and domain eligibility services.

```mermaid
flowchart TD
Start(["Resolve Context"]) --> CheckUser["Check live user"]
CheckUser --> |Not live| PersonalOnly["Return Personal context"]
CheckUser --> |Live| LoadAssignments["Load memberships, roles, event roles, driver/host"]
LoadAssignments --> BuildPersonal["Build Personal descriptor"]
BuildPersonal --> BuildPlatform["Build Platform descriptors"]
BuildPlatform --> BuildOrg["Build Organisation descriptors"]
BuildOrg --> BuildEvent["Build Event descriptors"]
BuildEvent --> BuildDriver["Build Driver descriptor"]
BuildDriver --> BuildHost["Build Host descriptors"]
BuildHost --> Deduplicate["Deduplicate by type/public_id/role"]
Deduplicate --> ValidateRequest{"Requested context valid?"}
ValidateRequest --> |No| Deny["Return None or raise error"]
ValidateRequest --> |Yes| Store["Store session or request-local context"]
Store --> End(["Return ContextDescriptor"])
```

**Diagram sources**
- [context.py:587-632](file://app/auth/context.py#L587-L632)
- [context.py:648-721](file://app/auth/context.py#L648-L721)
- [context.py:780-800](file://app/auth/context.py#L780-L800)

**Section sources**
- [context.py:308-493](file://app/auth/context.py#L308-L493)
- [context.py:587-632](file://app/auth/context.py#L587-L632)
- [context.py:648-721](file://app/auth/context.py#L648-L721)
- [context.py:780-800](file://app/auth/context.py#L780-L800)

### Organization-Level Data Segregation
Organization context is derived from live memberships and roles. Only active, non-deleted memberships with live organizations are included. Workspace URLs and permission metadata are attached to enable downstream scoping.

```mermaid
flowchart TD
OStart(["Organisation Context"]) --> LoadMemberships["Load active memberships"]
LoadMemberships --> FilterOrg["Filter live organisations"]
FilterOrg --> IterateRoles["Iterate live role assignments"]
IterateRoles --> BuildDesc["Build descriptor with org metadata"]
BuildDesc --> OEnd(["Add to available contexts"])
```

**Diagram sources**
- [context.py:335-366](file://app/auth/context.py#L335-L366)

**Section sources**
- [context.py:335-366](file://app/auth/context.py#L335-L366)

### Cross-Tenant Access Prevention
Cross-tenant access is prevented by:
- Revalidating every selected context against live assignments.
- Rejecting ambiguous or invalid requests.
- Using request-local overrides that cannot persist across tabs or sessions.
- Separating actor from effective user to ensure audits reflect the true initiator.

```mermaid
sequenceDiagram
participant Caller as "Caller"
participant Ctx as "auth.context"
participant Session as "Session"
participant G as "Flask g"
Caller->>Ctx : "switch_context(user, requested)"
Ctx->>Ctx : "validate_context(user, requested)"
alt Valid
Ctx->>Session : "Write active_context_type/id/role"
Ctx-->>Caller : "ContextDescriptor"
else Invalid
Ctx-->>Caller : "Raise ContextSwitchError"
end
Caller->>Ctx : "set_request_context(user, requested)"
Ctx->>G : "Store request-local tuple"
Ctx-->>Caller : "ContextDescriptor or None"
```

**Diagram sources**
- [context.py:613-632](file://app/auth/context.py#L613-L632)
- [context.py:648-721](file://app/auth/context.py#L648-L721)

**Section sources**
- [context.py:613-721](file://app/auth/context.py#L613-L721)

### Permission Evaluation System and Context-Aware Queries
Permission evaluation relies on descriptor metadata such as organisation_id, event_id, event_role_id, driver_id, and host identifiers. Downstream services should use these fields to scope queries and enforce per-tenant boundaries. Events also reference organization_id for organizational context checks; this field does not imply ownership by itself.

```mermaid
flowchart TD
PStart(["Permission Evaluation"]) --> ReadMeta["Read descriptor metadata"]
ReadMeta --> ScopeQuery["Scope query by org/event/driver/host"]
ScopeQuery --> CheckAssignment["Recheck live assignment if needed"]
CheckAssignment --> Decision{"Authorized?"}
Decision --> |Yes| Allow["Proceed with scoped operation"]
Decision --> |No| Deny["Reject cross-tenant access"]
Allow --> PEnd(["Return result"])
Deny --> PEnd
```

**Diagram sources**
- [context.py:64-92](file://app/auth/context.py#L64-L92)
- [context.py:335-366](file://app/auth/context.py#L335-L366)
- [context.py:369-493](file://app/auth/context.py#L369-L493)
- [UNIFIED_IDENTITY_CONTEXT_SPEC.md:280-295](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L280-L295)
- [Events_Phase1_Identity_Context_Spec.md:70-120](file://app/events/Events_Phase1_Identity_Context_Spec.md#L70-L120)

**Section sources**
- [context.py:64-92](file://app/auth/context.py#L64-L92)
- [context.py:335-493](file://app/auth/context.py#L335-L493)
- [UNIFIED_IDENTITY_CONTEXT_SPEC.md:280-295](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L280-L295)
- [Events_Phase1_Identity_Context_Spec.md:70-120](file://app/events/Events_Phase1_Identity_Context_Spec.md#L70-L120)

### Security Policies for Cross-Context Operations
- Provider participation must not create domain resources; provider layer asserts subject existence and registers intentions while domain layer owns resource creation.
- Capability activation is not required to select a provider context; operational writes apply additional gates.
- Driver workspace entry is a participation context; go-live operations remain gated independently.

```mermaid
flowchart TD
SStart(["Cross-Context Operation"]) --> AssertSubject["Assert subject existence"]
AssertSubject --> RegisterIntent["Register intention (provider layer)"]
RegisterIntent --> DomainCreate["Domain layer creates resource"]
DomainCreate --> GateOps["Operational write gate (capability/compliance)"]
GateOps --> SEnd(["Complete or deny"])
```

**Diagram sources**
- [STAGE_4A_UNIVERSAL_PROVIDER_ARCHITECTURE_DECISION_REPORT.md:253-279](file://STAGE_4A_UNIVERSAL_PROVIDER_ARCHITECTURE_DECISION_REPORT.md#L253-L279)
- [context.py:496-527](file://app/auth/context.py#L496-L527)

**Section sources**
- [STAGE_4A_UNIVERSAL_PROVIDER_ARCHITECTURE_DECISION_REPORT.md:253-279](file://STAGE_4A_UNIVERSAL_PROVIDER_ARCHITECTURE_DECISION_REPORT.md#L253-L279)
- [context.py:496-527](file://app/auth/context.py#L496-L527)

### Privilege Escalation Prevention
- Context switching requires explicit validation; invalid requests raise errors.
- Request-local context overrides do not mutate session state and are bound to the current request.
- Actor and effective user are separated so audits capture the true initiator even under impersonation.

```mermaid
flowchart TD
EStart(["Escalation Risk"]) --> Validate["Validate requested context"]
Validate --> |Invalid| Block["Block and log"]
Validate --> |Valid| Scope["Scope to request or session"]
Scope --> Audit["Record actor vs effective user"]
Audit --> EEnd(["Enforced boundary"])
```

**Diagram sources**
- [context.py:613-721](file://app/auth/context.py#L613-L721)
- [context.py:20-40](file://app/core/context.py#L20-L40)

**Section sources**
- [context.py:613-721](file://app/auth/context.py#L613-L721)
- [context.py:20-40](file://app/core/context.py#L20-L40)

### Audit Trail Requirements
- Use actor and effective user to attribute actions accurately.
- Include descriptor metadata (organisation_id, event_id, event_role_id, driver_id, host identifiers) in audit payloads.
- Log context switches and failed validations to detect cross-tenant attempts.

**Section sources**
- [context.py:64-92](file://app/auth/context.py#L64-L92)
- [context.py:613-721](file://app/auth/context.py#L613-L721)
- [context.py:20-40](file://app/core/context.py#L20-L40)

### Practical Examples of Secure Data Access Patterns
- Query filtering by organization context:
  - Use descriptor.metadata.organisation_id to filter tenant-scoped resources.
  - For events, combine organization_id with event role or ownership checks as defined by domain specs.
- Permission checking utilities:
  - Resolve the active context first, then pass descriptor metadata into service methods.
  - Revalidate live assignments when performing sensitive writes.
- Cross-context operations:
  - Never trust client-supplied organization_id without validating it against the active context.
  - Require explicit context switch or request-local override through validated APIs.

**Section sources**
- [context.py:335-366](file://app/auth/context.py#L335-L366)
- [context.py:369-493](file://app/auth/context.py#L369-L493)
- [UNIFIED_IDENTITY_CONTEXT_SPEC.md:280-295](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L280-L295)
- [Events_Phase1_Identity_Context_Spec.md:70-120](file://app/events/Events_Phase1_Identity_Context_Spec.md#L70-L120)

## Dependency Analysis
The context resolver depends on domain models and services lazily imported to avoid circular dependencies. It also integrates with accommodation identity eligibility and event ownership/membership checks.

```mermaid
graph LR
AC["auth.context"] --> OM["OrganisationMember"]
AC --> UR["UserRole"]
AC --> ER["EventRole"]
AC --> EV["Event"]
AC --> DP["DriverProfile"]
AC --> AIS["AccommodationIdentityService.can_org_host"]
AC --> RP["Role (platform ranking)"]
```

**Diagram sources**
- [context.py:223-287](file://app/auth/context.py#L223-L287)
- [context.py:369-493](file://app/auth/context.py#L369-L493)
- [context.py:530-584](file://app/auth/context.py#L530-L584)
- [context.py:734-743](file://app/auth/context.py#L734-L743)
- [identity_service.py:55-60](file://app/accommodation/services/identity_service.py#L55-L60)

**Section sources**
- [context.py:223-287](file://app/auth/context.py#L223-L287)
- [context.py:369-493](file://app/auth/context.py#L369-L493)
- [context.py:530-584](file://app/auth/context.py#L530-L584)
- [context.py:734-743](file://app/auth/context.py#L734-L743)
- [identity_service.py:55-60](file://app/accommodation/services/identity_service.py#L55-L60)

## Performance Considerations
- Prefer request-local context overrides for single-request scoping to avoid session churn.
- Cache descriptor metadata where appropriate, but always revalidate live assignments for critical paths.
- Scope queries early using organization_id, event_id, and other metadata to minimize row scans.
- Avoid loading entire membership graphs; fetch only required rows via targeted filters.
- Monitor cross-tenant access patterns by logging context resolution outcomes and denied switches.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Ambiguous workspace selection:
  - Supply explicit public_id or let the user choose from the context switcher.
- Invalid context switch:
  - Ensure the requested type and public_id match an eligible descriptor.
- Cross-tenant read/write failures:
  - Verify that the active context matches the tenant of the target resource.
- Impersonation audit gaps:
  - Confirm actor and effective user are set correctly for each request.

**Section sources**
- [context.py:613-721](file://app/auth/context.py#L613-L721)
- [context.py:20-40](file://app/core/context.py#L20-L40)

## Conclusion
Multi-tenant isolation in this system is enforced through a canonical context resolution layer that validates live assignments, scopes queries via descriptor metadata, and prevents cross-tenant access. Combining strict context switching, request-local overrides, and actor/effective-user separation yields robust boundaries. Follow the documented patterns for permission evaluation, audit trails, and performance optimization to maintain secure and efficient operations.

[No sources needed since this section summarizes without analyzing specific files]