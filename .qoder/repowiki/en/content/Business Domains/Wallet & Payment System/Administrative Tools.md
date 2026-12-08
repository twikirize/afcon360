# Administrative Tools

<cite>
**Referenced Files in This Document**
- [app/admin/routes.py](file://app/admin/routes.py)
- [app/wallet/api/admin_api.py](file://app/wallet/api/admin_api.py)
- [app/wallet/api/wallet_api.py](file://app/wallet/api/wallet_api.py)
- [app/wallet/services/reconciliation_service.py](file://app/wallet/services/reconciliation_service.py)
- [app/tasks/reconcile.py](file://app/tasks/reconcile.py)
- [app/admin/route_modules/wallet_admin.py](file://app/admin/route_modules/wallet_admin.py)
- [app/Documentation/RECONCILE_WALLET.md](file://app/Documentation/RECONCILE_WALLET.md)
- [Readme's/WALLET_SYSTEM_ANALYSIS.md](file://Readme's/WALLET_SYSTEM_ANALYSIS.md)
- [templates/wallet/admin/financial_controller.html](file://templates/wallet/admin/financial_controller.html)
- [tests/test_wallet_authorization_limits.py](file://tests/test_wallet_authorization_limits.py)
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
This document describes the administrative tools for wallet administration, reporting, reconciliation, and operational controls. It covers admin API endpoints for wallet management, user account controls, system monitoring, reconciliation processes that match internal records with external payment provider statements, reporting capabilities for financial statements and audit trails, and operational controls such as transaction limits, account restrictions, and emergency procedures. Role-based access control (RBAC), audit logging, and operational best practices are included throughout.

## Project Structure
The administrative tooling spans several modules:
- Admin web routes for user management and commission handling
- Wallet admin APIs for compliance, auditor, regulator, and system admin operations
- Wallet public APIs used by clients and admins to manage wallets and transactions
- Reconciliation service and Celery task for daily balance checks
- Wallet admin UI route module for reconciliation views
- Configuration templates for operational limits and compliance settings

```mermaid
graph TB
subgraph "Admin Web"
A["app/admin/routes.py"]
WAM["app/admin/route_modules/wallet_admin.py"]
end
subgraph "Wallet Admin APIs"
AA["app/wallet/api/admin_api.py"]
end
subgraph "Wallet Public APIs"
WA["app/wallet/api/wallet_api.py"]
end
subgraph "Reconciliation"
RS["app/wallet/services/reconciliation_service.py"]
RT["app/tasks/reconcile.py"]
end
subgraph "Config & Templates"
CFG["templates/wallet/admin/financial_controller.html"]
end
A --> AA
WAM --> RS
WA --> RS
RT --> RS
CFG --> AA
```

**Diagram sources**
- [app/admin/routes.py:1-120](file://app/admin/routes.py#L1-L120)
- [app/admin/route_modules/wallet_admin.py:318-351](file://app/admin/route_modules/wallet_admin.py#L318-L351)
- [app/wallet/api/admin_api.py:1-60](file://app/wallet/api/admin_api.py#L1-L60)
- [app/wallet/api/wallet_api.py:1-60](file://app/wallet/api/wallet_api.py#L1-L60)
- [app/wallet/services/reconciliation_service.py:1-40](file://app/wallet/services/reconciliation_service.py#L1-L40)
- [app/tasks/reconcile.py:1-42](file://app/tasks/reconcile.py#L1-L42)
- [templates/wallet/admin/financial_controller.html:473-500](file://templates/wallet/admin/financial_controller.html#L473-L500)

**Section sources**
- [app/admin/routes.py:1-120](file://app/admin/routes.py#L1-L120)
- [app/wallet/api/admin_api.py:1-60](file://app/wallet/api/admin_api.py#L1-L60)
- [app/wallet/api/wallet_api.py:1-60](file://app/wallet/api/wallet_api.py#L1-L60)
- [app/wallet/services/reconciliation_service.py:1-40](file://app/wallet/services/reconciliation_service.py#L1-L40)
- [app/tasks/reconcile.py:1-42](file://app/tasks/reconcile.py#L1-L42)
- [app/admin/route_modules/wallet_admin.py:318-351](file://app/admin/route_modules/wallet_admin.py#L318-L351)
- [templates/wallet/admin/financial_controller.html:473-500](file://templates/wallet/admin/financial_controller.html#L473-L500)

## Core Components
- Admin web routes: User management (verify, activate, deactivate, suspend, delete, promote, demote, bulk actions), impersonation controls, and commission oversight.
- Wallet admin APIs: Regulator dashboard, auditor reconciliation, compliance freeze/thaw, system health, payout processing, fraud alerts, wallet listing, and manual adjustments.
- Wallet public APIs: Wallet creation, recipient resolution, balance queries, deposit, withdrawal, and transfer flows with idempotency and CSRF protection.
- Reconciliation service: Daily reconciliation comparing ledger balances against transaction-derived balances, recording runs and issues, and alerting on mismatches.
- Operational controls: Transaction limits enforced via KYC limit service and configuration; account restrictions via freeze/thaw; emergency procedures through admin roles and approval workflows.

**Section sources**
- [app/admin/routes.py:309-800](file://app/admin/routes.py#L309-L800)
- [app/wallet/api/admin_api.py:44-203](file://app/wallet/api/admin_api.py#L44-L203)
- [app/wallet/api/wallet_api.py:319-800](file://app/wallet/api/wallet_api.py#L319-L800)
- [app/wallet/services/reconciliation_service.py:14-146](file://app/wallet/services/reconciliation_service.py#L14-L146)
- [app/tasks/reconcile.py:18-42](file://app/tasks/reconcile.py#L18-L42)
- [app/admin/route_modules/wallet_admin.py:318-351](file://app/admin/route_modules/wallet_admin.py#L318-L351)
- [templates/wallet/admin/financial_controller.html:473-500](file://templates/wallet/admin/financial_controller.html#L473-L500)

## Architecture Overview
Administrative operations flow through role-gated routes and APIs into services that enforce RBAC, validation, idempotency, and audit logging. Reconciliation is executed as a scheduled task and can be triggered manually from the admin UI.

```mermaid
sequenceDiagram
participant AdminUI as "Admin UI / Routes"
participant AdminAPI as "Wallet Admin API"
participant WalletAPI as "Wallet Public API"
participant Service as "WalletService / ReconciliationService"
participant DB as "Database"
AdminUI->>AdminAPI : "GET /api/admin/wallet/regulator/dashboard"
AdminAPI->>DB : "Aggregate stats"
DB-->>AdminAPI : "Stats"
AdminAPI-->>AdminUI : "JSON response"
AdminUI->>AdminAPI : "POST /api/admin/wallet/compliance/freeze-account"
AdminAPI->>DB : "Update AccountModel.is_frozen"
DB-->>AdminAPI : "Success"
AdminAPI-->>AdminUI : "Confirmation"
WalletAPI->>Service : "deposit(user_id, amount, currency, idempotency_key)"
Service->>DB : "Post ledger entries, update volumes"
DB-->>Service : "Committed"
Service-->>WalletAPI : "Result"
WalletAPI-->>AdminUI : "Response"
RT["Celery Task"]->>Service : "run_daily_reconciliation()"
Service->>DB : "Compare ledger vs transaction balances"
DB-->>Service : "Results"
Service-->>RT : "Run summary + issues"
```

**Diagram sources**
- [app/wallet/api/admin_api.py:44-203](file://app/wallet/api/admin_api.py#L44-L203)
- [app/wallet/api/wallet_api.py:556-692](file://app/wallet/api/wallet_api.py#L556-L692)
- [app/wallet/services/reconciliation_service.py:23-82](file://app/wallet/services/reconciliation_service.py#L23-L82)
- [app/tasks/reconcile.py:18-42](file://app/tasks/reconcile.py#L18-L42)

## Detailed Component Analysis

### Admin Web Routes (User Management and Commissions)
- User lifecycle: verify, activate, deactivate, suspend, delete, promote, demote, bulk verify/activate/deactivate, resend activation, sign-in-as, stop impersonating.
- Tenure-based protections and approval requirements for sensitive actions.
- Commission listing and marking paid.

```mermaid
flowchart TD
Start(["Admin Action"]) --> CheckRole["Check admin_required / require_role"]
CheckRole --> |Pass| LookupUser["Lookup by public_id"]
LookupUser --> TenureCheck{"Tenure-based protection?"}
TenureCheck --> |Yes| Block["Block action with reason"]
TenureCheck --> |No| PerformAction["Perform action (verify/activate/suspend/delete...)"]
PerformAction --> AuditLog["Audit log and flash message"]
AuditLog --> Redirect["Redirect to manage_users"]
Block --> Redirect
```

**Diagram sources**
- [app/admin/routes.py:309-800](file://app/admin/routes.py#L309-L800)

**Section sources**
- [app/admin/routes.py:309-800](file://app/admin/routes.py#L309-L800)

### Wallet Admin APIs (Compliance, Auditor, Regulator, System Admin)
- Regulator dashboard and transaction search.
- Auditor reconciliation endpoint verifying debits equal credits.
- Compliance freeze/thaw account operations.
- System health and payment provider status.
- Payout listing and processing (approve/reject/mark_paid).
- Fraud alerts listing and review.
- Wallet listing and manual adjustment requests/approval/rejection.

```mermaid
classDiagram
class AdminAPI {
+regulator_dashboard()
+regulator_transaction_search()
+generate_str()
+auditor_reconciliation()
+compliance_freeze_account()
+compliance_thaw_account()
+system_payment_providers()
+system_health()
+admin_list_payouts()
+admin_process_payout()
+list_fraud_alerts()
+review_fraud_alert()
+list_wallets()
+admin_wallet_adjustment()
+list_adjustment_requests()
+approve_adjustment_request()
+reject_adjustment_request()
}
```

**Diagram sources**
- [app/wallet/api/admin_api.py:44-635](file://app/wallet/api/admin_api.py#L44-L635)

**Section sources**
- [app/wallet/api/admin_api.py:44-635](file://app/wallet/api/admin_api.py#L44-L635)

### Wallet Public APIs (Client-Facing Operations)
- Wallet creation, recipient resolution, balance query, deposit, withdrawal.
- Idempotency keys, CSRF validation, rate limiting, frozen wallet checks.
- Internal ID assertion and public payload sanitization.

```mermaid
sequenceDiagram
participant Client as "Client"
participant API as "Wallet Public API"
participant Svc as "WalletService"
participant DB as "Database"
Client->>API : "POST /api/wallet/deposit"
API->>API : "validate_csrf_token + limiter"
API->>Svc : "deposit(user_id, amount, currency, idempotency_key)"
Svc->>DB : "Create tx, post ledger entries"
DB-->>Svc : "Committed"
Svc-->>API : "Result"
API-->>Client : "Success JSON"
```

**Diagram sources**
- [app/wallet/api/wallet_api.py:556-692](file://app/wallet/api/wallet_api.py#L556-L692)

**Section sources**
- [app/wallet/api/wallet_api.py:319-800](file://app/wallet/api/wallet_api.py#L319-L800)

### Reconciliation Process
- Scheduled Celery task triggers daily reconciliation.
- Service compares ledger balance vs transaction-derived balance per account.
- Records run and issues; notifies on mismatches.

```mermaid
flowchart TD
Start(["Daily Reconciliation"]) --> CreateRun["Create ReconciliationRun"]
CreateRun --> IterateAccounts["Iterate Accounts"]
IterateAccounts --> LedgerBal["Compute ledger balance"]
LedgerBal --> TxBal["Compute transaction balance"]
TxBal --> Compare{"Ledger == Tx?"}
Compare --> |No| RecordIssue["Record ReconciliationIssue"]
Compare --> |Yes| NextAccount["Next Account"]
RecordIssue --> NextAccount
NextAccount --> Complete["Mark run completed"]
Complete --> Alert{"Mismatches?"}
Alert --> |Yes| Notify["notify_reconciliation_alert"]
Alert --> |No| End(["Done"])
Notify --> End
```

**Diagram sources**
- [app/wallet/services/reconciliation_service.py:23-82](file://app/wallet/services/reconciliation_service.py#L23-L82)
- [app/tasks/reconcile.py:18-42](file://app/tasks/reconcile.py#L18-L42)

**Section sources**
- [app/wallet/services/reconciliation_service.py:14-146](file://app/wallet/services/reconciliation_service.py#L14-L146)
- [app/tasks/reconcile.py:18-42](file://app/tasks/reconcile.py#L18-L42)

### Wallet Admin UI Reconciliation
- Admin UI route loads reconciliation data and allows processing for a specific date.

```mermaid
sequenceDiagram
participant Admin as "Admin UI"
participant Route as "wallet_admin.py"
participant Svc as "WalletService"
Admin->>Route : "GET /wallet-admin/reconciliation"
Route->>Svc : "get_reconciliation_data()"
Svc-->>Route : "Data"
Route-->>Admin : "Render template"
Admin->>Route : "POST /wallet-admin/reconciliation/process"
Route->>Svc : "process_reconciliation(date, processed_by)"
Svc-->>Route : "Result"
Route-->>Admin : "Flash message + redirect"
```

**Diagram sources**
- [app/admin/route_modules/wallet_admin.py:318-351](file://app/admin/route_modules/wallet_admin.py#L318-L351)

**Section sources**
- [app/admin/route_modules/wallet_admin.py:318-351](file://app/admin/route_modules/wallet_admin.py#L318-L351)

### Reporting Capabilities
- Auditor reconciliation report verifies balanced debits and credits across ledger entries.
- STR generation endpoint for suspicious transaction reports.
- Payout listing and processing provide operational visibility.
- Fraud alerts listing and review support compliance workflows.

**Section sources**
- [app/wallet/api/admin_api.py:157-203](file://app/wallet/api/admin_api.py#L157-L203)
- [app/wallet/api/admin_api.py:312-410](file://app/wallet/api/admin_api.py#L312-L410)
- [app/wallet/api/admin_api.py:415-486](file://app/wallet/api/admin_api.py#L415-L486)

### Operational Controls
- Transaction limits: Per-action ceilings derived from regulatory limits and operational config; effective daily limit uses min(regulatory, operational).
- Account restrictions: Freeze/thaw via compliance endpoints; frozen wallet check decorator blocks operations.
- Emergency procedures: Approval workflows for adjustments; tenure-based protections for destructive actions; admin-only endpoints.

```mermaid
flowchart TD
LimitStart["Per-Transaction Limit Check"] --> GetReg["Get regulatory limits"]
GetReg --> GetOp["Get operational config"]
GetOp --> Effective["Effective = min(regulatory, operational)"]
Effective --> Decision{"Amount <= Effective?"}
Decision --> |Yes| Proceed["Allow operation"]
Decision --> |No| Block["Reject with LIMIT_EXCEEDED"]
```

**Diagram sources**
- [tests/test_wallet_authorization_limits.py:205-230](file://tests/test_wallet_authorization_limits.py#L205-L230)

**Section sources**
- [tests/test_wallet_authorization_limits.py:205-230](file://tests/test_wallet_authorization_limits.py#L205-L230)
- [app/wallet/api/wallet_api.py:55-69](file://app/wallet/api/wallet_api.py#L55-L69)
- [app/wallet/api/admin_api.py:207-276](file://app/wallet/api/admin_api.py#L207-L276)

### Examples of Administrative Workflows
- Freezing an account for compliance reasons:
  - POST /api/admin/wallet/compliance/freeze-account with account_id and reason.
- Processing payouts:
  - GET /api/admin/wallet/payouts to list; POST /api/admin/wallet/payouts/{id}/process with action approve/reject/mark_paid.
- Generating STR reports:
  - POST /api/admin/wallet/regulator/reports/str with country_code and days.
- Running reconciliation:
  - Trigger Celery task or use admin UI route to process reconciliation for a date.

**Section sources**
- [app/wallet/api/admin_api.py:207-276](file://app/wallet/api/admin_api.py#L207-L276)
- [app/wallet/api/admin_api.py:312-410](file://app/wallet/api/admin_api.py#L312-L410)
- [app/wallet/api/admin_api.py:157-174](file://app/wallet/api/admin_api.py#L157-L174)
- [app/admin/route_modules/wallet_admin.py:334-351](file://app/admin/route_modules/wallet_admin.py#L334-L351)

## Dependency Analysis
- Admin web routes depend on identity models and auth decorators for RBAC and tenure checks.
- Wallet admin APIs depend on wallet models, services, and compliance/reporting utilities.
- Reconciliation depends on ledger and transaction models and notifications.
- Public wallet APIs depend on validators, services, and rate limiting.

```mermaid
graph LR
AR["app/admin/routes.py"] --> IAM["Identity Models"]
AR --> Auth["Auth Decorators"]
AA["app/wallet/api/admin_api.py"] --> WM["Wallet Models"]
AA --> WS["Wallet Services"]
WA["app/wallet/api/wallet_api.py"] --> WV["Wallet Validators"]
WA --> WS
RS["app/wallet/services/reconciliation_service.py"] --> LM["Ledger/Transaction Models"]
RT["app/tasks/reconcile.py"] --> RS
```

**Diagram sources**
- [app/admin/routes.py:1-120](file://app/admin/routes.py#L1-L120)
- [app/wallet/api/admin_api.py:1-60](file://app/wallet/api/admin_api.py#L1-L60)
- [app/wallet/api/wallet_api.py:1-60](file://app/wallet/api/wallet_api.py#L1-L60)
- [app/wallet/services/reconciliation_service.py:1-40](file://app/wallet/services/reconciliation_service.py#L1-L40)
- [app/tasks/reconcile.py:1-42](file://app/tasks/reconcile.py#L1-L42)

**Section sources**
- [app/admin/routes.py:1-120](file://app/admin/routes.py#L1-L120)
- [app/wallet/api/admin_api.py:1-60](file://app/wallet/api/admin_api.py#L1-L60)
- [app/wallet/api/wallet_api.py:1-60](file://app/wallet/api/wallet_api.py#L1-L60)
- [app/wallet/services/reconciliation_service.py:1-40](file://app/wallet/services/reconciliation_service.py#L1-L40)
- [app/tasks/reconcile.py:1-42](file://app/tasks/reconcile.py#L1-L42)

## Performance Considerations
- Reconciliation scans all accounts and computes sums; ensure indexes on account_id, currency, entry_type, and transaction fields to reduce overhead.
- Use pagination and filters on admin endpoints to avoid large result sets.
- Rate limiting on deposit/withdraw protects backend under load.
- Avoid exposing internal IDs in responses; sanitize payloads to minimize data exposure.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Reconciliation mismatches:
  - Review ReconciliationRun and ReconciliationIssue records; investigate drift between ledger and transaction balances.
- Frozen wallet errors:
  - Ensure compliance freeze/thaw was applied correctly; check frozen_reason and frozen_at fields.
- Limit exceeded errors:
  - Verify regulatory and operational limits; confirm effective limit calculation.
- CSRF and idempotency:
  - Ensure X-CSRF-Token header present and unique X-Idempotency-Key provided for state-changing operations.

**Section sources**
- [app/wallet/services/reconciliation_service.py:23-82](file://app/wallet/services/reconciliation_service.py#L23-L82)
- [app/wallet/api/wallet_api.py:55-69](file://app/wallet/api/wallet_api.py#L55-L69)
- [app/wallet/api/wallet_api.py:556-692](file://app/wallet/api/wallet_api.py#L556-L692)

## Conclusion
The administrative tools provide comprehensive wallet management, compliance enforcement, auditor/regulator oversight, and robust reconciliation. RBAC, audit logging, and operational controls ensure secure and compliant operations. Reconciliation aligns internal records with transaction history, while admin APIs enable freezing/thawing accounts, processing payouts, generating reports, and managing fraud alerts. Operational best practices include enforcing limits, using idempotency and CSRF, and leveraging tenure-based protections for sensitive actions.

[No sources needed since this section summarizes without analyzing specific files]