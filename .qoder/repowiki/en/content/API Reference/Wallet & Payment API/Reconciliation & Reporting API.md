# Reconciliation & Reporting API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [regulator_api.py](file://app/wallet/routes/regulator_api.py)
- [reconcile.py](file://app/tasks/reconcile.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [models.py](file://app/audit/models.py)
- [wallet_deepseek_audit.md](file://reports/wallet_deepseek_audit.md)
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
This document provides comprehensive API documentation for reconciliation and reporting endpoints within the platform, focusing on transaction reconciliation, balance verification, audit trail generation, and regulatory reporting. It covers HTTP methods, URL patterns, request/response schemas, parameter specifications (date range filtering, categorization, discrepancy detection, report formatting), automated reconciliation processes, manual review workflows, and compliance requirements. Practical client implementation examples are included to guide integration for reconciliation queries, report generation, and audit log access. Security considerations such as data privacy, access controls, and regulatory compliance for financial reporting are also addressed.

## Project Structure
The reconciliation and reporting capabilities span multiple modules:
- Accommodation module exposes an admin financial reconciliation view that aggregates payouts, commissions, and refunds.
- Wallet module includes a regulator-facing API blueprint for secure, compliant access by regulators and aggregators.
- Task scheduler contains an automated reconciliation job definition.
- Audit subsystem provides comprehensive audit services and models used across reconciliation and reporting flows.

```mermaid
graph TB
subgraph "Accommodation Module"
A_routes["Admin Financial Reconciliation Route"]
end
subgraph "Wallet Module"
R_bp["Regulator API Blueprint"]
R_svc["Regulator Service"]
end
subgraph "Audit Subsystem"
A_svc["Comprehensive Audit Service"]
A_models["Audit Models"]
end
subgraph "Task Scheduler"
T_reconcile["Reconciliation Job"]
end
A_routes --> A_models
R_bp --> R_svc
R_bp --> A_svc
T_reconcile --> A_svc
T_reconcile --> A_models
```

**Diagram sources**
- [routes.py:6708-6732](file://app/accommodation/routes.py#L6708-L6732)
- [regulator_api.py:1-44](file://app/wallet/routes/regulator_api.py#L1-L44)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [models.py](file://app/audit/models.py)
- [reconcile.py](file://app/tasks/reconcile.py)

**Section sources**
- [routes.py:6708-6732](file://app/accommodation/routes.py#L6708-L6732)
- [regulator_api.py:1-44](file://app/wallet/routes/regulator_api.py#L1-L44)
- [reconcile.py](file://app/tasks/reconcile.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [models.py](file://app/audit/models.py)

## Core Components
- Admin Financial Reconciliation View: Aggregates total booked amounts, commission totals, host payouts, and refund totals; returns recent commission records for administrative oversight.
- Regulator API Blueprint: Provides secure endpoints for regulators/aggregators with access code validation and audit logging.
- Automated Reconciliation Job: Orchestrates periodic matching of ledger transactions against provider records and writes exceptions for unmatched items.
- Comprehensive Audit Service: Supplies audit trail generation and forensic querying capabilities used by reconciliation and reporting flows.

Key responsibilities:
- Transaction reconciliation: Matching internal ledger entries with external provider records, detecting discrepancies, and generating exception reports.
- Balance verification: Summarizing balances across bookings, commissions, payouts, and refunds.
- Audit trail generation: Recording actions, state transitions, and system events with immutable logs.
- Regulatory reporting: Exposing compliant data access for regulators and aggregators with strong authentication and encryption considerations.

**Section sources**
- [routes.py:6708-6732](file://app/accommodation/routes.py#L6708-L6732)
- [regulator_api.py:1-44](file://app/wallet/routes/regulator_api.py#L1-L44)
- [reconcile.py](file://app/tasks/reconcile.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [models.py](file://app/audit/models.py)

## Architecture Overview
The reconciliation and reporting architecture integrates admin views, regulator APIs, background jobs, and audit services. The flow ensures secure access, robust auditing, and consistent reconciliation outcomes.

```mermaid
sequenceDiagram
participant Admin as "Admin Client"
participant AccRoutes as "Accommodation Routes"
participant DB as "Database"
participant Task as "Reconciliation Job"
participant Audit as "Audit Service"
participant RegAPI as "Regulator API"
Admin->>AccRoutes : GET /admin/financials/reconciliation
AccRoutes->>DB : Aggregate totals (booked, commission, payout, refund)
DB-->>AccRoutes : Stats + recent commissions
AccRoutes-->>Admin : Render financials page
Task->>DB : Fetch ledger transactions (period filter)
Task->>DB : Fetch provider/API audit logs
Task->>Task : Match by external_reference and amount
Task->>Audit : Write reconciliation run metadata
Task->>Audit : Write exceptions for unmatched items
RegAPI->>RegAPI : Validate access code + IP
RegAPI->>Audit : Generate compliance report
Audit-->>RegAPI : Report payload
RegAPI-->>Regulator : Secure response
```

**Diagram sources**
- [routes.py:6708-6732](file://app/accommodation/routes.py#L6708-L6732)
- [reconcile.py](file://app/tasks/reconcile.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [regulator_api.py:1-44](file://app/wallet/routes/regulator_api.py#L1-L44)

## Detailed Component Analysis

### Admin Financial Reconciliation Endpoint
- Method: GET
- URL Pattern: /admin/financials/reconciliation
- Authentication: Requires login; additional role check for accommodation management
- Behavior:
  - Aggregates totals for total_booked, total_commission, total_host_payout, total_refunded using database functions
  - Retrieves recent commission records ordered by creation time
  - Renders an admin template with stats and recent commissions

Request parameters: None (server-side aggregation)
Response schema: HTML page rendering aggregated stats and recent commission list

Security:
- Enforces login and role-based authorization before rendering financial data

Operational notes:
- Suitable for manual review workflows where administrators inspect platform financials
- Date range filtering is not exposed via query parameters; server-side aggregation uses current dataset scope

Client example:
- Use authenticated session to navigate to the endpoint and render the financial reconciliation dashboard

**Section sources**
- [routes.py:6708-6732](file://app/accommodation/routes.py#L6708-L6732)

### Regulator API Blueprint
- Base Path: /api/v1/regulator
- Authentication: Access code required via header X-Access-Code; validated against RegulatorService
- Capabilities:
  - Compliance data access for regulatory bodies
  - Transaction event delivery to payment aggregators
  - Legal data sharing with audit trails
  - Encrypted data transmission considerations

Request parameters:
- Headers: Authorization (optional), X-Access-Code (required)
- Body: Varies by endpoint under the blueprint (not detailed here)

Response schema:
- JSON payloads indicating success/failure with error codes when applicable

Security:
- Validates access code and remote address
- Integrates with audit service for compliance reporting

Client example:
- Include X-Access-Code header in requests to /api/v1/regulator endpoints
- Handle error responses indicating missing or invalid access codes

**Section sources**
- [regulator_api.py:1-44](file://app/wallet/routes/regulator_api.py#L1-L44)

### Automated Reconciliation Job
- Purpose: Periodically reconcile ledger transactions with provider records
- Workflow:
  - Fetch ledger transactions filtered by date range
  - Fetch provider API or audit log entries
  - Match entries by external_reference and amount
  - Write reconciliation run metadata and exceptions for unmatched items
  - Alert owners if exception counts exceed thresholds

Data structures:
- Reconciliation runs: Metadata about each reconciliation execution
- Reconciliation exceptions: Records of unmatched items requiring attention

Compliance:
- Ensures traceability and auditability of reconciliation outcomes
- Supports regulatory reporting by maintaining exception logs

Client example:
- Trigger reconciliation via task scheduler configuration or admin control
- Monitor reconciliation runs and exceptions through audit service queries

**Section sources**
- [reconcile.py](file://app/tasks/reconcile.py)
- [wallet_deepseek_audit.md:229-232](file://reports/wallet_deepseek_audit.md#L229-L232)

### Comprehensive Audit Service
- Responsibilities:
  - Generate audit trails for reconciliation and reporting activities
  - Provide forensic audit queries for compliance investigations
  - Support immutable logging of critical financial events

Integration points:
- Used by regulator API for compliance report generation
- Consumed by reconciliation job to record run metadata and exceptions

Data models:
- Audit models define structure for audit entries and related entities

Client example:
- Query audit logs for reconciliation runs and exceptions
- Use audit service to generate compliance reports for regulators

**Section sources**
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [models.py](file://app/audit/models.py)

## Dependency Analysis
The reconciliation and reporting components depend on:
- Database for aggregating financial statistics and storing audit records
- Audit service for generating and querying audit trails
- Regulator service for validating access codes and ensuring compliance
- Task scheduler for orchestrating automated reconciliation

```mermaid
graph LR
AccRoutes["Accommodation Routes"] --> DB["Database"]
RegAPI["Regulator API"] --> RegSvc["Regulator Service"]
RegAPI --> AuditSvc["Audit Service"]
TaskReconcile["Reconciliation Job"] --> DB
TaskReconcile --> AuditSvc
AuditSvc --> AuditModels["Audit Models"]
```

**Diagram sources**
- [routes.py:6708-6732](file://app/accommodation/routes.py#L6708-L6732)
- [regulator_api.py:1-44](file://app/wallet/routes/regulator_api.py#L1-L44)
- [reconcile.py](file://app/tasks/reconcile.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [models.py](file://app/audit/models.py)

**Section sources**
- [routes.py:6708-6732](file://app/accommodation/routes.py#L6708-L6732)
- [regulator_api.py:1-44](file://app/wallet/routes/regulator_api.py#L1-L44)
- [reconcile.py](file://app/tasks/reconcile.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [models.py](file://app/audit/models.py)

## Performance Considerations
- Aggregation queries should be optimized with appropriate indexes on financial fields (e.g., total_amount, commission_amount, host_payout, refund_amount).
- Reconciliation jobs should paginate large datasets to avoid memory pressure and reduce latency.
- Audit log writes should be batched where possible to minimize database overhead.
- Regulator API responses should leverage caching for static compliance configurations while ensuring freshness for dynamic transaction data.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing access code for regulator API: Ensure X-Access-Code header is present and valid; validate against RegulatorService.
- Insufficient permissions for admin reconciliation: Confirm user has required role (accommodation.manage) and is logged in.
- Reconciliation exceptions exceeding threshold: Review exception logs and alert mechanisms; adjust matching criteria or investigate provider discrepancies.
- Audit trail gaps: Verify audit service integration and ensure all critical events are logged.

**Section sources**
- [regulator_api.py:26-44](file://app/wallet/routes/regulator_api.py#L26-L44)
- [routes.py:6708-6732](file://app/accommodation/routes.py#L6708-L6732)
- [wallet_deepseek_audit.md:229-232](file://reports/wallet_deepseek_audit.md#L229-L232)

## Conclusion
The reconciliation and reporting system provides essential capabilities for financial oversight, compliance, and operational integrity. By integrating admin views, regulator APIs, automated reconciliation jobs, and comprehensive audit services, the platform ensures robust transaction reconciliation, balance verification, and regulatory reporting. Proper security measures, including access controls and audit trails, support data privacy and compliance requirements. Clients can implement reconciliation queries, report generation, and audit log access following the documented patterns and best practices.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Practical Client Implementation Examples
- Reconciliation Queries:
  - Navigate to /admin/financials/reconciliation with authenticated session to retrieve aggregated financial stats and recent commissions.
- Report Generation:
  - Use regulator API endpoints under /api/v1/regulator with X-Access-Code header to generate compliance reports via audit service.
- Audit Log Access:
  - Query audit service for reconciliation runs and exceptions; integrate with admin dashboards for monitoring.

[No sources needed since this section provides conceptual guidance]