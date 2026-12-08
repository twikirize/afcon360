# Tourism Domain

<cite>
**Referenced Files in This Document**
- [app/tourism/__init__.py](file://app/tourism/__init__.py)
- [app/tourism/routes.py](file://app/tourism/routes.py)
- [templates/tourism_home.html](file://templates/tourism_home.html)
- [templates/tourism_detail.html](file://templates/tourism_detail.html)
- [templates/tourism/moderate.html](file://templates/tourism/moderate.html)
- [templates/tourism/moderate_listing.html](file://templates/tourism/moderate_listing.html)
- [app/auth/onboarding_routes.py](file://app/auth/onboarding_routes.py)
- [app/admin/moderator/registry.py](file://app/admin/moderator/registry.py)
- [app/admin/moderator/routes.py](file://app/admin/moderator/routes.py)
- [app/identity/routes.py](file://app/identity/routes.py)
- [app/user/routes.py](file://app/user/routes.py)
- [implement.md](file://implement.md)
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
10. [Appendices](#appendices)

## Introduction
This document explains the Tourism domain as a foundation for experience discovery, provider integration, and tourism service coordination. The current implementation provides:
- A tourism blueprint with public listing views and moderator workflows
- Integration points into moderation, identity, and user dashboards
- Capability declarations for tourism providers during onboarding
- Templates for home, detail, and moderation interfaces

The domain is intentionally independent from core domains such as Accommodation, Transport, and Events. It coordinates experiences without owning their resources. Future phases will add full provider onboarding, experience catalog structure, search, recommendations, booking coordination, payment integration, and review systems.

## Project Structure
The Tourism module is organized as a Flask blueprint under app/tourism with routes and templates. It registers itself with the moderator system and exposes endpoints for browsing and moderation.

```mermaid
graph TB
subgraph "Tourism Module"
BP["Blueprint 'tourism'"]
RT["Routes"]
TPL_HOME["Template: tourism_home.html"]
TPL_DETAIL["Template: tourism_detail.html"]
TPL_MODERATE["Template: tourism/moderate.html"]
TPL_MODERATE_LISTING["Template: tourism/moderate_listing.html"]
end
subgraph "Cross-Domain Integrations"
MOD_REG["Moderator Registry"]
MOD_ROUTES["Moderator Routes"]
ID_ROUTES["Identity Routes"]
USER_ROUTES["User Dashboard Routes"]
ONBOARD["Provider Onboarding Capabilities"]
end
BP --> RT
RT --> TPL_HOME
RT --> TPL_DETAIL
RT --> TPL_MODERATE
RT --> TPL_MODERATE_LISTING
BP --> MOD_REG
MOD_REG --> MOD_ROUTES
RT --> MOD_ROUTES
RT --> ID_ROUTES
RT --> USER_ROUTES
ONBOARD --> BP
```

**Diagram sources**
- [app/tourism/__init__.py:1-39](file://app/tourism/__init__.py#L1-L39)
- [app/tourism/routes.py:1-190](file://app/tourism/routes.py#L1-L190)
- [templates/tourism_home.html:1-74](file://templates/tourism_home.html#L1-L74)
- [templates/tourism_detail.html:1-17](file://templates/tourism_detail.html#L1-L17)
- [templates/tourism/moderate.html:1-117](file://templates/tourism/moderate.html#L1-L117)
- [templates/tourism/moderate_listing.html:1-174](file://templates/tourism/moderate_listing.html#L1-L174)
- [app/admin/moderator/registry.py:103-103](file://app/admin/moderator/registry.py#L103-L103)
- [app/admin/moderator/routes.py:149-150](file://app/admin/moderator/routes.py#L149-L150)
- [app/identity/routes.py:1173-1176](file://app/identity/routes.py#L1173-L1176)
- [app/user/routes.py:401-404](file://app/user/routes.py#L401-L404)
- [app/auth/onboarding_routes.py:474-507](file://app/auth/onboarding_routes.py#L474-L507)

**Section sources**
- [app/tourism/__init__.py:1-39](file://app/tourism/__init__.py#L1-L39)
- [app/tourism/routes.py:1-190](file://app/tourism/routes.py#L1-L190)
- [templates/tourism_home.html:1-74](file://templates/tourism_home.html#L1-L74)
- [templates/tourism_detail.html:1-17](file://templates/tourism_detail.html#L1-L17)
- [templates/tourism/moderate.html:1-117](file://templates/tourism/moderate.html#L1-L117)
- [templates/tourism/moderate_listing.html:1-174](file://templates/tourism/moderate_listing.html#L1-L174)
- [app/admin/moderator/registry.py:103-103](file://app/admin/moderator/registry.py#L103-L103)
- [app/admin/moderator/routes.py:149-150](file://app/admin/moderator/routes.py#L149-L150)
- [app/identity/routes.py:1173-1176](file://app/identity/routes.py#L1173-L1176)
- [app/user/routes.py:401-404](file://app/user/routes.py#L401-L404)
- [app/auth/onboarding_routes.py:474-507](file://app/auth/onboarding_routes.py#L474-L507)

## Core Components
- Tourism Blueprint: Declares the /tourism URL prefix and integrates with the moderator registry to expose “Tourism Attraction” moderation.
- Public Routes: Home page lists published listings; detail route logs access and renders details.
- Moderator Routes: List all non-deleted listings, view individual listings, approve/reject/flag items, and create flags via admin services.
- Templates: Home and detail pages render listings and basic details; moderation templates provide queue and single-item review UIs.
- Cross-Domain Hooks: Identity and user dashboard routes query TourismListing to show operator-owned or published listings.

Key responsibilities:
- Provide a lightweight discovery surface for tourism experiences
- Enforce moderation workflow through moderator-only endpoints
- Integrate with existing audit, KYC, and analytics utilities
- Declare tourism capability in provider onboarding metadata

**Section sources**
- [app/tourism/__init__.py:1-39](file://app/tourism/__init__.py#L1-L39)
- [app/tourism/routes.py:1-190](file://app/tourism/routes.py#L1-L190)
- [templates/tourism_home.html:1-74](file://templates/tourism_home.html#L1-L74)
- [templates/tourism_detail.html:1-17](file://templates/tourism_detail.html#L1-L17)
- [templates/tourism/moderate.html:1-117](file://templates/tourism/moderate.html#L1-L117)
- [templates/tourism/moderate_listing.html:1-174](file://templates/tourism/moderate_listing.html#L1-L174)
- [app/admin/moderator/registry.py:103-103](file://app/admin/moderator/registry.py#L103-L103)
- [app/admin/moderator/routes.py:149-150](file://app/admin/moderator/routes.py#L149-L150)
- [app/identity/routes.py:1173-1176](file://app/identity/routes.py#L1173-L1176)
- [app/user/routes.py:401-404](file://app/user/routes.py#L401-L404)
- [app/auth/onboarding_routes.py:474-507](file://app/auth/onboarding_routes.py#L474-L507)

## Architecture Overview
The Tourism domain follows the platform’s principle that each domain owns its data and coordinates cross-domain flows without duplicating ownership. Currently, Tourism exposes discovery and moderation while relying on shared services (audit, KYC, analytics). Provider participation is declared via capability metadata, but resource ownership remains unowned until the domain is fully shipped.

```mermaid
graph TB
Client["Client Browser"]
TourismBP["Tourism Blueprint"]
TourismRT["Tourism Routes"]
Moderation["Moderator System"]
Audit["Audit & Forensic Audit"]
Analytics["Analytics Service"]
KYC["KYC Tier Calculation"]
Identity["Identity Routes"]
UserDash["User Dashboard Routes"]
Onboard["Provider Onboarding"]
Client --> TourismBP
TourismBP --> TourismRT
TourismRT --> Moderation
TourismRT --> Audit
TourismRT --> Analytics
TourismRT --> KYC
TourismRT --> Identity
TourismRT --> UserDash
Onboard --> TourismBP
```

**Diagram sources**
- [app/tourism/routes.py:1-190](file://app/tourism/routes.py#L1-L190)
- [app/admin/moderator/registry.py:103-103](file://app/admin/moderator/registry.py#L103-L103)
- [app/identity/routes.py:1173-1176](file://app/identity/routes.py#L1173-L1176)
- [app/user/routes.py:401-404](file://app/user/routes.py#L401-L404)
- [app/auth/onboarding_routes.py:474-507](file://app/auth/onboarding_routes.py#L474-L507)

## Detailed Component Analysis

### Tourism Blueprint and Registration
- Declares the tourism blueprint with URL prefix and template folder
- Registers the tourism_listing module with the moderator registry so moderators can review tourism attractions
- Avoids importing routes at module load to prevent circular imports

```mermaid
flowchart TD
Start(["App Startup"]) --> RegisterBP["Register tourism blueprint"]
RegisterBP --> ModReg["Register tourism module with moderator registry"]
ModReg --> Ready(["Blueprint ready for route registration"])
```

**Diagram sources**
- [app/tourism/__init__.py:1-39](file://app/tourism/__init__.py#L1-L39)

**Section sources**
- [app/tourism/__init__.py:1-39](file://app/tourism/__init__.py#L1-L39)

### Public Listing and Detail Views
- Home endpoint tracks page views via analytics and loads published listings
- Detail endpoint logs forensic audit events, computes KYC tier, and renders detail template
- Templates display listing cards and basic fields like name, city, price

```mermaid
sequenceDiagram
participant U as "User"
participant R as "Tourism Routes"
participant A as "AnalyticsService"
participant M as "TourismListing Model"
participant T as "Templates"
U->>R : GET /tourism/
R->>A : track_page_view("tourism")
R->>M : Query published listings
M-->>R : Listings
R->>T : Render tourism_home.html
T-->>U : Home page
U->>R : GET /tourism/detail/<slug>
R->>R : Log forensic audit
R->>R : Calculate KYC tier
R->>T : Render tourism_detail.html
T-->>U : Detail page
```

**Diagram sources**
- [app/tourism/routes.py:16-57](file://app/tourism/routes.py#L16-L57)
- [templates/tourism_home.html:1-74](file://templates/tourism_home.html#L1-L74)
- [templates/tourism_detail.html:1-17](file://templates/tourism_detail.html#L1-L17)

**Section sources**
- [app/tourism/routes.py:16-57](file://app/tourism/routes.py#L16-L57)
- [templates/tourism_home.html:1-74](file://templates/tourism_home.html#L1-L74)
- [templates/tourism_detail.html:1-17](file://templates/tourism_detail.html#L1-L17)

### Moderator Workflow
- Moderate list shows all non-deleted listings ordered by creation time
- Moderate listing shows detailed fields and action buttons
- Approve sets status to published and records timestamp
- Reject requires a reason and sets status to rejected
- Flag creates a flag via admin services with priority

```mermaid
flowchart TD
Start(["Moderator Action"]) --> Load["Load listing by id"]
Load --> Action{"Action?"}
Action --> |Approve| Publish["Set status='published'<br/>Set published_at"]
Action --> |Reject| RequireReason{"Reason provided?"}
RequireReason --> |No| FlashWarn["Flash warning"]
RequireReason --> |Yes| SetRejected["Set status='rejected'<br/>Store rejection_reason"]
Action --> |Flag| CreateFlag["Create flag with reason and priority"]
Publish --> Redirect["Redirect to moderate list"]
SetRejected --> Redirect
CreateFlag --> Redirect
FlashWarn --> Redirect
```

**Diagram sources**
- [app/tourism/routes.py:64-190](file://app/tourism/routes.py#L64-L190)
- [templates/tourism/moderate.html:1-117](file://templates/tourism/moderate.html#L1-L117)
- [templates/tourism/moderate_listing.html:1-174](file://templates/tourism/moderate_listing.html#L1-L174)

**Section sources**
- [app/tourism/routes.py:64-190](file://app/tourism/routes.py#L64-L190)
- [templates/tourism/moderate.html:1-117](file://templates/tourism/moderate.html#L1-L117)
- [templates/tourism/moderate_listing.html:1-174](file://templates/tourism/moderate_listing.html#L1-L174)

### Provider Onboarding and Capability Management
- Provider capability labels include tourism alongside accommodation, transport, events, and venue
- Capability metadata provides description and icon for tourism
- Adding a capability code automatically surfaces it in onboarding picker

```mermaid
classDiagram
class ProviderCapabilityCode {
+accommodation
+transport
+events
+tourism
+venue
}
class CapabilityMetadata {
+description
+icon
}
class OnboardingPicker {
+capability_options()
}
ProviderCapabilityCode --> CapabilityMetadata : "metadata mapping"
OnboardingPicker --> ProviderCapabilityCode : "uses enum values"
```

**Diagram sources**
- [app/auth/onboarding_routes.py:474-507](file://app/auth/onboarding_routes.py#L474-L507)

**Section sources**
- [app/auth/onboarding_routes.py:474-507](file://app/auth/onboarding_routes.py#L474-L507)

### Cross-Domain Integration Points
- Identity routes query TourismListing by operator_id to show organization-owned listings
- User dashboard routes fetch published listings for display
- Moderator routes count pending tourism listings for dashboard stats

```mermaid
graph LR
Identity["Identity Routes"] --> TL["TourismListing"]
UserDash["User Dashboard Routes"] --> TL
ModStats["Moderator Routes Stats"] --> TL
```

**Diagram sources**
- [app/identity/routes.py:1173-1176](file://app/identity/routes.py#L1173-L1176)
- [app/user/routes.py:401-404](file://app/user/routes.py#L401-L404)
- [app/admin/moderator/routes.py:149-150](file://app/admin/moderator/routes.py#L149-L150)

**Section sources**
- [app/identity/routes.py:1173-1176](file://app/identity/routes.py#L1173-L1176)
- [app/user/routes.py:401-404](file://app/user/routes.py#L401-L404)
- [app/admin/moderator/routes.py:149-150](file://app/admin/moderator/routes.py#L149-L150)

## Dependency Analysis
Tourism depends on shared services and other modules:
- Audit and forensic audit for logging access and security events
- KYC tier calculation for paid feature gating
- Analytics service for lightweight page view tracking
- Admin services for creating flags
- Moderator registry for listing moderation entry points
- Identity and user dashboard routes for cross-module listing queries

```mermaid
graph TB
TourismRT["Tourism Routes"] --> Audit["ForensicAuditService"]
TourismRT --> KYC["calculate_kyc_tier"]
TourismRT --> Analytics["AnalyticsService"]
TourismRT --> AdminSvc["create_flag"]
TourismBP["Tourism Blueprint"] --> ModReg["register_module"]
TourismRT --> Identity["Identity Routes"]
TourismRT --> UserDash["User Dashboard Routes"]
```

**Diagram sources**
- [app/tourism/routes.py:1-190](file://app/tourism/routes.py#L1-L190)
- [app/tourism/__init__.py:1-39](file://app/tourism/__init__.py#L1-L39)
- [app/identity/routes.py:1173-1176](file://app/identity/routes.py#L1173-L1176)
- [app/user/routes.py:401-404](file://app/user/routes.py#L401-L404)

**Section sources**
- [app/tourism/routes.py:1-190](file://app/tourism/routes.py#L1-L190)
- [app/tourism/__init__.py:1-39](file://app/tourism/__init__.py#L1-L39)
- [app/identity/routes.py:1173-1176](file://app/identity/routes.py#L1173-L1176)
- [app/user/routes.py:401-404](file://app/user/routes.py#L401-L404)

## Performance Considerations
- Home page uses a limited query (top 8 recent published listings) to keep rendering fast
- Detail page performs minimal work beyond audit logging and KYC calculation
- Moderator list queries all non-deleted listings; consider pagination for large catalogs
- Analytics tracking is wrapped in try/except to avoid blocking requests

Recommendations:
- Add pagination for moderator and home listings
- Index frequently filtered fields (status, created_at, is_deleted)
- Cache published listings for home and dashboard where appropriate
- Defer KYC calculations behind feature gates if needed

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Import errors when models are not available: routes guard against ImportError and flash messages redirect to moderation list
- Missing rejection reason: reject action validates required reason and flashes a warning
- Flag creation failures: admin service returns ok and message; handle failure flash appropriately
- Module disabled: require_module_enabled decorator ensures tourism endpoints respect module toggles

Operational checks:
- Verify tourism module is enabled in configuration
- Ensure moderator roles have access to moderation endpoints
- Confirm database tables exist for TourismListing before enabling features

**Section sources**
- [app/tourism/routes.py:112-190](file://app/tourism/routes.py#L112-L190)
- [app/tourism/routes.py:14-18](file://app/tourism/routes.py#L14-L18)

## Conclusion
The Tourism domain currently provides a solid foundation for experience discovery and moderation while remaining independent from core domains. It integrates with audit, KYC, analytics, and moderator systems, and declares provider capabilities for future expansion. Planned architecture should focus on:
- Full provider onboarding with capability enforcement
- Experience catalog schema and search indexing
- Recommendation engines based on user context and preferences
- Booking coordination with Accommodation and Transport
- Payment integration and escrow handling
- Review and rating systems
- Quality assurance workflows and moderation automation

Extending the foundation should preserve domain boundaries: Tourism coordinates experiences and does not own Accommodation or Transport resources. Use existing services and authorization patterns to maintain consistency across the platform.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Current Implementation Status
- Blueprint and routes: implemented
- Public home and detail views: implemented
- Moderator queue and single-item review: implemented
- Capability declaration for tourism: implemented
- Cross-domain hooks: partial (identity and user dashboard queries)

### Planned Architecture
- Provider onboarding flow with eligibility checks
- Experience catalog with categories, locations, pricing, and media
- Search API with filters and geospatial queries
- Recommendation pipeline using user behavior and context
- Booking orchestration coordinating Accommodation and Transport
- Payment processing with wallet and escrow
- Review system with moderation and trust signals

### Guidance for Extension
- Keep Tourism as coordinator; do not duplicate resource ownership
- Reuse existing domain models, services, authorization, notifications, and booking ownership
- Add only the missing integration layer between Tourism and other domains
- Maintain each domain as authoritative over its own data

**Section sources**
- [implement.md:1279-1335](file://implement.md#L1279-L1335)
- [STAGE_4A_UNIVERSAL_PROVIDER_ARCHITECTURE_DECISION_REPORT.md:280-309](file://STAGE_4A_UNIVERSAL_PROVIDER_ARCHITECTURE_DECISION_REPORT.md#L280-L309)