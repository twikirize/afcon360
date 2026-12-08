# Property Verification API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [property.py](file://app/accommodation/models/property.py)
- [verification_engine.py](file://app/accommodation/services/verification_engine.py)
- [trust_service.py](file://app/accommodation/services/trust_service.py)
- [services.py](file://app/notifications/services.py)
- [verification.html](file://templates/accommodation/admin/verification.html)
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
This document provides detailed API documentation for property verification endpoints used to review, approve, and reject pending accommodation listings. It covers the admin verification queue, status filtering, pagination, authentication and authorization requirements, the verification status model, approval and rejection workflows, integration with property lifecycle management, audit fields, reason codes, and notification delivery to property owners.

## Project Structure
Property verification is implemented within the accommodation module:
- Routes expose the verification queue and decision endpoints.
- The Property model defines verification-related columns and constraints.
- An automated verification engine evaluates trust and readiness scores and can auto-approve eligible properties.
- Notification services deliver owner-facing messages on approval or rejection.
- A template renders the admin verification UI and drives client-side actions.

```mermaid
graph TB
Client["Admin / Owner / Moderator"] --> Routes["Accommodation Routes<br/>Verification Endpoints"]
Routes --> Model["Property Model<br/>Status + Verification Fields"]
Routes --> Engine["AutomatedVerificationEngine"]
Engine --> Trust["PropertyTrustService"]
Routes --> Notify["NotificationService<br/>Owner Notifications"]
UI["Admin Verification Template"] --> Routes
```

**Diagram sources**
- [routes.py:712-806](file://app/accommodation/routes.py#L712-L806)
- [property.py:61-80](file://app/accommodation/models/property.py#L61-L80)
- [property.py:248-288](file://app/accommodation/models/property.py#L248-L288)
- [verification_engine.py:10-39](file://app/accommodation/services/verification_engine.py#L10-L39)
- [trust_service.py:27-58](file://app/accommodation/services/trust_service.py#L27-L58)
- [services.py:1500-1531](file://app/notifications/services.py#L1500-L1531)
- [verification.html:121-299](file://templates/accommodation/admin/verification.html#L121-L299)

**Section sources**
- [routes.py:712-806](file://app/accommodation/routes.py#L712-L806)
- [property.py:61-80](file://app/accommodation/models/property.py#L61-L80)
- [property.py:248-288](file://app/accommodation/models/property.py#L248-L288)
- [verification_engine.py:10-39](file://app/accommodation/services/verification_engine.py#L10-L39)
- [trust_service.py:27-58](file://app/accommodation/services/trust_service.py#L27-L58)
- [services.py:1500-1531](file://app/notifications/services.py#L1500-L1531)
- [verification.html:121-299](file://templates/accommodation/admin/verification.html#L121-L299)

## Core Components
- Admin verification queue endpoint lists pending, verified, and rejected properties with pagination and counts.
- Approve endpoint transitions a property to active and sets verification to verified.
- Reject endpoint suspends the property, marks it as rejected, and stores the rejection reason.
- Automated verification engine computes trust and readiness scores and may auto-approve properties meeting thresholds.
- Notification service sends high-priority messages to property owners upon approval or rejection.

Key responsibilities:
- Route handlers enforce login and role-based access.
- Property model enforces valid statuses and verification states via check constraints.
- Notification service integrates with email, in-app, and push channels where applicable.

**Section sources**
- [routes.py:712-806](file://app/accommodation/routes.py#L712-L806)
- [property.py:61-80](file://app/accommodation/models/property.py#L61-L80)
- [property.py:248-288](file://app/accommodation/models/property.py#L248-L288)
- [verification_engine.py:10-39](file://app/accommodation/services/verification_engine.py#L10-L39)
- [services.py:1500-1531](file://app/notifications/services.py#L1500-L1531)

## Architecture Overview
The verification workflow spans route handlers, the property data model, an automated evaluation engine, and the notification subsystem.

```mermaid
sequenceDiagram
participant Admin as "Admin/Owner/Moderator"
participant Routes as "Accommodation Routes"
participant DB as "Property Model"
participant Engine as "AutomatedVerificationEngine"
participant Notify as "NotificationService"
Admin->>Routes : GET /accommodation/admin/verification?status=pending_review&page=1
Routes->>DB : Query filtered by status/visibility/verification
DB-->>Routes : Paginated results + counts
Routes-->>Admin : Rendered verification page
Admin->>Routes : POST /accommodation/admin/verification/{id}/approve
Routes->>DB : Update status=active, is_verified=true, verification_status=verified
DB-->>Routes : Commit success
Routes->>Notify : notify_property_approved(property)
Notify-->>Admin : Email/in_app/push notification
Admin->>Routes : POST /accommodation/admin/verification/{id}/reject
Routes->>DB : Update status=suspended, verification_status=rejected, notes=reason
DB-->>Routes : Commit success
Routes->>Notify : notify_property_rejected(property, reason)
Notify-->>Admin : Email/in_app notification
```

**Diagram sources**
- [routes.py:712-806](file://app/accommodation/routes.py#L712-L806)
- [property.py:248-288](file://app/accommodation/models/property.py#L248-L288)
- [services.py:1500-1531](file://app/notifications/services.py#L1500-L1531)

## Detailed Component Analysis

### Admin Verification Queue
- Endpoint: GET /accommodation/admin/verification
- Authentication: Login required
- Authorization: Roles admin, owner, accommodation_admin, moderator
- Query parameters:
  - status: pending_review, verified, rejected
  - page: integer (default 1)
- Behavior:
  - Filters properties by is_deleted=false and selected status filter.
  - Returns paginated list ordered by created_at ascending.
  - Provides counts for each status category.
  - Renders admin verification template with filter pills and action buttons.

Pagination support:
- Uses Flask paginate with per_page=20.

Status filtering options:
- pending_review: filters by Property.status == "pending_review".
- verified: filters by Property.is_verified == True.
- rejected: filters by Property.verification_status == "rejected".

UI integration:
- Template includes count pills and links to filter by status.
- Action buttons trigger approve/reject forms for pending_review items.

**Section sources**
- [routes.py:712-759](file://app/accommodation/routes.py#L712-L759)
- [verification.html:136-214](file://templates/accommodation/admin/verification.html#L136-L214)

### Approve Property Listing
- Endpoint: POST /accommodation/admin/verification/{property_id}/approve
- Authentication: Login required
- Authorization: Roles admin, owner, accommodation_admin, moderator
- Behavior:
  - Sets property status to "active", is_verified = True, is_active = True.
  - Sets verification_status = "verified", records verified_at and verified_by.
  - Commits transaction; on failure, rolls back and logs error.
  - Redirects back to verification queue with success flash message.

Integration points:
- Approval updates property lifecycle state to allow bookings.
- Approval triggers owner notification via notification service.

**Section sources**
- [routes.py:762-783](file://app/accommodation/routes.py#L762-L783)
- [property.py:248-288](file://app/accommodation/models/property.py#L248-L288)
- [services.py:1500-1506](file://app/notifications/services.py#L1500-L1506)

### Reject Property Listing
- Endpoint: POST /accommodation/admin/verification/{property_id}/reject
- Authentication: Login required
- Authorization: Roles admin, owner, accommodation_admin, moderator
- Request body:
  - reason: string (optional; defaults to "No reason provided.")
- Behavior:
  - Sets property status to "suspended", is_active = False.
  - Sets verification_status = "rejected", stores reason in verification_notes.
  - Commits transaction; on failure, rolls back and logs error.
  - Redirects back to verification queue with warning flash message.

Compliance and audit:
- Rejection reason is persisted in verification_notes for auditability.
- Suspended state prevents booking and public visibility.

**Section sources**
- [routes.py:786-806](file://app/accommodation/routes.py#L786-L806)
- [property.py:248-288](file://app/accommodation/models/property.py#L248-L288)
- [services.py:1510-1519](file://app/notifications/services.py#L1510-L1519)

### Automated Verification Engine
- Purpose: Evaluate trust score and readiness, update property scores, and determine eligibility for auto-approval.
- Inputs: Property instance.
- Outputs:
  - trust_score, trust_breakdown
  - can_book, readiness_score, readiness_failures
  - auto_approved flag
- Auto-approval logic:
  - If trust_score >= 80.0 and can_book and property.status in ["draft", "submitted", "pending_review"], then set status to "active", is_verified = True, verification_status = "verified".

Integration:
- Uses PropertyTrustService.compute_trust_score for identity and property signals.
- Uses AccommodationReadinessService.check_readiness for booking readiness.

Complexity considerations:
- Trust computation aggregates multiple signals; readiness checks enumerate failures.
- Auto-approval is conditional and only applies to specific initial statuses.

**Section sources**
- [verification_engine.py:10-39](file://app/accommodation/services/verification_engine.py#L10-L39)
- [trust_service.py:27-58](file://app/accommodation/services/trust_service.py#L27-L58)

### Verification Status Model
- Property status values include draft, submitted, under_review, approved, needs_information, active, published, suspended, archived, pending_review.
- Verification status values include unverified, pending, verified, rejected.
- Check constraints enforce valid values for status, visibility, and verification_status.
- Audit fields:
  - verified_at: timestamp when verified.
  - verified_by: user id who verified.
  - verification_notes: text notes including rejection reasons.
  - moderation_notes: internal moderation notes.

Lifecycle implications:
- can_be_booked requires status in ["active", "published"], is_verified = True, is_active = True, not deleted.
- is_publicly_viewable further requires is_publicly_visible and at least one active room type.

**Section sources**
- [property.py:61-80](file://app/accommodation/models/property.py#L61-L80)
- [property.py:121-136](file://app/accommodation/models/property.py#L121-L136)
- [property.py:248-288](file://app/accommodation/models/property.py#L248-L288)
- [property.py:500-516](file://app/accommodation/models/property.py#L500-L516)

### Notification System Integration
- On approval:
  - Sends high-priority notification to owner via email, in_app, and push with link to property detail.
- On rejection:
  - Sends high-priority notification to owner via email and in_app with link to host listings.
- On suspension:
  - Sends high-priority notification to owner via email and in_app with optional reason.

Channels and priority:
- Approved: email, in_app, push; high priority.
- Rejected: email, in_app; high priority.
- Suspended: email, in_app; high priority.

Data payload:
- Includes property public_id and title for context.

**Section sources**
- [services.py:1500-1531](file://app/notifications/services.py#L1500-L1531)

### Admin Verification UI Flow
- Header shows title and navigation to dashboard and all properties.
- Count bar displays pending_review, verified, and rejected counts with active pill highlighting current filter.
- Property rows show key details and actions:
  - Approve button for pending_review items.
  - Reject button opens modal to submit reason.
  - Preview link to guest detail page.

Client behavior:
- Reject modal sets form action to reject endpoint and passes property id and title.
- Close modal on background click.

**Section sources**
- [verification.html:121-299](file://templates/accommodation/admin/verification.html#L121-L299)

## Dependency Analysis
- Routes depend on:
  - Property model for queries and updates.
  - NotificationService for owner messaging.
  - AutomatedVerificationEngine for trust/readiness evaluation.
- Property model depends on:
  - Check constraints for status and verification_status.
  - Relationships to photos, amenities, rules, reviews, bookings, rooms.
- NotificationService depends on:
  - NotificationType enum members for property events.
  - Channel handlers for email, in_app, push.

```mermaid
graph LR
Routes["Accommodation Routes"] --> Model["Property Model"]
Routes --> Notify["NotificationService"]
Routes --> Engine["AutomatedVerificationEngine"]
Engine --> Trust["PropertyTrustService"]
Model --> Constraints["Check Constraints<br/>Status + Verification"]
Notify --> Channels["Email / In-App / Push"]
```

**Diagram sources**
- [routes.py:712-806](file://app/accommodation/routes.py#L712-L806)
- [property.py:121-136](file://app/accommodation/models/property.py#L121-L136)
- [verification_engine.py:10-39](file://app/accommodation/services/verification_engine.py#L10-L39)
- [trust_service.py:27-58](file://app/accommodation/services/trust_service.py#L27-L58)
- [services.py:1500-1531](file://app/notifications/services.py#L1500-L1531)

**Section sources**
- [routes.py:712-806](file://app/accommodation/routes.py#L712-L806)
- [property.py:121-136](file://app/accommodation/models/property.py#L121-L136)
- [verification_engine.py:10-39](file://app/accommodation/services/verification_engine.py#L10-L39)
- [trust_service.py:27-58](file://app/accommodation/services/trust_service.py#L27-L58)
- [services.py:1500-1531](file://app/notifications/services.py#L1500-L1531)

## Performance Considerations
- Pagination reduces payload size and query cost for large queues.
- Filtering by status avoids full table scans when indexes exist on status and verification_status.
- Trust score computation aggregates multiple signals; consider caching or precomputing for high-throughput scenarios.
- Readiness checks enumerate failures; batch operations should minimize repeated evaluations.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Approval fails to commit:
  - Check database constraints on status and verification_status.
  - Review server logs for exceptions during commit; ensure session rollback occurs.
- Rejection reason missing:
  - Ensure form submits reason field; default reason is stored if empty.
- Notifications not received:
  - Verify notification_type matches supported enum members.
  - Confirm channel configuration for email, in_app, and push.
- Visibility not updated after approval:
  - Ensure is_publicly_visible remains true and at least one room type is active.

Operational checks:
- Validate Property.can_be_booked returns true after approval.
- Inspect verification_notes for rejection audits.
- Confirm verified_at and verified_by are populated on approval.

**Section sources**
- [routes.py:762-806](file://app/accommodation/routes.py#L762-L806)
- [property.py:248-288](file://app/accommodation/models/property.py#L248-L288)
- [services.py:1500-1531](file://app/notifications/services.py#L1500-L1531)

## Conclusion
The property verification system provides secure, role-gated endpoints for reviewing and deciding on pending listings. It supports status filtering, pagination, and integrates with automated trust scoring and notifications. The Property model enforces strict validation and maintains audit fields for approvals and rejections. Operators should rely on these endpoints for compliance, transparency, and consistent property lifecycle management.

[No sources needed since this section summarizes without analyzing specific files]