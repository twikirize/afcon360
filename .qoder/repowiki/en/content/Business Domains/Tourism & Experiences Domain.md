# Tourism & Experiences Domain

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/tourism/routes.py)
- [__init__.py](file://app/tourism/__init__.py)
- [tourism_admin.py](file://app/admin/route_modules/tourism_admin.py)
- [tourism_home.html](file://templates/tourism_home.html)
- [tourism_detail.html](file://templates/tourism_detail.html)
- [moderate_listing.html](file://templates/tourism/moderate_listing.html)
- [__init__.py](file://app/__init__.py)
- [organization_types.py](file://app/identity/models/organization_types.py)
- [catalog_data.py](file://app/identity/catalog_data.py)
- [onboarding_routes.py](file://app/auth/onboarding_routes.py)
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
This document describes the Tourism & Experiences domain within the platform, focusing on experience discovery, booking management, provider integration, and moderation workflows. It explains how tourism listings are discovered and displayed, how moderators review content, and how the module integrates with organization types, provider capabilities, and admin tools. Where applicable, it also outlines integration points with accommodation and transport services for complete travel packages.

## Project Structure
The tourism domain is implemented as a Flask blueprint under app/tourism, with public routes, templates, and an admin route module for content management. The blueprint is registered by the application factory and exposes endpoints for browsing, detail views, and moderator actions. Admin operations for attractions, destinations, and content live under the admin route module.

```mermaid
graph TB
A["App Factory<br/>app/__init__.py"] --> B["Tourism Blueprint<br/>app/tourism/__init__.py"]
B --> C["Public Routes<br/>app/tourism/routes.py"]
B --> D["Admin Routes<br/>app/admin/route_modules/tourism_admin.py"]
C --> E["Templates<br/>templates/tourism_home.html"]
C --> F["Templates<br/>templates/tourism_detail.html"]
C --> G["Moderation UI<br/>templates/tourism/moderate_listing.html"]
```

**Diagram sources**
- [__init__.py:1850-1857](file://app/__init__.py#L1850-L1857)
- [__init__.py:1-39](file://app/tourism/__init__.py#L1-L39)
- [routes.py:1-190](file://app/tourism/routes.py#L1-L190)
- [tourism_admin.py:1-479](file://app/admin/route_modules/tourism_admin.py#L1-L479)
- [tourism_home.html:1-74](file://templates/tourism_home.html#L1-L74)
- [tourism_detail.html:1-17](file://templates/tourism_detail.html#L1-L17)
- [moderate_listing.html:48-137](file://templates/tourism/moderate_listing.html#L48-L137)

**Section sources**
- [__init__.py:1850-1857](file://app/__init__.py#L1850-L1857)
- [__init__.py:1-39](file://app/tourism/__init__.py#L1-L39)
- [routes.py:1-190](file://app/tourism/routes.py#L1-L190)
- [tourism_admin.py:1-479](file://app/admin/route_modules/tourism_admin.py#L1-L479)

## Core Components
- Public tourism routes: home listing, detail view, and moderator actions (approve/reject/flag).
- Admin tourism routes: dashboard, attraction CRUD, destination CRUD, content approval/rejection, analytics, settings.
- Templates: tourism home pane and full page, detail page, and moderator listing review UI.
- Provider capability and organization type metadata that contextualize tourism offerings alongside other modules.

Key responsibilities:
- Discovery: render published listings and link to details.
- Moderation: approve, reject, or flag listings; log security events.
- Administration: manage attractions, destinations, and content; surface analytics and settings.

**Section sources**
- [routes.py:16-57](file://app/tourism/routes.py#L16-L57)
- [routes.py:64-189](file://app/tourism/routes.py#L64-L189)
- [tourism_admin.py:30-70](file://app/admin/route_modules/tourism_admin.py#L30-L70)
- [tourism_admin.py:76-210](file://app/admin/route_modules/tourism_admin.py#L76-L210)
- [tourism_admin.py:216-348](file://app/admin/route_modules/tourism_admin.py#L216-L348)
- [tourism_admin.py:354-434](file://app/admin/route_modules/tourism_admin.py#L354-L434)
- [tourism_admin.py:440-478](file://app/admin/route_modules/tourism_admin.py#L440-L478)

## Architecture Overview
The tourism module follows a blueprint-based architecture:
- App factory registers the tourism blueprint and ensures routes are attached.
- Public routes serve listing pages and moderate actions.
- Admin routes provide comprehensive content management for attractions, destinations, and content.
- Templates render user-facing and moderator-facing UIs.
- Organization types and provider capabilities define how tourism fits into the broader ecosystem.

```mermaid
sequenceDiagram
participant Client as "Browser"
participant Factory as "App Factory"
participant BP as "Tourism Blueprint"
participant Routes as "Public Routes"
participant Admin as "Admin Routes"
participant Templates as "Templates"
Client->>Factory : Start app
Factory->>BP : Register blueprint
BP-->>Factory : Ready
Client->>Routes : GET /tourism/
Routes->>Templates : Render tourism_home.html
Templates-->>Client : Listing page
Client->>Routes : GET /tourism/detail/<slug>
Routes->>Templates : Render tourism_detail.html
Templates-->>Client : Detail page
Client->>Routes : POST /tourism/moderate/* (moderator)
Routes->>Routes : Approve/Reject/Flag
Routes-->>Client : Redirect + flash
Admin->>Admin : Manage attractions/destinations/content
Admin-->>Client : Admin pages
```

**Diagram sources**
- [__init__.py:1850-1857](file://app/__init__.py#L1850-L1857)
- [routes.py:16-57](file://app/tourism/routes.py#L16-L57)
- [routes.py:64-189](file://app/tourism/routes.py#L64-L189)
- [tourism_admin.py:30-70](file://app/admin/route_modules/tourism_admin.py#L30-L70)
- [tourism_home.html:1-74](file://templates/tourism_home.html#L1-L74)
- [tourism_detail.html:1-17](file://templates/tourism_detail.html#L1-L17)

## Detailed Component Analysis

### Public Routes
- Home listing: tracks page view analytics, queries published listings, and renders the home template.
- Detail view: logs access via forensic audit, computes KYC tier, and renders the detail template.
- Moderator routes: list all listings, show single listing for review, approve/reject/flag with validation and audit logging.

```mermaid
flowchart TD
Start(["Request /tourism/"]) --> Track["Track page view"]
Track --> Query["Query published listings"]
Query --> RenderHome["Render tourism_home.html"]
RenderHome --> End(["Response"])
StartDetail(["Request /tourism/detail/<slug>"]) --> Audit["Log attempt"]
Audit --> KYC["Compute KYC tier"]
KYC --> RenderDetail["Render tourism_detail.html"]
RenderDetail --> EndDetail(["Response"])
StartMod(["Request /tourism/moderate*"]) --> ModList["Load listings"]
ModList --> Action{"Action?"}
Action --> |Approve| Approve["Set status=published, set published_at"]
Action --> |Reject| Reject["Set status=rejected, reason"]
Action --> |Flag| Flag["Create flag with priority"]
Approve --> Redirect["Redirect back"]
Reject --> Redirect
Flag --> Redirect
Redirect --> EndMod(["Response"])
```

**Diagram sources**
- [routes.py:16-57](file://app/tourism/routes.py#L16-L57)
- [routes.py:64-189](file://app/tourism/routes.py#L64-L189)

**Section sources**
- [routes.py:16-57](file://app/tourism/routes.py#L16-L57)
- [routes.py:64-189](file://app/tourism/routes.py#L64-L189)

### Admin Tourism Module
- Dashboard: aggregates statistics, recent attractions, and pending content.
- Attractions: list, create, edit, delete with pagination and filters.
- Destinations: list, create, edit, delete with pagination and filters.
- Content: list, approve, reject with reasons.
- Analytics and Settings: display analytics data and settings page.

```mermaid
classDiagram
class TourismService {
+get_admin_dashboard_data()
+create_attraction(data)
+update_attraction(id, data)
+delete_attraction(id)
+create_destination(data)
+update_destination(id, data)
+delete_destination(id)
+approve_content(id, approved_by)
+reject_content(id, reason, rejected_by)
+get_analytics_data()
}
class Attraction {
+id
+name
+description
+category
+location
+latitude
+longitude
+opening_hours
+entry_fee
+contact_info
+status
+created_at
}
class Destination {
+id
+name
+description
+region
+country
+latitude
+longitude
+climate
+best_time_to_visit
+status
+created_at
}
class TourismContent {
+id
+title
+content_type
+status
+created_at
}
TourismService --> Attraction : "manages"
TourismService --> Destination : "manages"
TourismService --> TourismContent : "approves/rejects"
```

**Diagram sources**
- [tourism_admin.py:30-70](file://app/admin/route_modules/tourism_admin.py#L30-L70)
- [tourism_admin.py:76-210](file://app/admin/route_modules/tourism_admin.py#L76-L210)
- [tourism_admin.py:216-348](file://app/admin/route_modules/tourism_admin.py#L216-L348)
- [tourism_admin.py:354-434](file://app/admin/route_modules/tourism_admin.py#L354-L434)
- [tourism_admin.py:440-478](file://app/admin/route_modules/tourism_admin.py#L440-L478)

**Section sources**
- [tourism_admin.py:30-70](file://app/admin/route_modules/tourism_admin.py#L30-L70)
- [tourism_admin.py:76-210](file://app/admin/route_modules/tourism_admin.py#L76-L210)
- [tourism_admin.py:216-348](file://app/admin/route_modules/tourism_admin.py#L216-L348)
- [tourism_admin.py:354-434](file://app/admin/route_modules/tourism_admin.py#L354-L434)
- [tourism_admin.py:440-478](file://app/admin/route_modules/tourism_admin.py#L440-L478)

### Templates and User Experience
- Home page supports both pane mode (embedded in dashboards) and full-page mode, showing cards with image, name, city, and price when available.
- Detail page renders a simple placeholder for slug-based details.
- Moderate listing UI provides approve, reject, and flag actions with forms and breadcrumbs.

```mermaid
flowchart TD
HomePane["tourism_home.html (pane)"] --> Cards["Cards grid"]
Cards --> Link["Link to detail"]
FullPage["tourism_home.html (full)"] --> List["Listing rows"]
Detail["tourism_detail.html"] --> Placeholder["Slug detail placeholder"]
Moderate["moderate_listing.html"] --> Actions["Approve/Reject/Flag"]
```

**Diagram sources**
- [tourism_home.html:1-74](file://templates/tourism_home.html#L1-L74)
- [tourism_detail.html:1-17](file://templates/tourism_detail.html#L1-L17)
- [moderate_listing.html:48-137](file://templates/tourism/moderate_listing.html#L48-L137)

**Section sources**
- [tourism_home.html:1-74](file://templates/tourism_home.html#L1-L74)
- [tourism_detail.html:1-17](file://templates/tourism_detail.html#L1-L17)
- [moderate_listing.html:48-137](file://templates/tourism/moderate_listing.html#L48-L137)

### Provider Integration Patterns
- Provider capability codes include “tourism” for offering tours, activities, and local experiences.
- Organization types such as tour operator and travel agency have capabilities that integrate with events, transport, and accommodation, enabling end-to-end travel packages.
- Escrow service configuration includes tourism as a supported module for payment holding until delivery.

```mermaid
graph LR
Cap["Provider Capability 'tourism'"] --> OrgTypes["Organization Types<br/>tour_operator, travel_agency"]
OrgTypes --> Integrations["Integrates with Events, Transport, Accommodation"]
Integrations --> Packages["Complete Travel Packages"]
Escrow["Escrow Services"] --> Tourism["Tourism Module"]
```

**Diagram sources**
- [onboarding_routes.py:474-514](file://app/auth/onboarding_routes.py#L474-L514)
- [organization_types.py:473-515](file://app/identity/models/organization_types.py#L473-L515)
- [catalog_data.py:95-142](file://app/identity/catalog_data.py#L95-L142)

**Section sources**
- [onboarding_routes.py:474-514](file://app/auth/onboarding_routes.py#L474-L514)
- [organization_types.py:473-515](file://app/identity/models/organization_types.py#L473-L515)
- [catalog_data.py:95-142](file://app/identity/catalog_data.py#L95-L142)

## Dependency Analysis
- App factory registers the tourism blueprint and logs registration success/failure.
- Tourism blueprint registers itself with the moderator system for listing review flows.
- Public routes depend on models (TourismListing), analytics, KYC compliance, and audit services.
- Admin routes depend on models (Attraction, Destination, TourismContent) and a shared TourismService.

```mermaid
graph TB
Factory["app/__init__.py"] --> BP["app/tourism/__init__.py"]
BP --> Routes["app/tourism/routes.py"]
BP --> Admin["app/admin/route_modules/tourism_admin.py"]
Routes --> Models["TourismListing (models)"]
Routes --> Audit["ForensicAuditService"]
Routes --> KYC["calculate_kyc_tier"]
Admin --> Service["TourismService"]
Admin --> Models2["Attraction/Destination/TourismContent"]
```

**Diagram sources**
- [__init__.py:1850-1857](file://app/__init__.py#L1850-L1857)
- [__init__.py:1-39](file://app/tourism/__init__.py#L1-L39)
- [routes.py:1-190](file://app/tourism/routes.py#L1-L190)
- [tourism_admin.py:1-479](file://app/admin/route_modules/tourism_admin.py#L1-L479)

**Section sources**
- [__init__.py:1850-1857](file://app/__init__.py#L1850-L1857)
- [__init__.py:1-39](file://app/tourism/__init__.py#L1-L39)
- [routes.py:1-190](file://app/tourism/routes.py#L1-L190)
- [tourism_admin.py:1-479](file://app/admin/route_modules/tourism_admin.py#L1-L479)

## Performance Considerations
- Listing queries limit results and order by creation time to keep home pages responsive.
- Admin lists use pagination to avoid large result sets.
- Analytics tracking is wrapped in try/except to prevent failures from impacting rendering.
- Error handling in admin routes logs exceptions and redirects to safe fallbacks.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- If tourism module fails to register, check app factory registration and blueprint imports.
- For missing listings on home, verify model availability and query filters for published status.
- For moderation actions failing, ensure required fields (reason) are provided and flags are created correctly.
- Admin pages should log errors and redirect to dashboard; inspect logs for stack traces.

**Section sources**
- [routes.py:24-35](file://app/tourism/routes.py#L24-L35)
- [routes.py:106-189](file://app/tourism/routes.py#L106-L189)
- [tourism_admin.py:67-70](file://app/admin/route_modules/tourism_admin.py#L67-L70)
- [tourism_admin.py:106-109](file://app/admin/route_modules/tourism_admin.py#L106-L109)
- [tourism_admin.py:246-249](file://app/admin/route_modules/tourism_admin.py#L246-L249)
- [tourism_admin.py:384-387](file://app/admin/route_modules/tourism_admin.py#L384-L387)
- [tourism_admin.py:455-458](file://app/admin/route_modules/tourism_admin.py#L455-L458)
- [tourism_admin.py:468-478](file://app/admin/route_modules/tourism_admin.py#L468-L478)

## Conclusion
The Tourism & Experiences domain provides a solid foundation for discovering and managing tourism content, with clear separation between public browsing, moderation, and administration. Provider capabilities and organization types enable integration with events, transport, and accommodation to build complete travel packages. While booking workflows and advanced search are not fully implemented in the current codebase, the existing structure supports extension for availability checks, reservation management, and richer catalog filtering. Moderation and admin tools ensure quality control and operational oversight.

[No sources needed since this section summarizes without analyzing specific files]