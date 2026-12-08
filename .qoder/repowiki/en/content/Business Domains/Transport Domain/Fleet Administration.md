# Fleet Administration

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/admin/routes.py)
- [models.py](file://app/admin/models.py)
- [analytic_routes.py](file://app/transport/api/analytic_routes.py)
- [dashboard_service.py](file://app/transport/services/dashboard_service.py)
- [owner_routes.py](file://app/admin/owner/routes.py)
- [aml_regulatory_service.py](file://app/compliance/aml_regulatory_service.py)
- [compliance_services.py](file://app/admin/compliance/services.py)
- [compliance_routes.py](file://app/admin/compliance/routes.py)
- [security_routes.py](file://app/admin/owner/security_routes.py)
- [security_service.py](file://app/admin/owner/security_service.py)
- [settings_service.py](file://app/transport/services/settings_service.py)
- [admin_transport_dashboard.html](file://templates/admin/transport_admin_dashboard.html)
- [drivers.html](file://templates/transport/admin/drivers.html)
- [driver_detail.html](file://templates/transport/admin/driver_detail.html)
- [geofencing.html](file://templates/owner/geofencing.html)
- [configure_travel_rule.html](file://templates/owner/configure_travel_rule.html)
- [wallet_capabilities.html](file://templates/owner/wallet_capabilities.html)
- [danger_zone.html](file://templates/owner/danger_zone.html)
- [security_dashboard.html](file://templates/admin/owner/security_dashboard.html)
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
This document describes the Fleet Administration capabilities for monitoring, analytics, reporting, configuration, compliance, and security across transport operations. It focuses on:
- Admin dashboards for fleet performance, driver activity, and booking statistics
- Analytics endpoints for revenue tracking, utilization rates, and operational metrics
- Reporting system for financial summaries, driver performance evaluations, and service quality metrics
- Configuration management for service areas, pricing rules, and operational policies
- Audit trails and compliance reporting with external regulatory integration
- Scaling considerations for large fleets and high-volume operations
- Security measures for administrative access and data protection
- Troubleshooting guides and performance optimization techniques

## Project Structure
Fleet administration spans multiple modules:
- Admin web routes and templates for dashboards and user/fleet management
- Transport analytics REST API for aggregated metrics
- Dashboard service for cached dashboard context
- Owner configuration routes for operational settings and compliance
- Compliance services and models for AML/regulatory reporting
- Security routes and services for emergency controls and lockdown

```mermaid
graph TB
subgraph "Admin Web"
AR["Admin Routes<br/>app/admin/routes.py"]
AM["Admin Models<br/>app/admin/models.py"]
TAD["Transport Admin Dashboard Template<br/>templates/admin/transport_admin_dashboard.html"]
DRV["Drivers List Template<br/>templates/transport/admin/drivers.html"]
DDT["Driver Detail Template<br/>templates/transport/admin/driver_detail.html"]
end
subgraph "Analytics API"
TA["Analytics REST API<br/>app/transport/api/analytic_routes.py"]
DS["Dashboard Service<br/>app/transport/services/dashboard_service.py"]
end
subgraph "Owner Configuration"
OR["Owner Routes<br/>app/admin/owner/routes.py"]
SS["Settings Service<br/>app/transport/services/settings_service.py"]
GEO["Geofencing Template<br/>templates/owner/geofencing.html"]
TR["Travel Rule Config Template<br/>templates/owner/configure_travel_rule.html"]
end
subgraph "Compliance"
CRS["Compliance Services<br/>app/admin/compliance/services.py"]
CR["Compliance Routes<br/>app/admin/compliance/routes.py"]
AML["AML Regulatory Service<br/>app/compliance/aml_regulatory_service.py"]
end
subgraph "Security"
SR["Security Routes<br/>app/admin/owner/security_routes.py"]
SECS["Security Service<br/>app/admin/owner/security_service.py"]
SD["Security Dashboard Template<br/>templates/admin/owner/security_dashboard.html"]
end
AR --> DS
AR --> TA
OR --> SS
OR --> CRS
CR --> AML
SR --> SECS
TAD --> DS
DRV --> DS
DDT --> DS
GEO --> OR
TR --> OR
SD --> SR
```

**Diagram sources**
- [routes.py:107-268](file://app/admin/routes.py#L107-L268)
- [analytic_routes.py:65-154](file://app/transport/api/analytic_routes.py#L65-L154)
- [dashboard_service.py:33-84](file://app/transport/services/dashboard_service.py#L33-L84)
- [owner_routes.py:448-538](file://app/admin/owner/routes.py#L448-L538)
- [compliance_services.py:733-774](file://app/admin/compliance/services.py#L733-L774)
- [compliance_routes.py:1307-1337](file://app/admin/compliance/routes.py#L1307-L1337)
- [aml_regulatory_service.py:87-142](file://app/compliance/aml_regulatory_service.py#L87-L142)
- [security_routes.py:35-66](file://app/admin/owner/security_routes.py#L35-L66)
- [security_service.py:283-303](file://app/admin/owner/security_service.py#L283-L303)

**Section sources**
- [routes.py:107-268](file://app/admin/routes.py#L107-L268)
- [dashboard_service.py:33-84](file://app/transport/services/dashboard_service.py#L33-L84)
- [analytic_routes.py:65-154](file://app/transport/api/analytic_routes.py#L65-L154)
- [owner_routes.py:448-538](file://app/admin/owner/routes.py#L448-L538)
- [compliance_services.py:733-774](file://app/admin/compliance/services.py#L733-L774)
- [compliance_routes.py:1307-1337](file://app/admin/compliance/routes.py#L1307-L1337)
- [aml_regulatory_service.py:87-142](file://app/compliance/aml_regulatory_service.py#L87-L142)
- [security_routes.py:35-66](file://app/admin/owner/security_routes.py#L35-L66)
- [security_service.py:283-303](file://app/admin/owner/security_service.py#L283-L303)

## Core Components
- Admin dashboard aggregates platform-wide KPIs including users, KYC, events, accommodation readiness, and module toggles.
- Transport analytics API exposes summary, revenue, and performance metrics scoped by date range.
- Dashboard service provides cached admin and organization contexts with fallbacks.
- Owner configuration routes manage travel rule, nonce protection, rate limiting, payment gateways, and more.
- Compliance services generate reports and log audit actions; compliance routes support filing and CTR alerts.
- AML regulatory service manages jurisdiction profiles, working-day SLAs, and report lifecycle.
- Security routes and services implement emergency lockdown activation/deactivation with audit logging.

Key responsibilities:
- Monitoring: super dashboard, transport overview, drivers list/detail
- Analytics: summary, revenue, performance endpoints
- Reporting: compliance report generation, download, and filing
- Configuration: service areas (via owner UI), fare config (platform-level), operational policies
- Compliance: STR/SAR/CTR/IWTR/TFR workflows, due dates, retention
- Security: lockdown controls, audit logging visibility

**Section sources**
- [routes.py:107-268](file://app/admin/routes.py#L107-L268)
- [analytic_routes.py:65-154](file://app/transport/api/analytic_routes.py#L65-L154)
- [dashboard_service.py:33-84](file://app/transport/services/dashboard_service.py#L33-L84)
- [owner_routes.py:448-538](file://app/admin/owner/routes.py#L448-L538)
- [compliance_services.py:733-774](file://app/admin/compliance/services.py#L733-L774)
- [compliance_routes.py:1307-1337](file://app/admin/compliance/routes.py#L1307-L1337)
- [aml_regulatory_service.py:87-142](file://app/compliance/aml_regulatory_service.py#L87-L142)
- [security_routes.py:35-66](file://app/admin/owner/security_routes.py#L35-L66)
- [security_service.py:283-303](file://app/admin/owner/security_service.py#L283-L303)

## Architecture Overview
The fleet administration architecture layers presentation, orchestration, analytics, and compliance:
- Presentation: Flask templates render dashboards and forms
- Orchestration: Admin routes coordinate data from services and repositories
- Analytics: REST resources compute aggregated metrics using SQLAlchemy
- Compliance: Services model report lifecycle, jurisdictional rules, and audit trails
- Security: Emergency controls are gated by role checks and logged

```mermaid
sequenceDiagram
participant Admin as "Admin Browser"
participant AR as "Admin Routes"
participant DS as "DashboardService"
participant TA as "Analytics API"
participant DB as "Database"
Admin->>AR : GET /super (dashboard)
AR->>DS : get_cached_admin_dashboard()
DS-->>AR : cached context or fresh aggregation
AR-->>Admin : render super_admin_dashboard.html
Admin->>TA : GET /api/transport/analytics/revenue?from_date&to_date
TA->>DB : aggregate bookings, fees, trends
DB-->>TA : aggregated rows
TA-->>Admin : JSON revenue breakdown
Admin->>AR : POST /users/<id>/verify
AR->>DB : update user verification
AR-->>Admin : redirect with flash message
```

**Diagram sources**
- [routes.py:107-268](file://app/admin/routes.py#L107-L268)
- [dashboard_service.py:69-84](file://app/transport/services/dashboard_service.py#L69-L84)
- [analytic_routes.py:161-290](file://app/transport/api/analytic_routes.py#L161-L290)

## Detailed Component Analysis

### Admin Dashboard and User Management
- Super dashboard aggregates users, KYC stats, event statistics, accommodation readiness issues, and module flags.
- User management supports verify, activate, deactivate, suspend, delete, promote, demote, impersonation, bulk actions.
- Role assignment helpers use public_id to comply with identity policies.

```mermaid
flowchart TD
Start(["GET /super"]) --> LoadStats["Load user/KYC/event/accommodation stats"]
LoadStats --> Render["Render super_admin_dashboard.html"]
Render --> End(["Response"])
Start2(["POST /users/:id/verify"]) --> FindUser["Find user by public_id"]
FindUser --> Update["Set is_verified and mark profile verified"]
Update --> Commit["Commit session"]
Commit --> Redirect["Redirect to manage_users"]
```

**Diagram sources**
- [routes.py:107-268](file://app/admin/routes.py#L107-L268)
- [routes.py:329-347](file://app/admin/routes.py#L329-L347)

**Section sources**
- [routes.py:107-268](file://app/admin/routes.py#L107-L268)
- [routes.py:309-347](file://app/admin/routes.py#L309-L347)
- [routes.py:390-459](file://app/admin/routes.py#L390-L459)
- [routes.py:489-608](file://app/admin/routes.py#L489-L608)
- [routes.py:611-655](file://app/admin/routes.py#L611-L655)
- [routes.py:658-748](file://app/admin/routes.py#L658-L748)

### Transport Analytics Endpoints
- Summary endpoint returns total bookings, completion/cancellation rates, active drivers/vehicles, open incidents, average rating.
- Revenue endpoint computes totals, platform fees, provider earnings, daily trend, top earning drivers.
- Performance endpoint calculates on-time pickup rate, trip duration/distance averages, driver performance metrics, incident rate, demand by service type, rating distribution.

```mermaid
classDiagram
class AnalyticsSummaryResource {
+get() Dict
}
class AnalyticsRevenueResource {
+get() Dict
}
class AnalyticsPerformanceResource {
+get() Dict
}
AnalyticsSummaryResource --> "uses" Booking
AnalyticsRevenueResource --> "uses" Booking
AnalyticsPerformanceResource --> "uses" DriverProfile
AnalyticsPerformanceResource --> "uses" TransportIncident
```

**Diagram sources**
- [analytic_routes.py:65-154](file://app/transport/api/analytic_routes.py#L65-L154)
- [analytic_routes.py:161-290](file://app/transport/api/analytic_routes.py#L161-L290)
- [analytic_routes.py:297-438](file://app/transport/api/analytic_routes.py#L297-L438)

**Section sources**
- [analytic_routes.py:65-154](file://app/transport/api/analytic_routes.py#L65-L154)
- [analytic_routes.py:161-290](file://app/transport/api/analytic_routes.py#L161-L290)
- [analytic_routes.py:297-438](file://app/transport/api/analytic_routes.py#L297-L438)

### Dashboard Service and Templates
- DashboardService collects admin, driver, and organization contexts with caching and fallbacks.
- Templates render transport admin overview, drivers list, and driver detail views.

```mermaid
sequenceDiagram
participant View as "Template"
participant Svc as "DashboardService"
participant Cache as "Cache"
participant DB as "Database"
View->>Svc : get_cached_admin_dashboard(scope)
alt cache hit
Cache-->>View : cached context
else cache miss
Svc->>DB : aggregate metrics
Svc->>Cache : set(key, context, ttl)
Svc-->>View : fresh context
end
```

**Diagram sources**
- [dashboard_service.py:33-84](file://app/transport/services/dashboard_service.py#L33-L84)
- [dashboard_service.py:151-175](file://app/transport/services/dashboard_service.py#L151-L175)
- [dashboard_service.py:181-204](file://app/transport/services/dashboard_service.py#L181-L204)

**Section sources**
- [dashboard_service.py:33-84](file://app/transport/services/dashboard_service.py#L33-L84)
- [dashboard_service.py:151-175](file://app/transport/services/dashboard_service.py#L151-L175)
- [dashboard_service.py:181-204](file://app/transport/services/dashboard_service.py#L181-L204)
- [admin_transport_dashboard.html:237-255](file://templates/admin/transport_admin_dashboard.html#L237-L255)
- [drivers.html:1-43](file://templates/transport/admin/drivers.html#L1-L43)
- [driver_detail.html:1-31](file://templates/transport/admin/driver_detail.html#L1-L31)

### Configuration Management
- Owner routes configure travel rule, nonce protection, rate limiting, and payment gateways.
- Settings service exposes feature toggles for safety, intelligence, and performance features.
- Geofencing template allows creating/disabling service areas.

```mermaid
flowchart TD
Form["Owner Config Forms"] --> Validate["Validate inputs"]
Validate --> Update["Update service config"]
Update --> Persist["Persist via service/repository"]
Persist --> Flash["Flash success/error"]
Flash --> Redirect["Redirect to config page"]
```

**Diagram sources**
- [owner_routes.py:448-538](file://app/admin/owner/routes.py#L448-L538)
- [settings_service.py:579-602](file://app/transport/services/settings_service.py#L579-L602)
- [geofencing.html:110-217](file://templates/owner/geofencing.html#L110-L217)

**Section sources**
- [owner_routes.py:448-538](file://app/admin/owner/routes.py#L448-L538)
- [settings_service.py:579-602](file://app/transport/services/settings_service.py#L579-L602)
- [geofencing.html:110-217](file://templates/owner/geofencing.html#L110-L217)
- [configure_travel_rule.html](file://templates/owner/configure_travel_rule.html)

### Reporting System and Compliance
- Compliance services create reports, generate data, and log audit actions.
- Compliance routes support viewing details, filing reports, and listing CTR alerts.
- AML regulatory service manages jurisdictions, working-day SLAs, and report lifecycle.

```mermaid
sequenceDiagram
participant Admin as "Compliance Officer"
participant CR as "Compliance Routes"
participant CS as "Compliance Services"
participant AML as "AML Regulatory Service"
participant DB as "Database"
Admin->>CR : Generate report (parameters)
CR->>CS : create_compliance_report(...)
CS->>DB : insert report record
CS->>AML : compute due date / jurisdiction rules
AML-->>CS : due_at, retention
CS-->>CR : report object
CR-->>Admin : redirect to detail
Admin->>CR : File report (external_reference)
CR->>DB : update status, filed_at, filed_by
CR-->>Admin : success
```

**Diagram sources**
- [compliance_services.py:733-774](file://app/admin/compliance/services.py#L733-L774)
- [compliance_routes.py:1307-1337](file://app/admin/compliance/routes.py#L1307-L1337)
- [aml_regulatory_service.py:87-142](file://app/compliance/aml_regulatory_service.py#L87-L142)

**Section sources**
- [compliance_services.py:733-774](file://app/admin/compliance/services.py#L733-L774)
- [compliance_routes.py:1307-1337](file://app/admin/compliance/routes.py#L1307-L1337)
- [aml_regulatory_service.py:87-142](file://app/compliance/aml_regulatory_service.py#L87-L142)
- [wallet_capabilities.html:275-296](file://templates/owner/wallet_capabilities.html#L275-L296)

### Security Measures and Emergency Controls
- Security routes allow activating/deactivating emergency lockdown with role checks and audit logging.
- Security dashboard displays audit logging status and emergency controls.
- Danger zone templates confirm destructive actions.

```mermaid
stateDiagram-v2
[*] --> Normal
Normal --> Lockdown : "activate_lockdown()"
Lockdown --> Normal : "deactivate_lockdown()"
note right of Lockdown
Requires super_admin
Logs critical audit event
end note
```

**Diagram sources**
- [security_routes.py:35-66](file://app/admin/owner/security_routes.py#L35-L66)
- [security_service.py:283-303](file://app/admin/owner/security_service.py#L283-L303)
- [security_dashboard.html:73-96](file://templates/admin/owner/security_dashboard.html#L73-L96)
- [danger_zone.html:232-253](file://templates/owner/danger_zone.html#L232-L253)

**Section sources**
- [security_routes.py:35-66](file://app/admin/owner/security_routes.py#L35-L66)
- [security_service.py:283-303](file://app/admin/owner/security_service.py#L283-L303)
- [security_dashboard.html:73-96](file://templates/admin/owner/security_dashboard.html#L73-L96)
- [danger_zone.html:232-253](file://templates/owner/danger_zone.html#L232-L253)

## Dependency Analysis
- Admin routes depend on auth decorators, identity models, wallet commission services, and optional event modules.
- Analytics endpoints depend on transport models and SQLAlchemy aggregations.
- Dashboard service depends on booking/provider services and cache.
- Owner configuration routes depend on specialized services (travel rule, nonce protection, rate limiting).
- Compliance routes depend on compliance services and AML regulatory service.
- Security routes depend on security service and audit utilities.

```mermaid
graph LR
AR["Admin Routes"] --> AUTH["Auth Decorators"]
AR --> ID["Identity Models"]
AR --> WC["Wallet Commission Services"]
TA["Analytics API"] --> TM["Transport Models"]
DS["Dashboard Service"] --> BS["Booking Service"]
DS --> PS["Provider Service"]
OR["Owner Routes"] --> TS["Travel Rule Service"]
OR --> NPS["Nonce Protection Service"]
OR --> RLS["Rate Limit Service"]
CR["Compliance Routes"] --> CS["Compliance Services"]
CS --> AML["AML Regulatory Service"]
SR["Security Routes"] --> SES["Security Service"]
```

**Diagram sources**
- [routes.py:17-35](file://app/admin/routes.py#L17-L35)
- [analytic_routes.py:13-21](file://app/transport/api/analytic_routes.py#L13-L21)
- [dashboard_service.py:11-12](file://app/transport/services/dashboard_service.py#L11-L12)
- [owner_routes.py:448-538](file://app/admin/owner/routes.py#L448-L538)
- [compliance_routes.py:1307-1337](file://app/admin/compliance/routes.py#L1307-L1337)
- [compliance_services.py:733-774](file://app/admin/compliance/services.py#L733-L774)
- [aml_regulatory_service.py:87-142](file://app/compliance/aml_regulatory_service.py#L87-L142)
- [security_routes.py:35-66](file://app/admin/owner/security_routes.py#L35-L66)
- [security_service.py:283-303](file://app/admin/owner/security_service.py#L283-L303)

**Section sources**
- [routes.py:17-35](file://app/admin/routes.py#L17-L35)
- [analytic_routes.py:13-21](file://app/transport/api/analytic_routes.py#L13-L21)
- [dashboard_service.py:11-12](file://app/transport/services/dashboard_service.py#L11-L12)
- [owner_routes.py:448-538](file://app/admin/owner/routes.py#L448-L538)
- [compliance_routes.py:1307-1337](file://app/admin/compliance/routes.py#L1307-L1337)
- [compliance_services.py:733-774](file://app/admin/compliance/services.py#L733-L774)
- [aml_regulatory_service.py:87-142](file://app/compliance/aml_regulatory_service.py#L87-L142)
- [security_routes.py:35-66](file://app/admin/owner/security_routes.py#L35-L66)
- [security_service.py:283-303](file://app/admin/owner/security_service.py#L283-L303)

## Performance Considerations
- Use cached dashboard contexts to reduce repeated heavy queries.
- Prefer SQLAlchemy aggregations over raw SQL to leverage database indexes.
- Scope analytics queries by date ranges to limit result sets.
- Implement pagination for large lists (drivers, reports).
- Monitor request/payment metrics separately to avoid blocking core dashboard.
- Tune cache TTL based on operational needs and data freshness requirements.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common operational issues and resolutions:
- Dashboard load failures: check module availability and service dependencies; ensure cache is accessible.
- Analytics endpoint errors: validate date parameters; verify database connectivity and indexes.
- Compliance report generation: ensure jurisdiction configuration and approved working calendars are present.
- Emergency lockdown: confirm super_admin role; review audit logs for activation/deactivation events.
- Owner configuration updates: validate form fields and service responses; inspect flash messages and redirects.

**Section sources**
- [dashboard_service.py:65-84](file://app/transport/services/dashboard_service.py#L65-L84)
- [analytic_routes.py:30-49](file://app/transport/api/analytic_routes.py#L30-L49)
- [aml_regulatory_service.py:148-216](file://app/compliance/aml_regulatory_service.py#L148-L216)
- [security_routes.py:35-66](file://app/admin/owner/security_routes.py#L35-L66)
- [owner_routes.py:448-538](file://app/admin/owner/routes.py#L448-L538)

## Conclusion
Fleet Administration integrates dashboards, analytics, reporting, configuration, compliance, and security into a cohesive operational toolset. The design emphasizes robust error handling, caching, and clear separation of concerns between presentation, orchestration, analytics, and compliance. For large fleets and high-volume operations, prioritize caching, indexed queries, and scoped analytics to maintain responsiveness while ensuring compliance and security.

[No sources needed since this section summarizes without analyzing specific files]