# Member Invitations & Onboarding

<cite>
**Referenced Files in This Document**
- [organisation_member.py](file://app/identity/models/organisation_member.py)
- [org_admin.py](file://app/admin/route_modules/org_admin.py)
- [onboarding_routes.py](file://app/auth/onboarding_routes.py)
- [pending_registration.py](file://app/auth/pending_registration.py)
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
This document explains the member invitation and onboarding workflows for organisations, focusing on:
- Invitation lifecycle (creation, email delivery, acceptance, role assignment)
- Token generation, expiration handling, and security measures
- Onboarding state management via the OrganisationMember meta field
- Practical examples for sending invitations, accepting them, and managing pending invitations
- Validation, duplicate prevention, and integration with external identity systems
- API endpoints for invitation operations and error handling patterns

The content is grounded in the repository’s admin invitation routes, organisation membership model, and onboarding flows.

## Project Structure
Invitation and onboarding functionality spans several modules:
- Admin UI routes for listing and creating invitations
- Organisation membership model that stores onboarding state in a JSON meta field
- Onboarding routes that create organisations and members, provision roles, and set default contexts
- Pending registration utilities that manage tokenized verification sessions with expiry and rate limiting

```mermaid
graph TB
subgraph "Admin Module"
A["admin/route_modules/org_admin.py"]
end
subgraph "Identity Models"
B["identity/models/organisation_member.py"]
end
subgraph "Auth Onboarding"
C["auth/onboarding_routes.py"]
D["auth/pending_registration.py"]
end
A --> |"creates invitation via service"| B
C --> |"creates org + member + roles"| B
D --> |"token store + TTL checks"| C
```

**Diagram sources**
- [org_admin.py:380-446](file://app/admin/route_modules/org_admin.py#L380-L446)
- [organisation_member.py:38-163](file://app/identity/models/organisation_member.py#L38-L163)
- [onboarding_routes.py:780-902](file://app/auth/onboarding_routes.py#L780-L902)
- [pending_registration.py:329-371](file://app/auth/pending_registration.py#L329-L371)

**Section sources**
- [org_admin.py:380-446](file://app/admin/route_modules/org_admin.py#L380-L446)
- [organisation_member.py:38-163](file://app/identity/models/organisation_member.py#L38-L163)
- [onboarding_routes.py:780-902](file://app/auth/onboarding_routes.py#L780-L902)
- [pending_registration.py:329-371](file://app/auth/pending_registration.py#L329-L371)

## Core Components
- OrganisationMember model:
  - Stores user-to-org linkage, active status, job title, and flexible metadata (meta JSON).
  - Provides effective permission computation and cache invalidation helpers.
  - Meta field is the canonical place to persist onboarding state such as pending steps or notes.

- Admin invitation routes:
  - List invitations with pagination and status filtering.
  - Create invitations by collecting form data and delegating to an organization service.

- Onboarding routes:
  - Validate inputs (organisation type, country code, optional tax ID).
  - Create Organisation and OrganisationMember atomically within a transaction.
  - Provision org roles and assign creator as org_owner.
  - Set user default org and mark profile complete.

- Pending registration utilities:
  - Manage tokenized verification sessions with hard deadlines, TTLs, and rate limiting.
  - Clean up expired entries and index by hashed email for deduplication.

**Section sources**
- [organisation_member.py:38-163](file://app/identity/models/organisation_member.py#L38-L163)
- [org_admin.py:380-446](file://app/admin/route_modules/org_admin.py#L380-L446)
- [onboarding_routes.py:780-902](file://app/auth/onboarding_routes.py#L780-L902)
- [pending_registration.py:329-371](file://app/auth/pending_registration.py#L329-L371)

## Architecture Overview
The invitation and onboarding architecture integrates admin UI, services, models, and auth utilities:

```mermaid
sequenceDiagram
participant Admin as "Admin UI"
participant Routes as "org_admin.py"
participant Service as "OrganizationService"
participant Model as "OrganisationMember"
participant Onboard as "onboarding_routes.py"
participant Pending as "pending_registration.py"
Admin->>Routes : GET /org-admin/invitations
Routes->>Model : Query invitations (status filter)
Model-->>Routes : Paginated list
Routes-->>Admin : Render invitations page
Admin->>Routes : POST /org-admin/invitations/create
Routes->>Service : create_invitation(data)
Service-->>Routes : Invitation result
Routes-->>Admin : Redirect with flash message
Note over Onboard,Pending : Onboarding creates org + member,<br/>provisions roles, sets defaults.<br/>Pending handles tokenized verification<br/>with TTL and rate limits.
```

**Diagram sources**
- [org_admin.py:380-446](file://app/admin/route_modules/org_admin.py#L380-L446)
- [organisation_member.py:38-163](file://app/identity/models/organisation_member.py#L38-L163)
- [onboarding_routes.py:780-902](file://app/auth/onboarding_routes.py#L780-L902)
- [pending_registration.py:329-371](file://app/auth/pending_registration.py#L329-L371)

## Detailed Component Analysis

### Invitation Lifecycle (Email-Based, Acceptance, Role Assignment)
- Creation:
  - Admin route collects email, organization_id, role, message, expires_at, created_by.
  - Delegates to OrganizationService.create_invitation to generate and send the invitation.
- Acceptance:
  - Acceptance typically redirects to onboarding where the user completes identity and org setup.
  - Onboarding flow creates Organisation and OrganisationMember, provisions roles, and assigns org_owner to the creator.
- Automatic role assignment:
  - During onboarding, roles are provisioned and the creator receives the org_owner role.
  - Additional roles can be assigned later through org role management.

```mermaid
flowchart TD
Start(["Start"]) --> Create["Create Invitation<br/>email, org_id, role, expires_at"]
Create --> Send["Send Email with Invite Link"]
Send --> Accept{"User Accepts?"}
Accept --> |No| Expire["Expire After TTL"]
Accept --> |Yes| Onboard["Onboarding Flow"]
Onboard --> Validate["Validate Inputs<br/>type, country, tax_id"]
Validate --> CreateOrg["Create Organisation"]
CreateOrg --> CreateMember["Create OrganisationMember"]
CreateMember --> ProvisionRoles["Provision Org Roles"]
ProvisionRoles --> AssignOwner["Assign Creator as org_owner"]
AssignOwner --> SetDefault["Set User Default Org"]
SetDefault --> Complete(["Complete"])
Expire --> End(["End"])
Complete --> End
```

**Diagram sources**
- [org_admin.py:415-446](file://app/admin/route_modules/org_admin.py#L415-L446)
- [onboarding_routes.py:780-902](file://app/auth/onboarding_routes.py#L780-L902)

**Section sources**
- [org_admin.py:415-446](file://app/admin/route_modules/org_admin.py#L415-L446)
- [onboarding_routes.py:780-902](file://app/auth/onboarding_routes.py#L780-L902)

### Invitation Token Generation, Expiration Handling, and Security
- Token storage and TTL:
  - Pending registration utilities maintain tokenized sessions with hard deadlines and TTLs.
  - Expired tokens are cleaned up; email-based indexes use hashed emails to avoid storing raw addresses.
- Rate limiting:
  - Checks per-email and per-IP to prevent abuse during verification.
- Security measures:
  - Hard deadlines enforce strict expiration.
  - Hashing of sensitive identifiers reduces exposure.
  - Cleanup routines ensure no stale tokens remain.

```mermaid
flowchart TD
TStart(["Token Request"]) --> Store["Store Token with Payload"]
Store --> TTL["Compute TTL from Hard Deadline"]
TTL --> CheckLimit{"Rate Limited?"}
CheckLimit --> |Yes| Deny["Return Limit Error"]
CheckLimit --> |No| OTP["Generate OTP / Code"]
OTP --> Deliver["Deliver via Channel"]
Deliver --> Verify{"Verify Token"}
Verify --> |Expired| Cleanup["Delete Key + Email Index"]
Verify --> |Valid| Proceed["Proceed to Next Step"]
Cleanup --> TEnd(["End"])
Proceed --> TEnd
```

**Diagram sources**
- [pending_registration.py:329-371](file://app/auth/pending_registration.py#L329-L371)

**Section sources**
- [pending_registration.py:329-371](file://app/auth/pending_registration.py#L329-L371)

### Onboarding State Management via OrganisationMember.meta
- The OrganisationMember model includes a JSON meta column intended for flexible metadata such as onboarding state, notes, and flags.
- Use cases:
  - Track which onboarding steps are completed.
  - Store temporary context like provider capability intents before finalization.
  - Persist audit-friendly notes without schema changes.

```mermaid
classDiagram
class OrganisationMember {
+BigInteger user_id
+BigInteger organisation_id
+String job_title
+Boolean is_active
+JSON meta
+effective_permissions() set~string~
+has_permission(permission_name) bool
+invalidate_permission_cache() void
+soft_delete() void
+restore() void
}
```

**Diagram sources**
- [organisation_member.py:38-163](file://app/identity/models/organisation_member.py#L38-L163)

**Section sources**
- [organisation_member.py:38-163](file://app/identity/models/organisation_member.py#L38-L163)

### Practical Examples
- Sending an invitation:
  - Use the admin route to collect form fields and call the organization service to create and send the invitation.
  - Ensure expires_at is set appropriately to control validity window.
- Handling acceptance:
  - Redirect accepted invites to the onboarding flow.
  - Onboarding validates inputs, creates org and member, provisions roles, and assigns org_owner.
- Managing pending invitations:
  - List invitations with status filters and pagination.
  - Handle errors gracefully and log failures for auditing.

```mermaid
sequenceDiagram
participant Admin as "Admin UI"
participant Routes as "org_admin.py"
participant Service as "OrganizationService"
participant Onboard as "onboarding_routes.py"
Admin->>Routes : POST /org-admin/invitations/create
Routes->>Service : create_invitation({email, org_id, role, message, expires_at, created_by})
Service-->>Routes : InvitationResult
Routes-->>Admin : Flash success/failure
Admin->>Routes : GET /org-admin/invitations?status=pending
Routes-->>Admin : Paginated invitations
User->>Onboard : Accept invite link
Onboard->>Onboard : Validate inputs
Onboard->>Onboard : Create org + member + roles
Onboard-->>User : Redirect to dashboard
```

**Diagram sources**
- [org_admin.py:380-446](file://app/admin/route_modules/org_admin.py#L380-L446)
- [onboarding_routes.py:780-902](file://app/auth/onboarding_routes.py#L780-L902)

**Section sources**
- [org_admin.py:380-446](file://app/admin/route_modules/org_admin.py#L380-L446)
- [onboarding_routes.py:780-902](file://app/auth/onboarding_routes.py#L780-L902)

### Validation, Duplicate Prevention, and External Identity Integration
- Validation:
  - Organisation type validated against canonical enum.
  - Country codes normalized to ISO alpha-2.
  - Optional tax_id treated as None when blank to avoid unique constraint collisions.
- Duplicate prevention:
  - Unique constraints on user_id + organisation_id for memberships.
  - Pending registration uses hashed email indexes to avoid duplicates and protect privacy.
- External identity integration:
  - Onboarding integrates with KYC/document upload flows and provider participation services.
  - Provider intentions are created before role provisioning to keep transactions atomic.

```mermaid
flowchart TD
VStart(["Input Data"]) --> TypeCheck["Validate Organisation Type"]
TypeCheck --> Country["Normalize Country Code"]
Country --> TaxID["Handle Optional Tax ID"]
TaxID --> UniqueCheck{"Unique Constraints?"}
UniqueCheck --> |No| Reject["Reject Duplicate"]
UniqueCheck --> |Yes| Proceed["Proceed to Create"]
Proceed --> KYB["KYB Documents (Optional)"]
KYB --> Provider["Provider Participation Intentions"]
Provider --> Roles["Provision Roles"]
Roles --> Done(["Done"])
Reject --> Done
```

**Diagram sources**
- [onboarding_routes.py:780-902](file://app/auth/onboarding_routes.py#L780-L902)
- [organisation_member.py:38-163](file://app/identity/models/organisation_member.py#L38-L163)

**Section sources**
- [onboarding_routes.py:780-902](file://app/auth/onboarding_routes.py#L780-L902)
- [organisation_member.py:38-163](file://app/identity/models/organisation_member.py#L38-L163)

### API Endpoints for Invitation Operations
- List invitations:
  - Endpoint: GET /org-admin/invitations
  - Parameters: page, status
  - Behavior: Filters by is_deleted and optional status; paginates results.
- Create invitation:
  - Endpoint: POST /org-admin/invitations/create
  - Form fields: email, organization_id, role, message, expires_at, created_by
  - Behavior: Calls OrganizationService.create_invitation; flashes success or error.

Error handling patterns:
- Logging exceptions and flashing user-friendly messages.
- Redirecting to dashboard or invitations list after errors.

**Section sources**
- [org_admin.py:380-446](file://app/admin/route_modules/org_admin.py#L380-L446)

## Dependency Analysis
Key dependencies and relationships:
- Admin routes depend on OrganizationService for invitation creation.
- Onboarding routes depend on validators, KYB models, and provider participation services.
- OrganisationMember depends on related role and permission models for effective permissions.

```mermaid
graph TB
R["org_admin.py"] --> S["OrganizationService"]
O["onboarding_routes.py"] --> V["Validators"]
O --> M["OrganisationMember"]
O --> P["Provider Participation"]
M --> RP["Role/Permission Models"]
```

**Diagram sources**
- [org_admin.py:380-446](file://app/admin/route_modules/org_admin.py#L380-L446)
- [onboarding_routes.py:780-902](file://app/auth/onboarding_routes.py#L780-L902)
- [organisation_member.py:38-163](file://app/identity/models/organisation_member.py#L38-L163)

**Section sources**
- [org_admin.py:380-446](file://app/admin/route_modules/org_admin.py#L380-L446)
- [onboarding_routes.py:780-902](file://app/auth/onboarding_routes.py#L780-L902)
- [organisation_member.py:38-163](file://app/identity/models/organisation_member.py#L38-L163)

## Performance Considerations
- Pagination and filtering:
  - Use query filters and ordering to minimize payload size.
- Transactional integrity:
  - Keep org/member/role provisioning within a single transaction to avoid partial states.
- Cache invalidation:
  - Invalidate effective_permissions cache after role/permission changes to ensure accuracy.
- Token cleanup:
  - Regularly clean expired tokens and email indexes to reduce storage overhead.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invitation creation fails:
  - Check form fields and service response; review logs for exceptions.
- Onboarding validation errors:
  - Ensure organisation type and country codes are valid; normalize country codes.
- Duplicate membership:
  - Enforce unique constraints on user_id + organisation_id; check existing memberships.
- Token expiration:
  - Verify hard deadline and TTL logic; ensure cleanup runs for expired keys.

**Section sources**
- [org_admin.py:380-446](file://app/admin/route_modules/org_admin.py#L380-L446)
- [onboarding_routes.py:780-902](file://app/auth/onboarding_routes.py#L780-L902)
- [pending_registration.py:329-371](file://app/auth/pending_registration.py#L329-L371)

## Conclusion
The invitation and onboarding system combines admin-driven invitation creation, robust onboarding validation, and secure tokenized verification. The OrganisationMember meta field enables flexible onboarding state tracking, while transactional guarantees and role provisioning ensure consistent membership setup. Proper validation, duplicate prevention, and integration points with external identity systems provide a solid foundation for scalable and secure member management.

[No sources needed since this section summarizes without analyzing specific files]