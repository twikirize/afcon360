# Reviews & Feedback System

<cite>
**Referenced Files in This Document**
- [review.py](file://app/accommodation/models/review.py)
- [review_service.py](file://app/accommodation/services/review_service.py)
- [blockchain_reviews_service.py](file://app/accommodation/services/blockchain_reviews_service.py)
- [feedback.py](file://app/accommodation/models/feedback.py)
- [routes.py](file://app/accommodation/routes.py)
- [host_service.py](file://app/accommodation/services/host_service.py)
- [content_safety.py](file://app/admin/admin_services/content_safety.py)
- [moderator_routes.py](file://app/admin/moderator/routes.py)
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
This document explains the Reviews and Feedback System for post-stay evaluation and quality assurance. It covers how reviews are collected after check-out, displayed to future guests, and moderated. It documents the Review model structure (ratings, comments, categories via status, verification), the Feedback system for guest-to-host communications and issue reporting, the ReviewService for creation, moderation, and display logic, moderation workflows, rating calculation algorithms, visibility rules, host response mechanisms, authenticity verification, spam prevention, legal compliance considerations, and integration with property reputation scoring and platform trust systems.

## Project Structure
The Reviews and Feedback System spans models, services, routes, and admin moderation components:
- Models define data structures for reviews and feedback.
- Services implement business logic for submission, moderation, aggregation, and advanced verification.
- Routes expose endpoints for guest submission and admin moderation.
- Host-facing analytics integrate review metrics into dashboards.

```mermaid
graph TB
subgraph "Models"
R["Review<br/>accommodation_reviews"]
F["AccommodationComplaint / AccommodationBookingAmendment<br/>feedback"]
end
subgraph "Services"
RS["ReviewService"]
BRS["BlockchainReviewsService"]
HS["HostService"]
end
subgraph "Routes"
AR["Accommodation Routes<br/>guest_submit_review, admin_moderate_review, admin_flag_review"]
end
subgraph "Admin Moderation"
MS["Moderator Routes"]
CS["Content Safety Policies"]
end
R --> RS
RS --> R
RS --> HS
AR --> RS
AR --> MS
MS --> CS
BRS --> R
```

**Diagram sources**
- [review.py:35-123](file://app/accommodation/models/review.py#L35-L123)
- [feedback.py:74-196](file://app/accommodation/models/feedback.py#L74-L196)
- [review_service.py:18-170](file://app/accommodation/services/review_service.py#L18-L170)
- [blockchain_reviews_service.py:57-601](file://app/accommodation/services/blockchain_reviews_service.py#L57-L601)
- [routes.py:3481-3511](file://app/accommodation/routes.py#L3481-L3511)
- [routes.py:6771-6915](file://app/accommodation/routes.py#L6771-L6915)
- [moderator_routes.py:565-612](file://app/admin/moderator/routes.py#L565-L612)
- [content_safety.py:224-283](file://app/admin/admin_services/content_safety.py#L224-L283)

**Section sources**
- [review.py:35-123](file://app/accommodation/models/review.py#L35-L123)
- [feedback.py:74-196](file://app/accommodation/models/feedback.py#L74-L196)
- [review_service.py:18-170](file://app/accommodation/services/review_service.py#L18-L170)
- [blockchain_reviews_service.py:57-601](file://app/accommodation/services/blockchain_reviews_service.py#L57-L601)
- [routes.py:3481-3511](file://app/accommodation/routes.py#L3481-L3511)
- [routes.py:6771-6915](file://app/accommodation/routes.py#L6771-L6915)
- [moderator_routes.py:565-612](file://app/admin/moderator/routes.py#L565-L612)
- [content_safety.py:224-283](file://app/admin/admin_services/content_safety.py#L224-L283)

## Core Components
- Review model: stores ratings, comments, moderation state, publishing flags, and timestamps. Includes constraints ensuring valid rating ranges and statuses.
- ReviewService: handles review submission, approval, rejection, host responses, property rating recalculation, and retrieval of published reviews.
- Feedback models: support complaints and booking amendments as direct guest-to-host communication channels.
- Blockchain-based verification service: provides advanced authenticity checks, digital signatures, and fake review detection patterns.
- Admin moderation routes and content safety policies: enforce moderation actions, escalation, and legal compliance.

**Section sources**
- [review.py:35-123](file://app/accommodation/models/review.py#L35-L123)
- [review_service.py:18-170](file://app/accommodation/services/review_service.py#L18-L170)
- [feedback.py:74-196](file://app/accommodation/models/feedback.py#L74-L196)
- [blockchain_reviews_service.py:57-601](file://app/accommodation/services/blockchain_reviews_service.py#L57-L601)
- [routes.py:3481-3511](file://app/accommodation/routes.py#L3481-L3511)
- [routes.py:6771-6915](file://app/accommodation/routes.py#L6771-L6915)
- [moderator_routes.py:565-612](file://app/admin/moderator/routes.py#L565-L612)
- [content_safety.py:224-283](file://app/admin/admin_services/content_safety.py#L224-L283)

## Architecture Overview
The system integrates guest submission, moderation, publication, and display flows with property reputation updates and trust signals.

```mermaid
sequenceDiagram
participant Guest as "Guest"
participant Routes as "Accommodation Routes"
participant Service as "ReviewService"
participant DB as "Database"
participant Property as "Property Model"
participant Moderator as "Moderator Routes"
participant Safety as "Content Safety"
Guest->>Routes : POST /guest/booking/<id>/review
Routes->>Service : submit_review(booking_id, reviewer_id, ratings, comment)
Service->>DB : Validate booking status and ownership
Service->>DB : Create Review (status=pending)
DB-->>Service : Review persisted
Service-->>Routes : Review created
Note over Moderator,Safety : Moderation workflow
Moderator->>Service : approve_review(review_id, moderator_id)
Service->>DB : Update Review (approved, published)
Service->>Property : _update_property_rating(property_id)
Property-->>Service : overall_rating, total_reviews updated
Guest->>Routes : GET /property/<id>/reviews
Routes->>Service : get_property_reviews(property_id)
Service->>DB : Query published reviews
DB-->>Routes : Paginated reviews
Routes-->>Guest : Display reviews
```

**Diagram sources**
- [routes.py:3481-3511](file://app/accommodation/routes.py#L3481-L3511)
- [review_service.py:21-168](file://app/accommodation/services/review_service.py#L21-L168)
- [review.py:35-123](file://app/accommodation/models/review.py#L35-L123)
- [moderator_routes.py:565-612](file://app/admin/moderator/routes.py#L565-L612)
- [content_safety.py:224-283](file://app/admin/admin_services/content_safety.py#L224-L283)

## Detailed Component Analysis

### Review Model Structure
The Review model defines:
- Ratings: overall_rating and category-specific ratings (cleanliness, accuracy, checkin, communication, location, value). All constrained to 1–5.
- Content: comment and host_response fields; responded_at timestamp.
- Moderation: status (pending, approved, rejected, flagged), moderated_by, moderation_reason, moderated_at.
- Publishing: is_published flag and published_at timestamp.
- Relationships: links to booking, property, and reviewer.

```mermaid
classDiagram
class Review {
+BigInteger booking_id
+BigInteger property_id
+BigInteger reviewer_id
+Integer overall_rating
+Integer cleanliness_rating
+Integer accuracy_rating
+Integer checkin_rating
+Integer communication_rating
+Integer location_rating
+Integer value_rating
+Text comment
+Text host_response
+DateTime responded_at
+String status
+BigInteger moderated_by
+Text moderation_reason
+DateTime moderated_at
+Boolean is_published
+DateTime published_at
+publish(moderator_id)
+reject(moderator_id, reason)
+respond(response_text)
}
class AccommodationBooking
class Property
class User
Review --> AccommodationBooking : "booking"
Review --> Property : "property"
Review --> User : "reviewer"
```

**Diagram sources**
- [review.py:35-123](file://app/accommodation/models/review.py#L35-L123)

**Section sources**
- [review.py:35-123](file://app/accommodation/models/review.py#L35-L123)

### ReviewService: Submission, Moderation, Display
Key responsibilities:
- Submit review: validates booking existence, check-out status, reviewer eligibility, uniqueness per booking, creates pending review.
- Approve review: sets approved/published state, recalculates property average rating and total reviews.
- Reject review: sets rejected state with reason.
- Respond to review: allows host to respond only to published reviews and verifies property ownership.
- Retrieve published reviews: paginated by property.

```mermaid
flowchart TD
Start([Submit Review]) --> CheckBooking["Validate Booking Exists"]
CheckBooking --> StatusCheck{"Booking Checked Out?"}
StatusCheck --> |No| Error1["Return 'Only after check-out'"]
StatusCheck --> |Yes| OwnerCheck{"Booker or Primary Guest?"}
OwnerCheck --> |No| Error2["Return 'Only booker/guest can review'"]
OwnerCheck --> |Yes| ExistingCheck{"Existing Review?"}
ExistingCheck --> |Yes| Error3["Return 'Already reviewed'"]
ExistingCheck --> |No| CreateReview["Create Review (pending)"]
CreateReview --> Commit["Commit Transaction"]
Commit --> Success([Review Created])
Error1 --> End([Exit])
Error2 --> End
Error3 --> End
Success --> End
```

**Diagram sources**
- [review_service.py:21-78](file://app/accommodation/services/review_service.py#L21-L78)

**Section sources**
- [review_service.py:21-168](file://app/accommodation/services/review_service.py#L21-L168)

### Feedback System: Complaints and Amendments
Feedback supports two primary flows:
- Complaints: categorized issues (cleanliness, safety, billing, host, facility, booking, other) with status lifecycle (open, in_review, escalated, resolved, closed) and priority levels.
- Booking Amendments: requests to change dates, guests, special requests, or other details, with approval/rejection/cancellation states.

```mermaid
classDiagram
class AccommodationComplaint {
+String public_id
+String reference
+BigInteger user_id
+BigInteger booking_id
+BigInteger property_id
+String category
+String subject
+Text description
+String status
+String priority
+Text resolution
+DateTime resolved_at
+BigInteger assigned_to_user_id
}
class AccommodationBookingAmendment {
+String public_id
+BigInteger booking_id
+BigInteger requested_by_user_id
+String amendment_type
+Date current_check_in
+Date current_check_out
+Date requested_check_in
+Date requested_check_out
+Integer current_guests
+Integer requested_guests
+Text requested_special_requests
+Text reason
+String status
+Text host_response
+DateTime responded_at
+BigInteger responded_by_user_id
}
```

**Diagram sources**
- [feedback.py:74-196](file://app/accommodation/models/feedback.py#L74-L196)

**Section sources**
- [feedback.py:74-196](file://app/accommodation/models/feedback.py#L74-L196)

### Moderation Workflow and Disputes
Moderation actions include claiming, approving, rejecting submissions, and logging processing times. Content safety policies define enforcement thresholds, auto-enforcement, and legal requirements across regions.

```mermaid
sequenceDiagram
participant Mod as "Moderator"
participant MR as "Moderator Routes"
participant DB as "Database"
participant CS as "Content Safety"
Mod->>MR : Claim submission
MR->>DB : Set claimed_at, assigned_to
MR->>DB : Log claim action
Mod->>MR : Approve submission
MR->>DB : Set status=approved, reviewed_at, notes
MR->>CS : Apply policy enforcement (auto/human)
MR->>DB : Log approve action
Mod->>MR : Reject submission
MR->>DB : Set status=rejected, notes
MR->>CS : Apply policy enforcement
MR->>DB : Log reject action
```

**Diagram sources**
- [moderator_routes.py:565-612](file://app/admin/moderator/routes.py#L565-L612)
- [content_safety.py:224-283](file://app/admin/admin_services/content_safety.py#L224-L283)

**Section sources**
- [moderator_routes.py:565-612](file://app/admin/moderator/routes.py#L565-L612)
- [content_safety.py:224-283](file://app/admin/admin_services/content_safety.py#L224-L283)

### Rating Calculation Algorithms and Visibility Rules
- Property average rating: computed from published reviews’ overall_rating using database aggregation.
- Total reviews count: counts published reviews per property.
- Visibility: only published reviews are returned for a property.

```mermaid
flowchart TD
A["Approve Review"] --> B["_update_property_rating(property_id)"]
B --> C["Query avg(overall_rating) where is_published=True"]
B --> D["Count(id) where is_published=True"]
C --> E["Set Property.overall_rating"]
D --> F["Set Property.total_reviews"]
E --> G["Persist Property"]
F --> G
```

**Diagram sources**
- [review_service.py:138-155](file://app/accommodation/services/review_service.py#L138-L155)

**Section sources**
- [review_service.py:138-168](file://app/accommodation/services/review_service.py#L138-L168)

### Host Response Mechanisms
Hosts can respond to published reviews. The service verifies that the host owns the property before allowing a response.

```mermaid
sequenceDiagram
participant Host as "Host"
participant Routes as "Accommodation Routes"
participant Service as "ReviewService"
participant DB as "Database"
Host->>Routes : Respond to review (review_id, host_id, response_text)
Routes->>Service : respond_to_review(review_id, host_id, response_text)
Service->>DB : Load Review
Service->>DB : Verify Property ownership
Service->>DB : Set host_response, responded_at
DB-->>Service : Success
Service-->>Routes : OK
Routes-->>Host : Confirmation
```

**Diagram sources**
- [review_service.py:113-136](file://app/accommodation/services/review_service.py#L113-L136)

**Section sources**
- [review_service.py:113-136](file://app/accommodation/services/review_service.py#L113-L136)

### Review Authenticity Verification and Spam Prevention
The blockchain-based verification service provides multi-layered authenticity checks:
- Booking verification against booking system and stay completion.
- Digital signature generation and verification.
- Supporting evidence collection (IP geolocation, device fingerprint, photos, behavior analysis).
- Fake review detection using pattern analysis, timing, similarity, and user behavior.

```mermaid
flowchart TD
S([Create Verified Review]) --> V1["Verify Booking Authenticity"]
V1 --> E["Generate Supporting Evidence"]
E --> S1["Calculate Verification Score"]
S1 --> S2["Calculate Authenticity Score"]
S2 --> H["Generate Blockchain Hash"]
H --> Sig["Generate Digital Signature"]
Sig --> BC["Submit to Blockchain"]
BC --> Decide{"Scores > Threshold?"}
Decide --> |Yes| VER["Status = verified"]
Decide --> |No| FLAG["Status = flagged/rejected"]
VER --> Store["Store Review"]
FLAG --> Store
```

**Diagram sources**
- [blockchain_reviews_service.py:69-137](file://app/accommodation/services/blockchain_reviews_service.py#L69-L137)
- [blockchain_reviews_service.py:139-195](file://app/accommodation/services/blockchain_reviews_service.py#L139-L195)
- [blockchain_reviews_service.py:197-246](file://app/accommodation/services/blockchain_reviews_service.py#L197-L246)

**Section sources**
- [blockchain_reviews_service.py:69-246](file://app/accommodation/services/blockchain_reviews_service.py#L69-L246)

### Integration with Property Reputation and Platform Trust
- Property reputation: overall_rating and total_reviews updated upon approval of reviews.
- Host dashboard insights: average rating, total reviews, and recommendations to improve ratings based on feedback trends.

```mermaid
graph LR
RS["ReviewService._update_property_rating"] --> PR["Property.overall_rating / total_reviews"]
PR --> HD["Host Dashboard Insights"]
HD --> Actions["Recommendations: View Reviews / Improve"]
```

**Diagram sources**
- [review_service.py:138-155](file://app/accommodation/services/review_service.py#L138-L155)
- [host_service.py:1370-1400](file://app/accommodation/services/host_service.py#L1370-L1400)

**Section sources**
- [review_service.py:138-155](file://app/accommodation/services/review_service.py#L138-L155)
- [host_service.py:1370-1400](file://app/accommodation/services/host_service.py#L1370-L1400)

### Legal Compliance Considerations
Content safety policies define enforcement actions for spam, scams, and deceptive practices, including regional variations (US, EU, CA) and legal requirements such as GDPR marketing and CAN-SPAM considerations. Enforcement includes warnings, temporary hiding, permanent removal, and user bans based on severity.

**Section sources**
- [content_safety.py:224-283](file://app/admin/admin_services/content_safety.py#L224-L283)

## Dependency Analysis
- ReviewService depends on Review model and Property model for rating updates.
- Routes depend on ReviewService for submission and moderation endpoints.
- Moderator routes depend on moderation logs and content safety policies.
- HostService aggregates property-level metrics including review counts and averages.

```mermaid
graph TB
RS["ReviewService"] --> RM["Review Model"]
RS --> PM["Property Model"]
AR["Accommodation Routes"] --> RS
MR["Moderator Routes"] --> CS["Content Safety"]
HS["HostService"] --> PM
```

**Diagram sources**
- [review_service.py:18-170](file://app/accommodation/services/review_service.py#L18-L170)
- [review.py:35-123](file://app/accommodation/models/review.py#L35-L123)
- [routes.py:3481-3511](file://app/accommodation/routes.py#L3481-L3511)
- [moderator_routes.py:565-612](file://app/admin/moderator/routes.py#L565-L612)
- [content_safety.py:224-283](file://app/admin/admin_services/content_safety.py#L224-L283)
- [host_service.py:1370-1400](file://app/accommodation/services/host_service.py#L1370-L1400)

**Section sources**
- [review_service.py:18-170](file://app/accommodation/services/review_service.py#L18-L170)
- [review.py:35-123](file://app/accommodation/models/review.py#L35-L123)
- [routes.py:3481-3511](file://app/accommodation/routes.py#L3481-L3511)
- [moderator_routes.py:565-612](file://app/admin/moderator/routes.py#L565-L612)
- [content_safety.py:224-283](file://app/admin/admin_services/content_safety.py#L224-L283)
- [host_service.py:1370-1400](file://app/accommodation/services/host_service.py#L1370-L1400)

## Performance Considerations
- Use database aggregation for average rating and review counts to minimize application-side computation.
- Paginate published reviews to reduce payload size and improve rendering performance.
- Ensure indexes on property_id, reviewer_id, status, and overall_rating to optimize queries.
- Avoid heavy computations in hot paths; defer complex verification (e.g., blockchain checks) to background processes where feasible.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Review submission fails due to booking not checked out: ensure booking status is CHECKED_OUT before allowing submission.
- Duplicate review attempts: enforce uniqueness per booking_id to prevent multiple reviews.
- Host cannot respond: verify property ownership and that the review is published.
- Moderation errors: ensure required notes for rejection and log actions consistently.

**Section sources**
- [review_service.py:21-136](file://app/accommodation/services/review_service.py#L21-L136)
- [moderator_routes.py:565-612](file://app/admin/moderator/routes.py#L565-L612)

## Conclusion
The Reviews and Feedback System provides a robust framework for collecting post-stay evaluations, moderating content, and displaying verified reviews to future guests. It integrates rating calculations, visibility controls, host responses, and advanced authenticity verification. Moderation workflows and content safety policies ensure legal compliance and platform trust. Property reputation scoring reflects approved reviews, enabling hosts to monitor and improve their performance.

[No sources needed since this section summarizes without analyzing specific files]