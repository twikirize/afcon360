# Organization Creation & Setup

<cite>
**Referenced Files in This Document**
- [organisation.py](file://app/identity/models/organisation.py)
- [organisation_member.py](file://app/identity/models/organisation_member.py)
- [organization_registration.py](file://app/identity/services/organization_registration.py)
- [organisation_slug.py](file://app/identity/services/organisation_slug.py)
- [onboarding_routes.py](file://app/auth/onboarding_routes.py)
- [routes.py](file://app/identity/routes.py)
- [settings.html](file://templates/org/settings.html)
- [test_organisation_slug.py](file://tests/test_organisation_slug.py)
- [test_org_creation_rbac_4b1.py](file://tests/test_org_creation_rbac_4b1.py)
- [test_assign_revoke_org_role.py](file://tests/test_assign_revoke_org_role.py)
- [test_stage4b3_organisation_capabilities.py](file://tests/test_stage4b3_organisation_capabilities.py)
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
This document explains the multi-tenant organization lifecycle with a focus on creation, registration, legal entity setup, profile configuration, and initial member assignment. It covers the organization data model, validation rules, business constraints, programmatic APIs, manual admin flows, boundaries, isolation mechanisms, cross-tenant security considerations, and settings customization.

The system separates:
- Identity and classification (what an organization is).
- Verification and compliance (KYB/KYC gates).
- Lifecycle state and operational activation.
- Role-based access control scoped per organization.
- Settings and module integration flags.

## Project Structure
Organization-related code is primarily located under identity models and services, with onboarding routes handling web flows and templates providing UI surfaces for settings and members.

```mermaid
graph TB
subgraph "Identity Layer"
OrgModel["Organisation<br/>models/organisation.py"]
MemberModel["OrganisationMember / OrgRole / OrgUserRole<br/>models/organisation_member.py"]
SlugService["Slug Service<br/>services/organisation_slug.py"]
RegService["Registration Service<br/>services/organization_registration.py"]
end
subgraph "Auth & Admin"
OnboardingRoutes["Onboarding Routes<br/>auth/onboarding_routes.py"]
IdentityRoutes["Identity Routes<br/>identity/routes.py"]
SettingsUI["Settings UI<br/>templates/org/settings.html"]
end
subgraph "Tests"
TestSlug["Slug Policy Tests<br/>tests/test_organisation_slug.py"]
TestRBAC["RBAC Isolation Tests<br/>tests/test_org_creation_rbac_4b1.py"]
TestAssign["Role Assignment Tests<br/>tests/test_assign_revoke_org_role.py"]
TestCap["Capability Activation Tests<br/>tests/test_stage4b3_organisation_capabilities.py"]
end
OnboardingRoutes --> RegService
RegService --> OrgModel
RegService --> SlugService
RegService --> MemberModel
IdentityRoutes --> OrgModel
SettingsUI --> IdentityRoutes
TestSlug --> SlugService
TestRBAC --> MemberModel
TestAssign --> MemberModel
TestCap --> OrgModel
```

**Diagram sources**
- [organisation.py:144-374](file://app/identity/models/organisation.py#L144-L374)
- [organisation_member.py:38-334](file://app/identity/models/organisation_member.py#L38-L334)
- [organization_registration.py:130-274](file://app/identity/services/organization_registration.py#L130-L274)
- [organisation_slug.py:40-98](file://app/identity/services/organisation_slug.py#L40-L98)
- [onboarding_routes.py:633-660](file://app/auth/onboarding_routes.py#L633-L660)
- [routes.py:693-717](file://app/identity/routes.py#L693-L717)
- [settings.html:735-841](file://templates/org/settings.html#L735-L841)
- [test_organisation_slug.py:33-103](file://tests/test_organisation_slug.py#L33-L103)
- [test_org_creation_rbac_4b1.py:290-354](file://tests/test_org_creation_rbac_4b1.py#L290-L354)
- [test_assign_revoke_org_role.py:115-219](file://tests/test_assign_revoke_org_role.py#L115-L219)
- [test_stage4b3_organisation_capabilities.py:409-435](file://tests/test_stage4b3_organisation_capabilities.py#L409-L435)

**Section sources**
- [organisation.py:144-374](file://app/identity/models/organisation.py#L144-L374)
- [organisation_member.py:38-334](file://app/identity/models/organisation_member.py#L38-L334)
- [organization_registration.py:130-274](file://app/identity/services/organization_registration.py#L130-L274)
- [organisation_slug.py:40-98](file://app/identity/services/organisation_slug.py#L40-L98)
- [onboarding_routes.py:633-660](file://app/auth/onboarding_routes.py#L633-L660)
- [routes.py:693-717](file://app/identity/routes.py#L693-L717)
- [settings.html:735-841](file://templates/org/settings.html#L735-L841)

## Core Components
- Organisation model: core identifiers (org_id, slug), legal identity (legal_name, org_type, registration_no), jurisdiction (country, region), verification and lifecycle states, settings JSON, relationships to members, roles, documents, licenses, KYB checks, and wallet account.
- Organisation membership and RBAC: OrganisationMember links users to organizations; OrgRole defines per-org role definitions; OrgUserRole assigns roles to members; OrgRolePermission maps roles to global permissions; OrgMemberPermission allows direct grants/denies.
- Registration service: validates input, enforces KYC gate, creates organisation atomically, provisions per-org roles, adds creator as member with owner role, initializes settings, and optionally starts verification.
- Slug service: derives stable, globally unique slugs from legal_name with deterministic fallback and immutability guarantees.
- Onboarding routes: web flow that collects organization details, persists them, sets session context to the new organization, and assigns owner role.
- Identity routes: update organization settings and classification repair.
- Settings UI: presents editable settings such as email/SMS notifications and public profile visibility.

Key responsibilities:
- Data integrity via unique constraints and enum validators.
- Business constraints enforced by service layer (KYC gate, required fields, type requirements).
- Clear separation between classification, verification, and activation.
- Per-organization RBAC isolation.

**Section sources**
- [organisation.py:144-374](file://app/identity/models/organisation.py#L144-L374)
- [organisation_member.py:38-334](file://app/identity/models/organisation_member.py#L38-L334)
- [organization_registration.py:130-274](file://app/identity/services/organization_registration.py#L130-L274)
- [organisation_slug.py:40-98](file://app/identity/services/organisation_slug.py#L40-L98)
- [onboarding_routes.py:633-660](file://app/auth/onboarding_routes.py#L633-L660)
- [routes.py:693-717](file://app/identity/routes.py#L693-L717)
- [settings.html:735-841](file://templates/org/settings.html#L735-L841)

## Architecture Overview
The organization creation workflow spans user onboarding, service validation, database persistence, RBAC provisioning, and optional verification initiation.

```mermaid
sequenceDiagram
participant User as "User"
participant Web as "Onboarding Routes"
participant Reg as "Registration Service"
participant DB as "Database"
participant Slug as "Slug Service"
participant Roles as "Role Provisioning"
User->>Web : Submit organization details
Web->>Reg : create_organization(data, creator_user)
Reg->>Reg : validate_registration_data()
Reg->>Reg : check personal KYC gate
Reg->>DB : begin transaction
Reg->>DB : insert Organisation
Reg->>Slug : ensure_unique_slug(org)
Slug-->>Reg : set org.slug
Reg->>Roles : provision_organisation_roles(org)
Reg->>DB : add OrganisationMember + OrgUserRole(owner)
Reg->>DB : commit transaction
Web-->>User : Redirect to org context
```

**Diagram sources**
- [onboarding_routes.py:633-660](file://app/auth/onboarding_routes.py#L633-L660)
- [organization_registration.py:130-274](file://app/identity/services/organization_registration.py#L130-L274)
- [organisation_slug.py:77-98](file://app/identity/services/organisation_slug.py#L77-L98)

## Detailed Component Analysis

### Organisation Data Model
The Organisation model defines:
- Identifiers: org_id (unique, indexed), slug (globally unique routing identifier).
- Legal identity: legal_name, org_type, registration_no.
- Jurisdiction: country, region.
- Compliance: verification_status, verification_scope, verified_at/by, moderation_notes, compliance_case_id/status/notes/reviewed_at/reviewer, referred_to_compliance/referred_at/referred_by.
- Lifecycle: lifecycle_state (default registered), is_operational.
- Ownership: primary_contact_user_id.
- Classification: organisation_type_code (canonical), industry_code, business_category (legacy read fallback).
- Settings: org_settings JSON with get_setting/set_setting helpers.
- Contact info: contact_email, contact_phone, headquarters_address, website.
- Data residency: data_residency_country.
- Metadata: meta JSON with defaults like preferred_payment_methods, default_currency, kyb_provider_id, risk_score, payment_verified.
- Relationships: users (members), licenses, documents, audit_logs, verifications, kyb_checks, ubos, kyb_documents, controllers, default_users, custom_roles, provider_capabilities.

Validation and resolution:
- Enum validators enforce valid verification_status and lifecycle_state values.
- business_category normalization preserves legacy behavior.
- organisation_type_code normalization accepts OrganizationType members or values; invalid non-empty values raise errors.
- Effective type resolution prefers canonical code, falls back to legacy category, then uses CORPORATE compatibility default.
- Capability projection returns unclassified capabilities when no explicit classification exists.

Operational status:
- update_operational_status recomputes is_operational based on verified documents/licenses and verification_status.

Verification helpers:
- is_fully_verified checks latest verification status and expiry.
- has_partial_verification checks pending/manual_review.
- has_expired_license/has_expired_document helpers.

Wallet integration:
- primary_account returns the primary ledger account owned by the organization.

```mermaid
classDiagram
class Organisation {
+string org_id
+string slug
+string legal_name
+string org_type
+string registration_no
+string country
+string region
+enum verification_status
+json verification_scope
+datetime verified_at
+string verified_by
+text moderation_notes
+bigint compliance_case_id
+string compliance_status
+text compliance_notes
+datetime compliance_reviewed_at
+bigint compliance_reviewed_by
+bool referred_to_compliance
+datetime referred_at
+bigint referred_by
+enum lifecycle_state
+bool is_operational
+bigint primary_contact_user_id
+string organisation_type_code
+string industry_code
+string business_category
+json org_settings
+string contact_email
+string contact_phone
+text headquarters_address
+string website
+string data_residency_country
+json meta
+bool is_active
+get_setting(key, default)
+set_setting(key, value)
+get_effective_org_type()
+get_capabilities()
+update_operational_status()
+is_fully_verified() bool
+has_partial_verification() bool
+primary_account
}
class OrganisationMember {
+bigint user_id
+bigint organisation_id
+string job_title
+bool is_active
+json meta
+effective_permissions set~string~
+has_permission(name) bool
}
class OrgRole {
+string name
+bigint organisation_id
+string description
+string template_name
+permission_names set~string~
}
class OrgUserRole {
+bigint organisation_member_id
+bigint role_id
+bigint assigned_by
+datetime assigned_at
}
class OrgRolePermission {
+bigint org_role_id
+bigint permission_id
}
class OrgMemberPermission {
+bigint member_id
+bigint permission_id
+bool granted
+bigint granted_by
+datetime granted_at
}
Organisation "1" --> "many" OrganisationMember : "users"
OrganisationMember "1" --> "many" OrgUserRole : "roles"
OrgRole "1" --> "many" OrgRolePermission : "permissions"
OrgUserRole "1" --> "1" OrgRole : "role_id -> org_roles.id"
OrganisationMember "1" --> "many" OrgMemberPermission : "direct_permissions"
```

**Diagram sources**
- [organisation.py:144-374](file://app/identity/models/organisation.py#L144-L374)
- [organisation_member.py:38-334](file://app/identity/models/organisation_member.py#L38-L334)

**Section sources**
- [organisation.py:144-374](file://app/identity/models/organisation.py#L144-L374)
- [organisation_member.py:38-334](file://app/identity/models/organisation_member.py#L38-L334)

### Organization Registration Workflow
The registration service performs:
- Input validation with mode-aware required fields (testing vs standard).
- Email, phone, and website format checks.
- Personal KYC gate requiring phone/email verification and minimum tier.
- Atomic transaction creating Organisation, setting initial settings, ensuring unique slug, provisioning per-org roles, adding creator as member with owner role, and initiating verification if required by type.

```mermaid
flowchart TD
Start(["Start Registration"]) --> Validate["Validate registration data"]
Validate --> Valid{"Valid?"}
Valid --> |No| ReturnErrors["Return validation errors"]
Valid --> |Yes| CheckKYC["Check creator KYC gate"]
CheckKYC --> KYCOK{"KYC OK?"}
KYCOK --> |No| KYCError["Return KYC error"]
KYCOK --> |Yes| BeginTx["Begin transaction"]
BeginTx --> CreateOrg["Create Organisation row"]
CreateOrg --> SetSettings["Set initial org settings"]
SetSettings --> EnsureSlug["ensure_unique_slug(org)"]
EnsureSlug --> ProvisionRoles["provision_organisation_roles(org)"]
ProvisionRoles --> AddMember["Add OrganisationMember (creator)"]
AddMember --> AssignOwner["Assign OrgUserRole (org_owner)"]
AssignOwner --> InitVerify{"Requires license?"}
InitVerify --> |Yes| StartVerify["initiate_verification(org)"]
InitVerify --> |No| CommitTx["Commit transaction"]
StartVerify --> CommitTx
CommitTx --> End(["End Registration"])
ReturnErrors --> End
KYCError --> End
```

**Diagram sources**
- [organization_registration.py:130-274](file://app/identity/services/organization_registration.py#L130-L274)

**Section sources**
- [organization_registration.py:24-64](file://app/identity/services/organization_registration.py#L24-L64)
- [organization_registration.py:130-274](file://app/identity/services/organization_registration.py#L130-L274)

### Slug Policy and Immutability
Slug generation:
- Derives base slug from first two meaningful words of legal_name.
- Lowercases, strips punctuation, joins with underscores.
- Excludes administrative stopwords.
- Ensures global uniqueness with numeric colliders (-2, -3, ...).
- Falls back deterministically to org_id-derived slug when no meaningful words exist.
- Immutable once assigned; changes to legal_name do not alter slug.

```mermaid
flowchart TD
A["Input legal_name"] --> B["Tokenize and lowercase"]
B --> C["Remove stopwords"]
C --> D{"Meaningful words >= 2?"}
D --> |Yes| E["Join first two with '_'"]
D --> |No| F["Fallback to org_id-derived slug"]
E --> G["Check existing slugs"]
F --> G
G --> H{"Collision?"}
H --> |Yes| I["Append -2, -3, ... until free"]
H --> |No| J["Use candidate"]
I --> K["Set org.slug"]
J --> K
```

**Diagram sources**
- [organisation_slug.py:40-98](file://app/identity/services/organisation_slug.py#L40-L98)
- [test_organisation_slug.py:33-103](file://tests/test_organisation_slug.py#L33-L103)

**Section sources**
- [organisation_slug.py:40-98](file://app/identity/services/organisation_slug.py#L40-L98)
- [test_organisation_slug.py:33-103](file://tests/test_organisation_slug.py#L33-L103)

### Initial Member Assignment and RBAC Isolation
- Creator becomes OrganisationMember and receives org_owner role via OrgUserRole.
- Per-org OrgRole instances are provisioned; assignments reference org_roles.id, not global roles.id.
- Tests verify isolation: roles and assignments never cross organization boundaries.
- Direct member permissions can override role defaults; org_owner always receives all org.* permissions.

```mermaid
sequenceDiagram
participant Creator as "Creator User"
participant Reg as "Registration Service"
participant DB as "Database"
participant Roles as "OrgRole Provisioning"
Creator->>Reg : create_organization(...)
Reg->>DB : insert Organisation
Reg->>Roles : provision_organisation_roles(org)
Reg->>DB : insert OrganisationMember(creator)
Reg->>DB : insert OrgUserRole(member, org_owner)
Note over DB : org_roles.id != roles.id<br/>assignments scoped to org
```

**Diagram sources**
- [organization_registration.py:232-257](file://app/identity/services/organization_registration.py#L232-L257)
- [organisation_member.py:170-197](file://app/identity/models/organisation_member.py#L170-L197)
- [test_org_creation_rbac_4b1.py:290-354](file://tests/test_org_creation_rbac_4b1.py#L290-L354)
- [test_assign_revoke_org_role.py:115-219](file://tests/test_assign_revoke_org_role.py#L115-L219)

**Section sources**
- [organization_registration.py:232-257](file://app/identity/services/organization_registration.py#L232-L257)
- [organisation_member.py:170-197](file://app/identity/models/organisation_member.py#L170-L197)
- [test_org_creation_rbac_4b1.py:290-354](file://tests/test_org_creation_rbac_4b1.py#L290-L354)
- [test_assign_revoke_org_role.py:115-219](file://tests/test_assign_revoke_org_role.py#L115-L219)

### Programmatic Organization Creation via APIs
Programmatic creation is performed through the registration service:
- Call create_organization(data, creator_user, org_settings).
- The service validates inputs, enforces KYC gate, creates the organization atomically, ensures slug uniqueness, provisions roles, adds creator as member with owner role, and initiates verification if required.
- Returns either the created Organisation or error list.

Practical usage patterns:
- Use testing mode org_settings for simplified requirements.
- Provide org_settings to configure KYC behavior and registration mode.
- Handle IntegrityError cases where duplicate details exist.

**Section sources**
- [organization_registration.py:130-274](file://app/identity/services/organization_registration.py#L130-L274)
- [organization_registration.py:24-64](file://app/identity/services/organization_registration.py#L24-L64)

### Manual Setup Through Admin Interfaces
Manual setup flows:
- Onboarding routes collect organization details across steps, persist data into session, and commit via _commit_organisation_onboarding.
- After successful creation, session context switches to the new organization (current_context = organization, current_org_id, current_org_name).
- Owner role is assigned to the creator, and default_org is set on the user.
- Optional KYB document upload is persisted within the same transaction.

Settings updates:
- Identity routes update organization settings including business description, notification preferences, and public profile visibility.
- Settings UI exposes toggles for email/SMS notifications and privacy controls.

**Section sources**
- [onboarding_routes.py:633-660](file://app/auth/onboarding_routes.py#L633-L660)
- [routes.py:693-717](file://app/identity/routes.py#L693-L717)
- [settings.html:735-841](file://templates/org/settings.html#L735-L841)

### Validation Rules and Business Constraints
- Required fields depend on registration mode: testing requires legal_name, org_type, contact_email; standard additionally requires country.
- Email must contain @; phone digits only after removing formatting; website must start with http:// or https://.
- Organization type must be a valid OrganizationType enum value.
- Personal KYC gate: creator must have phone_verified, email_verified, and KYC tier >= 2.
- Type-specific requirements may trigger verification initiation.

**Section sources**
- [organization_registration.py:24-64](file://app/identity/services/organization_registration.py#L24-L64)
- [organization_registration.py:149-160](file://app/identity/services/organization_registration.py#L149-L160)

### Organization Boundaries and Data Isolation
- Each organization has its own OrgRole instances; assignments reference org_roles.id scoped to the organization.
- Tests confirm no cross-organization role leakage and that assign_org_role resolves per-org roles.
- Membership rows are unique per user and organization; role assignments are unique per member and role.

**Section sources**
- [organisation_member.py:47-51](file://app/identity/models/organisation_member.py#L47-L51)
- [organisation_member.py:178-182](file://app/identity/models/organisation_member.py#L178-L182)
- [test_org_creation_rbac_4b1.py:290-354](file://tests/test_org_creation_rbac_4b1.py#L290-L354)
- [test_assign_revoke_org_role.py:115-219](file://tests/test_assign_revoke_org_role.py#L115-L219)

### Cross-Tenant Security Considerations
- Slug is a routing identifier only; it is not an authorization credential. Access is enforced by org membership and roles.
- Effective permissions computation includes role-based permissions, direct grants/denies, and unconditional org.* permissions for org_owner.
- Unique constraints prevent duplicate memberships and role assignments.
- Operational status depends on verification and document/license validity, preventing unintended activation.

**Section sources**
- [organisation_slug.py:1-19](file://app/identity/services/organisation_slug.py#L1-L19)
- [organisation_member.py:86-134](file://app/identity/models/organisation_member.py#L86-L134)
- [organisation.py:694-714](file://app/identity/models/organisation.py#L694-L714)

### Organization Settings and Customization
- Settings stored in org_settings JSON with safe getters/setters.
- Common settings include registration_date, creator_user_id, setup_completed, kyc_enabled, kyc_strict, kyc_auto_approve, default_kyc_level, max_kyc_level, registration_mode, and notification preferences.
- UI supports toggling email/SMS notifications and public profile visibility.
- Classification repair allows updating organisation_type_code server-side.

**Section sources**
- [organization_registration.py:188-215](file://app/identity/services/organization_registration.py#L188-L215)
- [routes.py:693-717](file://app/identity/routes.py#L693-L717)
- [settings.html:735-841](file://templates/org/settings.html#L735-L841)

## Dependency Analysis
```mermaid
graph LR
Reg["Registration Service"] --> Org["Organisation Model"]
Reg --> Slug["Slug Service"]
Reg --> Member["OrganisationMember / OrgRole / OrgUserRole"]
Onboard["Onboarding Routes"] --> Reg
Identity["Identity Routes"] --> Org
UI["Settings UI"] --> Identity
Tests["Test Suite"] --> Slug
Tests --> Member
Tests --> Org
```

**Diagram sources**
- [organization_registration.py:130-274](file://app/identity/services/organization_registration.py#L130-L274)
- [organisation_slug.py:40-98](file://app/identity/services/organisation_slug.py#L40-L98)
- [organisation_member.py:38-334](file://app/identity/models/organisation_member.py#L38-L334)
- [onboarding_routes.py:633-660](file://app/auth/onboarding_routes.py#L633-L660)
- [routes.py:693-717](file://app/identity/routes.py#L693-L717)

**Section sources**
- [organization_registration.py:130-274](file://app/identity/services/organization_registration.py#L130-L274)
- [organisation_slug.py:40-98](file://app/identity/services/organisation_slug.py#L40-L98)
- [organisation_member.py:38-334](file://app/identity/models/organisation_member.py#L38-L334)
- [onboarding_routes.py:633-660](file://app/auth/onboarding_routes.py#L633-L660)
- [routes.py:693-717](file://app/identity/routes.py#L693-L717)

## Performance Considerations
- Slug uniqueness check queries existing slugs matching base pattern; keep legal_name concise to minimize collision scans.
- Effective permissions computation walks role permissions and direct permissions; cache invalidation is provided to avoid repeated expensive queries.
- Operational status recomputation iterates documents and licenses; batch updates should consider this cost.
- Transactional creation groups multiple writes; ensure minimal payload size to reduce lock contention.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Duplicate organization details: IntegrityError handled by service; return user-friendly message.
- Invalid organization type: Validation rejects non-enum values; ensure submitted type matches OrganizationType.
- KYC gate failure: Creator must complete phone/email verification and reach minimum KYC tier before registering.
- Slug collisions: System appends numeric suffixes; verify final slug in UI and logs.
- Role assignment failures: Ensure per-org OrgRole provisioning occurred; assign_org_role resolves org-scoped roles.

**Section sources**
- [organization_registration.py:265-273](file://app/identity/services/organization_registration.py#L265-L273)
- [organisation_slug.py:77-98](file://app/identity/services/organisation_slug.py#L77-L98)
- [test_assign_revoke_org_role.py:115-219](file://tests/test_assign_revoke_org_role.py#L115-L219)

## Conclusion
Organization creation in this system is robust, atomic, and isolated per tenant. The data model clearly separates identity, classification, verification, and lifecycle states. Registration enforces validation and KYC gates, while slug policy ensures stable routing identifiers. RBAC is strictly scoped per organization, preventing cross-tenant leakage. Settings and UI provide flexible customization, and tests validate critical invariants around slug behavior, role provisioning, and activation independence from KYB eligibility.

[No sources needed since this section summarizes without analyzing specific files]