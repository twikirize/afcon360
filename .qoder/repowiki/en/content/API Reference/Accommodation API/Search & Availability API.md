# Search & Availability API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [search_service.py](file://app/accommodation/services/search_service.py)
- [availability_service.py](file://app/accommodation/services/availability_service.py)
- [mobile_api.py](file://app/auth/mobile_api.py)
- [__init__.py](file://app/accommodation/services/__init__.py)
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
This document provides comprehensive API documentation for accommodation search and availability endpoints. It covers HTTP methods, URL patterns, request/response schemas, filtering options, real-time availability checks, search algorithm behavior, ranking factors, pagination strategies, client implementation examples, performance optimization techniques, caching strategies, and rate limiting considerations for high-traffic scenarios.

## Project Structure
The search and availability features are implemented within the accommodation module:
- Routes define public guest-facing endpoints and mobile API endpoints.
- Services encapsulate search logic, availability calculations, and cascading fallbacks.
- The services package exposes core functions used by routes.

```mermaid
graph TB
subgraph "Accommodation Module"
R["routes.py<br/>Guest & Explore APIs"]
S["search_service.py<br/>Search properties"]
A["availability_service.py<br/>Availability cascade"]
M["mobile_api.py<br/>Mobile property endpoints"]
I["services/__init__.py<br/>Exports"]
end
R --> S
R --> A
M --> S
M --> A
I --> S
I --> A
```

**Diagram sources**
- [routes.py:1081-1143](file://app/accommodation/routes.py#L1081-L1143)
- [routes.py:1146-1189](file://app/accommodation/routes.py#L1146-L1189)
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [routes.py:6948-7065](file://app/accommodation/routes.py#L6948-L7065)
- [mobile_api.py:2744-2758](file://app/auth/mobile_api.py#L2744-L2758)
- [search_service.py:62-120](file://app/accommodation/services/search_service.py#L62-L120)
- [availability_service.py:20-120](file://app/accommodation/services/availability_service.py#L20-L120)
- [__init__.py:1-46](file://app/accommodation/services/__init__.py#L1-L46)

**Section sources**
- [routes.py:1081-1143](file://app/accommodation/routes.py#L1081-L1143)
- [routes.py:1146-1189](file://app/accommodation/routes.py#L1146-L1189)
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [routes.py:6948-7065](file://app/accommodation/routes.py#L6948-L7065)
- [mobile_api.py:2744-2758](file://app/auth/mobile_api.py#L2744-L2758)
- [search_service.py:62-120](file://app/accommodation/services/search_service.py#L62-L120)
- [availability_service.py:20-120](file://app/accommodation/services/availability_service.py#L20-L120)
- [__init__.py:1-46](file://app/accommodation/services/__init__.py#L1-L46)

## Core Components
- Guest Search Page and JSON API:
  - GET /guest/ renders a search page with query parameters.
  - GET /guest/api/search returns JSON results for properties based on city, dates, guests, rooms, property_type, listing_type.
- Autocomplete:
  - GET /guest/api/autocomplete returns destination suggestions (cities and properties).
- Real-time Availability:
  - GET /api/availability performs live availability checks per room type and returns cascade alternatives.
- Explore Search:
  - GET /api/explore/search supports map bounds, city, dates, guests, filters (property_type, listing_type, price range, rating), sorting, and pagination.
- Mobile Property Endpoints:
  - GET /accommodation/properties lists properties with query, city, country, limit, offset.
  - GET /accommodation/properties/<property_public_id> retrieves a single property by public ID.

Key service integrations:
- search_properties(params) from search_service.py is used by guest search and autocomplete flows.
- AvailabilityService.get_availability_cascade(...) powers real-time availability checks and alternative recommendations.

**Section sources**
- [routes.py:1081-1143](file://app/accommodation/routes.py#L1081-L1143)
- [routes.py:1146-1189](file://app/accommodation/routes.py#L1146-L1189)
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [routes.py:6948-7065](file://app/accommodation/routes.py#L6948-L7065)
- [mobile_api.py:2744-2758](file://app/auth/mobile_api.py#L2744-L2758)
- [search_service.py:62-120](file://app/accommodation/services/search_service.py#L62-L120)
- [availability_service.py:20-120](file://app/accommodation/services/availability_service.py#L20-L120)
- [__init__.py:1-46](file://app/accommodation/services/__init__.py#L1-L46)

## Architecture Overview
High-level flow for search and availability:
- Client requests search or availability via HTTP.
- Route handlers validate inputs and enforce limits.
- Search service builds queries and returns properties.
- Availability service computes per-room-type availability and suggests nearby alternatives when needed.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "routes.py"
participant SearchSvc as "search_service.py"
participant AvailSvc as "availability_service.py"
Client->>Routes : GET /guest/api/search?city&check_in&check_out&guests&rooms&property_type&listing_type
Routes->>SearchSvc : search_properties(params)
SearchSvc-->>Routes : {properties}
Routes-->>Client : {success, properties, count}
Client->>Routes : GET /api/availability?property_id&check_in&check_out&num_guests&num_rooms
Routes->>AvailSvc : get_availability_cascade(...)
AvailSvc-->>Routes : {room_types, alternatives, ...}
Routes-->>Client : {success, data}
```

**Diagram sources**
- [routes.py:1118-1143](file://app/accommodation/routes.py#L1118-L1143)
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [search_service.py:62-120](file://app/accommodation/services/search_service.py#L62-L120)
- [availability_service.py:20-120](file://app/accommodation/services/availability_service.py#L20-L120)

## Detailed Component Analysis

### Guest Search API
- Method: GET
- URL: /guest/api/search
- Query Parameters:
  - city: string (optional)
  - check_in: date string YYYY-MM-DD (optional)
  - check_out: date string YYYY-MM-DD (optional)
  - guests: integer (default 1)
  - rooms: integer (default 1)
  - property_type: string (optional)
  - listing_type: string (optional)
- Response Schema:
  - success: boolean
  - properties: array of property objects
  - count: integer

Behavior:
- Delegates to search_properties(params) to compute results.
- Returns an empty list if no properties match.

Rate Limiting:
- 30 requests per minute.

**Section sources**
- [routes.py:1118-1143](file://app/accommodation/routes.py#L1118-L1143)
- [search_service.py:62-120](file://app/accommodation/services/search_service.py#L62-L120)

### Destination Autocomplete
- Method: GET
- URL: /guest/api/autocomplete
- Query Parameters:
  - q: string (minimum length 2)
- Response Schema:
  - suggestions: array of suggestion objects with fields like type, label, city, country, count, icon, id

Behavior:
- Aggregates city suggestions grouped by city and country, ordered by property count.
- Includes top matching property titles.

**Section sources**
- [routes.py:1146-1189](file://app/accommodation/routes.py#L1146-L1189)

### Real-time Availability API
- Method: GET
- URL: /api/availability
- Query Parameters:
  - property_id: integer (required)
  - check_in: date string YYYY-MM-DD (required)
  - check_out: date string YYYY-MM-DD (required)
  - num_guests: integer (default 2)
  - num_rooms: integer (default 1)
- Validation:
  - Date parsing enforced; invalid format returns error.
  - Check-out must be after check-in.
  - Property must be bookable and publicly visible.
- Response Schema:
  - success: boolean
  - error: string (when applicable)
  - Additional fields from AvailabilityService.get_availability_cascade(...) including per-room-type counts and alternatives.

Behavior:
- Enforces ORG-9 guest-facing public boundary.
- Calls AvailabilityService.get_availability_cascade(...) to compute availability and suggest alternatives.

Rate Limiting:
- 30 requests per minute.

**Section sources**
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [availability_service.py:20-120](file://app/accommodation/services/availability_service.py#L20-L120)

### Explore Search API
- Method: GET
- URL: /api/explore/search
- Query Parameters:
  - min_lat, max_lat, min_lng, max_lng: floats (map bounds)
  - city: string (substring match)
  - check_in, check_out: date strings (YYYY-MM-DD)
  - guests: integer (default 2)
  - property_type: string (filter; 'all' means no filter)
  - listing_type: string (filter; 'all' means no filter)
  - sort_by: string (relevance|price_asc|price_desc|rating|newest)
  - min_price, max_price: floats (base_price_per_night)
  - min_rating: float (overall_rating threshold)
  - page: integer (default 1)
- Pagination:
  - per_page: fixed at 20
  - total: integer
  - has_more: boolean
- Response Schema:
  - success: boolean
  - properties: array of serialized property objects
  - total: integer
  - page: integer
  - per_page: integer
  - has_more: boolean

Filtering and Ranking:
- Geographic bounds filter applied when all lat/lng values provided.
- City substring filter.
- Property type and listing type exact filters.
- Price range filter on base_price_per_night.
- Rating threshold filter on overall_rating.
- Sorting:
  - relevance: views_last_24h desc, overall_rating desc
  - price_asc/desc: base_price_per_night asc/desc
  - rating: overall_rating desc, total_reviews desc
  - newest: created_at desc

**Section sources**
- [routes.py:6948-7065](file://app/accommodation/routes.py#L6948-L7065)

### Mobile Accommodation Properties API
- Method: GET
- URL: /accommodation/properties
- Query Parameters:
  - q: string (query)
  - city: string (optional)
  - country: string (optional)
  - limit: integer (default 20)
  - offset: integer (default 0)
- Response Schema:
  - success: boolean
  - data: result object from NativeAccommodationService.list_properties(...)

Error Handling:
- On exception, rolls back DB session and returns 503 with error code and message.

Rate Limiting:
- 30 requests per minute.

**Section sources**
- [mobile_api.py:2744-2758](file://app/auth/mobile_api.py#L2744-L2758)

### Mobile Property Detail API
- Method: GET
- URL: /accommodation/properties/<property_public_id>
- Path Parameter:
  - property_public_id: string
- Response Schema:
  - success: boolean
  - data: property detail object from NativeAccommodationService.get_property(...)

Error Handling:
- Catches NativeAccommodationError and returns appropriate status code and message.
- General exceptions roll back DB session and return 503.

Rate Limiting:
- 30 requests per minute keyed by remote address.

**Section sources**
- [mobile_api.py:2761-2774](file://app/auth/mobile_api.py#L2761-L2774)

### Search Algorithm and Ranking Factors
- Search Service:
  - search_properties(params) centralizes search logic used by guest search and related flows.
- Explore Search Ranking:
  - Relevance uses views_last_24h and overall_rating.
  - Explicit sorting options include price and rating orderings.
- Availability Cascade:
  - AvailabilityService.get_availability_cascade(...) computes per-room-type availability and suggests nearby alternatives when primary options are unavailable.

**Section sources**
- [search_service.py:62-120](file://app/accommodation/services/search_service.py#L62-L120)
- [routes.py:6948-7065](file://app/accommodation/routes.py#L6948-L7065)
- [availability_service.py:20-120](file://app/accommodation/services/availability_service.py#L20-L120)

### Result Pagination Strategies
- Explore Search:
  - Fixed per_page of 20.
  - Uses offset and limit based on page parameter.
  - Returns total and has_more to support infinite scroll or next-page navigation.

**Section sources**
- [routes.py:6948-7065](file://app/accommodation/routes.py#L6948-L7065)

### Practical Client Implementation Examples
- Search Form Submission:
  - Build a form that submits GET parameters to /guest/api/search with city, check_in, check_out, guests, rooms, property_type, listing_type.
  - Render returned properties in a list view.
- Autocomplete Functionality:
  - Debounce input changes and call /guest/api/autocomplete?q=... to populate suggestions dropdown.
  - On selection, update search form fields accordingly.
- Dynamic Filtering:
  - For /api/explore/search, update query parameters when user toggles filters (price range, rating, property_type, listing_type).
  - Use has_more to implement “load more” behavior.

[No sources needed since this section provides general guidance]

## Dependency Analysis
Component relationships:
- Routes depend on search_service.search_properties and availability_service.AvailabilityService.
- Mobile endpoints depend on NativeAccommodationService which integrates with availability and search logic.
- Services package exports unify access to search and availability services.

```mermaid
graph LR
Routes["routes.py"] --> SearchSvc["search_service.py"]
Routes --> AvailSvc["availability_service.py"]
Mobile["mobile_api.py"] --> SearchSvc
Mobile --> AvailSvc
Init["services/__init__.py"] --> SearchSvc
Init --> AvailSvc
```

**Diagram sources**
- [routes.py:1118-1143](file://app/accommodation/routes.py#L1118-L1143)
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [routes.py:6948-7065](file://app/accommodation/routes.py#L6948-L7065)
- [mobile_api.py:2744-2758](file://app/auth/mobile_api.py#L2744-L2758)
- [search_service.py:62-120](file://app/accommodation/services/search_service.py#L62-L120)
- [availability_service.py:20-120](file://app/accommodation/services/availability_service.py#L20-L120)
- [__init__.py:1-46](file://app/accommodation/services/__init__.py#L1-L46)

**Section sources**
- [routes.py:1118-1143](file://app/accommodation/routes.py#L1118-L1143)
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [routes.py:6948-7065](file://app/accommodation/routes.py#L6948-L7065)
- [mobile_api.py:2744-2758](file://app/auth/mobile_api.py#L2744-L2758)
- [search_service.py:62-120](file://app/accommodation/services/search_service.py#L62-L120)
- [availability_service.py:20-120](file://app/accommodation/services/availability_service.py#L20-L120)
- [__init__.py:1-46](file://app/accommodation/services/__init__.py#L1-L46)

## Performance Considerations
- Rate Limiting:
  - Guest search and explore search endpoints are limited to 30 requests per minute.
  - Availability endpoint is limited to 30 requests per minute.
  - Mobile property endpoints are limited to 30 requests per minute, with one endpoint keyed by remote address.
- Caching Strategies:
  - Cache frequent search queries by normalized parameters (city, dates, guests, filters).
  - Cache autocomplete suggestions for popular cities and prefixes.
  - Cache availability results per property and date range with short TTLs to reflect real-time inventory changes.
- Database Optimization:
  - Ensure indexes on frequently filtered columns (city, property_type, listing_type, base_price_per_night, overall_rating, latitude, longitude).
  - Use efficient pagination with offset/limit and avoid deep offsets for large datasets.
- High-Traffic Scenarios:
  - Implement request coalescing for identical concurrent searches.
  - Use read replicas for heavy read workloads.
  - Monitor and alert on latency spikes and error rates.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid date format:
  - Ensure check_in and check_out are in YYYY-MM-DD format.
  - Validate client-side before sending requests.
- Missing required parameters:
  - Availability endpoint requires property_id, check_in, check_out.
  - Provide all required parameters to avoid 400 errors.
- Property not available for booking:
  - Ensure property is bookable and publicly visible.
  - Check property status and visibility flags.
- Rate limit exceeded:
  - Respect 30 requests per minute limits.
  - Implement exponential backoff and retry logic.
- Mobile API temporary unavailability:
  - Handle 503 responses gracefully and retry after delay.

**Section sources**
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [mobile_api.py:2744-2758](file://app/auth/mobile_api.py#L2744-L2758)

## Conclusion
The accommodation search and availability APIs provide robust functionality for location-based searches, filtering, real-time availability checks, and pagination. By adhering to the documented parameters, leveraging service integrations, and applying performance best practices, clients can deliver responsive and reliable search experiences under high traffic conditions.