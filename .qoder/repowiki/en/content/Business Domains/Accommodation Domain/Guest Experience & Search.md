# Guest Experience & Search

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [explore.html](file://templates\accommodation\explore.html)
- [search.html](file://templates\accommodation\guest\search.html)
- [detail.html](file://templates\accommodation\guest\detail.html)
- [checkout.js](file://static\js\modules\accommodation\checkout.js)
- [explore.js](file://static\js\modules\accommodation\explore.js)
- [booking.md](file://templates\accommodation\booking.md)
- [pass.html](file://templates\accommodation\guest\pass.html)
- [dashboard.html](file://templates\accommodation\guest\dashboard.html)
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
This document explains the guest-facing booking journey and search functionality for accommodation. It covers the search interface, filters, result ranking, property detail pages with image galleries, the booking form workflow, checkout pricing and confirmation, guest dashboard, and mobile optimization considerations. The content is grounded in the repository’s templates, routes, and JavaScript modules.

## Project Structure
The guest experience spans several key files:
- Search and explore UI: `templates/accommodation/explore.html` and `static/js/modules/accommodation/explore.js`
- Server-side search endpoints and autocomplete: `app/accommodation/routes.py`
- Property detail page with gallery and room selection: `templates/accommodation/guest/detail.html`
- Checkout flow logic: `static/js/modules/accommodation/checkout.js`
- Booking form structure and price summary: `templates/accommodation/booking.md`
- Confirmation and dashboard entry points: `templates/accommodation/guest/pass.html`, `templates/accommodation/guest/dashboard.html`

```mermaid
graph TB
subgraph "Guest Pages"
EXPLORE["Explore Page<br/>templates/accommodation/explore.html"]
SEARCH["Search Page<br/>templates/accommodation/guest/search.html"]
DETAIL["Property Detail<br/>templates/accommodation/guest/detail.html"]
BOOKING["Booking Form<br/>templates/accommodation/booking.md"]
CHECKOUT_JS["Checkout Logic<br/>static/js/modules/accommodation/checkout.js"]
PASS["Confirmation Pass<br/>templates/accommodation/guest/pass.html"]
DASH["Guest Dashboard<br/>templates/accommodation/guest/dashboard.html"]
end
subgraph "Backend"
ROUTES["Accommodation Routes<br/>app/accommodation/routes.py"]
end
EXPLORE --> ROUTES
SEARCH --> ROUTES
DETAIL --> ROUTES
BOOKING --> ROUTES
CHECKOUT_JS --> ROUTES
PASS --> ROUTES
DASH --> ROUTES
```

**Diagram sources**
- [explore.html:520-980](file://templates\accommodation\explore.html#L520-L980)
- [search.html:32-55](file://templates\accommodation\guest\search.html#L32-L55)
- [detail.html:80-279](file://templates\accommodation\guest\detail.html#L80-L279)
- [routes.py:1090-1289](file://app/accommodation/routes.py#L1090-L1289)
- [checkout.js:1-21](file://static\js\modules\accommodation\checkout.js#L1-L21)
- [booking.md:687-880](file://templates\accommodation\booking.md#L687-L880)
- [pass.html:129-136](file://templates\accommodation\guest\pass.html#L129-L136)
- [dashboard.html:1-14](file://templates\accommodation\guest\dashboard.html#L1-L14)

**Section sources**
- [explore.html:520-980](file://templates\accommodation\explore.html#L520-L980)
- [search.html:32-55](file://templates\accommodation\guest\search.html#L32-L55)
- [detail.html:80-279](file://templates\accommodation\guest\detail.html#L80-L279)
- [routes.py:1090-1289](file://app/accommodation/routes.py#L1090-L1289)
- [checkout.js:1-21](file://static\js\modules\accommodation\checkout.js#L1-L21)
- [booking.md:687-880](file://templates\accommodation\booking.md#L687-L880)
- [pass.html:129-136](file://templates\accommodation\guest\pass.html#L129-L136)
- [dashboard.html:1-14](file://templates\accommodation\guest\dashboard.html#L1-L14)

## Core Components
- Search and Explore Interface: A map-driven listing with filter chips for property type, listing type, sort order, price range, and minimum rating. Results are paginated and debounced on map moves.
- Autocomplete and Search API: Destination suggestions and JSON search results are provided by server endpoints that call a search service.
- Property Detail Page: Image gallery, description, amenities, house rules, and room options with availability form parameters.
- Booking Form: Structured steps for who is staying, contact info, special requests, and terms acceptance.
- Checkout Flow: Three-step process (Your Trip → Payment → Review & Confirm), payment timing from method capabilities, currency handling, and group guest count submission.
- Confirmation and Dashboard: Links to full confirmation and My Bookings; dashboard includes scripts for confirmation interactions.

**Section sources**
- [explore.html:520-980](file://templates\accommodation\explore.html#L520-L980)
- [routes.py:1090-1289](file://app/accommodation/routes.py#L1090-L1289)
- [detail.html:80-279](file://templates\accommodation\guest\detail.html#L80-L279)
- [booking.md:687-880](file://templates\accommodation\booking.md#L687-L880)
- [checkout.js:1-21](file://static\js\modules\accommodation\checkout.js#L1-L21)
- [pass.html:129-136](file://templates\accommodation\guest\pass.html#L129-L136)
- [dashboard.html:1-14](file://templates\accommodation\guest\dashboard.html#L1-L14)

## Architecture Overview
The guest journey flows through client-side UI components that interact with backend routes. Search queries include geospatial bounds, dates, guests, and filters. Property details load media and room types. Checkout logic handles payment timing and currency notes.

```mermaid
sequenceDiagram
participant Guest as "Guest Browser"
participant ExploreJS as "explore.js"
participant Routes as "Accommodation Routes"
participant Service as "Search Service"
participant Detail as "Detail Template"
participant CheckoutJS as "checkout.js"
Guest->>ExploreJS : "Open Explore/Search"
ExploreJS->>Routes : "GET /api/explore/search?bounds+filters"
Routes->>Service : "search_properties(params)"
Service-->>Routes : "properties + metadata"
Routes-->>ExploreJS : "JSON {success, properties, total}"
ExploreJS-->>Guest : "Render cards + markers"
Guest->>Detail : "Click property card"
Detail->>Routes : "GET /guest/<identifier>?check_in&check_out&guests&room_type_id"
Routes-->>Detail : "property_data + gallery_media + urgency"
Detail-->>Guest : "Gallery, rooms, amenities, booking form"
Guest->>CheckoutJS : "Proceed to checkout"
CheckoutJS->>Routes : "Payment timing + FX rate calls"
CheckoutJS-->>Guest : "Step updates, review totals"
```

**Diagram sources**
- [explore.js:692-792](file://static\js\modules\accommodation\explore.js#L692-L792)
- [routes.py:1090-1289](file://app/accommodation/routes.py#L1090-L1289)
- [detail.html:80-279](file://templates\accommodation\guest\detail.html#L80-L279)
- [checkout.js:1-21](file://static\js\modules\accommodation\checkout.js#L1-L21)

## Detailed Component Analysis

### Search Interface and Filters
- Location input supports destination autocomplete and city-based filtering.
- Date inputs support check-in and check-out selection.
- Filter chips allow selecting property type, listing type, sort order, price range, and minimum rating.
- Map integration sends bounding box coordinates to refine results geographically.
- Pagination and infinite scroll improve performance.

```mermaid
flowchart TD
Start(["User opens Explore"]) --> Input["Enter location, dates, guests"]
Input --> Filters{"Apply filters?"}
Filters --> |Yes| UpdateFilters["Update currentFilters state"]
Filters --> |No| Fetch["Build URLSearchParams"]
UpdateFilters --> Fetch
Fetch --> Bounds["Get map bounds"]
Bounds --> Request["Fetch /api/explore/search"]
Request --> Response{"Success?"}
Response --> |Yes| Render["Render cards + markers"]
Response --> |No| Error["Show retry state"]
Render --> End(["Results visible"])
Error --> End
```

**Diagram sources**
- [explore.html:520-980](file://templates\accommodation\explore.html#L520-L980)
- [explore.js:692-792](file://static\js\modules\accommodation\explore.js#L692-L792)

**Section sources**
- [explore.html:520-980](file://templates\accommodation\explore.html#L520-L980)
- [explore.js:692-792](file://static\js\modules\accommodation\explore.js#L692-L792)

### Search Algorithm, Geospatial Queries, Relevance Scoring, and Ranking
- Geospatial queries: The frontend computes map bounds and passes min_lat, max_lat, min_lng, max_lng to the search endpoint.
- Relevance and ranking: Sort options include relevance, price ascending/descending, top rated, and newest first. Minimum rating and price range filters narrow results.
- Autocomplete: City and property name suggestions are returned based on active, verified, and public boundaries.

```mermaid
flowchart TD
QStart(["Search Params"]) --> Geo["Geospatial bounds"]
QStart --> Dates["Check-in / Check-out"]
QStart --> Guests["Guests / Rooms"]
QStart --> Filters["Property type, Listing type, Price range, Min rating"]
Geo --> Query["Build query"]
Dates --> Query
Guests --> Query
Filters --> Query
Query --> Rank["Sort by relevance/price/rating/newest"]
Rank --> Result["Return properties + counts"]
```

**Diagram sources**
- [explore.js:692-792](file://static\js\modules\accommodation\explore.js#L692-L792)
- [routes.py:1090-1289](file://app/accommodation/routes.py#L1090-L1289)

**Section sources**
- [explore.js:692-792](file://static\js\modules\accommodation\explore.js#L692-L792)
- [routes.py:1090-1289](file://app/accommodation/routes.py#L1090-L1289)

### Property Listing Pages: Image Galleries, Descriptions, Reviews, Availability Calendars
- Image gallery: Hero image plus thumbnails; modal and lightbox navigation for all photos.
- Description and amenities: About section, amenities list, house rules.
- Room options: Active room types with capacity, beds, bathrooms, and base nightly rates.
- Availability form: Parameters such as check-in, check-out, guests, and selected room type propagate into the booking flow.

```mermaid
classDiagram
class PropertyDetail {
+string name
+string description
+array images
+array gallery_media
+number reviews
+array amenities
+string house_rules
+array room_types
+availability_form()
}
class RoomType {
+int id
+string name
+string description
+int max_guests
+int beds
+int bathrooms
+int base_price_per_night
+bool is_active
}
PropertyDetail --> RoomType : "has many"
```

**Diagram sources**
- [detail.html:80-279](file://templates\accommodation\guest\detail.html#L80-L279)

**Section sources**
- [detail.html:80-279](file://templates\accommodation\guest\detail.html#L80-L279)

### Booking Form Workflow: Guest Information, Special Requests, Payment Method Selection
- Who is this booking for: Self, third-party, or multiple rooms.
- Guest details: For third-party bookings, collect primary guest name, email, phone, and instructions.
- Contact information: Booker’s name, email, and phone for confirmations.
- Special requests: Optional text captured and associated with the booking.
- Terms acceptance: Required before submission.

```mermaid
flowchart TD
Step1["Who is this booking for?"] --> Step2["Guest Details (if third-party)"]
Step2 --> Step3["Your Contact Info"]
Step3 --> Step4["Booking Details Summary"]
Step4 --> Step5["Special Requests (optional)"]
Step5 --> Step6["Terms Acceptance"]
Step6 --> Submit["Submit Booking"]
```

**Diagram sources**
- [booking.md:687-880](file://templates\accommodation\booking.md#L687-L880)

**Section sources**
- [booking.md:687-880](file://templates\accommodation\booking.md#L687-L880)

### Checkout Process: Price Breakdown, Tax Calculations, Confirmation Emails
- Three-step flow: Your Trip → Payment → Review & Confirm.
- Payment timing: Selected from the chosen method’s configured capabilities.
- Currency handling: Exchange rate note shown when method currency differs from booking currency; cached per pair.
- Group guest count: Single authoritative group count submitted.
- Confirmation: Links to full confirmation and My Bookings.

```mermaid
sequenceDiagram
participant Guest as "Guest"
participant CheckoutJS as "checkout.js"
participant Routes as "Accommodation Routes"
participant Email as "Email System"
Guest->>CheckoutJS : "Select payment method"
CheckoutJS->>Routes : "FX rate request (method_currency, booking_currency)"
Routes-->>CheckoutJS : "Exchange rate data"
CheckoutJS->>CheckoutJS : "Update step UI, review totals"
Guest->>CheckoutJS : "Confirm booking"
CheckoutJS->>Routes : "Submit booking payload"
Routes-->>Email : "Send confirmation email"
Email-->>Guest : "Confirmation received"
```

**Diagram sources**
- [checkout.js:1-21](file://static\js\modules\accommodation\checkout.js#L1-L21)
- [pass.html:129-136](file://templates\accommodation\guest\pass.html#L129-L136)

**Section sources**
- [checkout.js:1-21](file://static\js\modules\accommodation\checkout.js#L1-L21)
- [pass.html:129-136](file://templates\accommodation\guest\pass.html#L129-L136)

### Guest Dashboard: Managing Existing Bookings, View Confirmations, Travel Documents
- Dashboard template includes scripts for confirmation interactions.
- Confirmation pass provides links to full confirmation and My Bookings.

```mermaid
flowchart TD
Dash["Guest Dashboard"] --> List["List existing bookings"]
List --> Confirm["View confirmation"]
Confirm --> Docs["Access travel documents"]
```

**Diagram sources**
- [dashboard.html:1-14](file://templates\accommodation\guest\dashboard.html#L1-L14)
- [pass.html:129-136](file://templates\accommodation\guest\pass.html#L129-L136)

**Section sources**
- [dashboard.html:1-14](file://templates\accommodation\guest\dashboard.html#L1-L14)
- [pass.html:129-136](file://templates\accommodation\guest\pass.html#L129-L136)

### Review and Rating System for Post-Stay Feedback
- Property cards display ratings and review counts.
- Detail page shows review count next to property title.
- Sorting by “Top Rated” influences result ranking.

**Section sources**
- [explore.html:873-892](file://templates\accommodation\explore.html#L873-L892)
- [detail.html:80-84](file://templates\accommodation\guest\detail.html#L80-L84)

### Mobile Optimization, Progressive Web App Features, and Offline Capability Considerations
- Mobile-friendly templates and responsive layouts are used across guest pages.
- PWA assets exist at static level (manifest and offline page).
- Offline fallback page is available for degraded connectivity.

[No sources needed since this section provides general guidance]

## Dependency Analysis
- Frontend modules depend on backend routes for search, autocomplete, and property detail data.
- Checkout logic depends on payment method capabilities and exchange rate endpoints.
- Templates render data provided by routes and services.

```mermaid
graph LR
ExploreJS["explore.js"] --> Routes["routes.py"]
SearchHTML["search.html"] --> Routes
DetailHTML["detail.html"] --> Routes
CheckoutJS["checkout.js"] --> Routes
BookingMD["booking.md"] --> Routes
PassHTML["pass.html"] --> Routes
DashHTML["dashboard.html"] --> Routes
```

**Diagram sources**
- [explore.js:692-792](file://static\js\modules\accommodation\explore.js#L692-L792)
- [routes.py:1090-1289](file://app/accommodation/routes.py#L1090-L1289)
- [search.html:32-55](file://templates\accommodation\guest\search.html#L32-L55)
- [detail.html:80-279](file://templates\accommodation\guest\detail.html#L80-L279)
- [checkout.js:1-21](file://static\js\modules\accommodation\checkout.js#L1-L21)
- [booking.md:687-880](file://templates\accommodation\booking.md#L687-L880)
- [pass.html:129-136](file://templates\accommodation\guest\pass.html#L129-L136)
- [dashboard.html:1-14](file://templates\accommodation\guest\dashboard.html#L1-L14)

**Section sources**
- [routes.py:1090-1289](file://app/accommodation/routes.py#L1090-L1289)

## Performance Considerations
- Debounced map move events reduce excessive search requests.
- Request cancellation prevents stale responses during rapid user actions.
- Pagination limits results per page to maintain responsiveness.
- Lazy loading of images and deferred heavy assets improves perceived performance.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Empty results: Verify map bounds, date ranges, and filters; ensure property status is active/published and verified.
- Autocomplete not returning suggestions: Check minimum query length and property visibility filters.
- Gallery missing images: Fallback to legacy photo URLs if media serialization fails.
- Checkout currency mismatch: Ensure FX rate endpoint returns valid data; cache keys should match method and booking currencies.

**Section sources**
- [routes.py:1146-1189](file://app/accommodation/routes.py#L1146-L1189)
- [detail.html:124-173](file://templates\accommodation\guest\detail.html#L124-L173)
- [checkout.js:1-21](file://static\js\modules\accommodation\checkout.js#L1-L21)

## Conclusion
The guest experience integrates a robust search interface with geospatial queries, flexible filters, and clear result ranking. Property detail pages provide rich media and actionable room selection. The booking form captures essential guest information and optional special requests, while the checkout flow manages payment timing, currency conversion, and confirmation delivery. The guest dashboard centralizes access to confirmations and travel documents. Mobile optimization and offline fallbacks enhance reliability across devices.