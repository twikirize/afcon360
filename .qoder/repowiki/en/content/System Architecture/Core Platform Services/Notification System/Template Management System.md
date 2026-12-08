# Template Management System

<cite>
**Referenced Files in This Document**
- [template_loader.py](file://app/notifications/template_loader.py)
- [models.py](file://app/notifications/models.py)
- [services.py](file://app/notifications/services.py)
- [email.py](file://app/notifications/channel_handlers/email.py)
- [mock_data.py](file://app/notifications/mock_data.py)
- [README.md](file://app/notifcations/README.md)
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
This document explains the notification template management system with a focus on template rendering and customization. It covers the template loader architecture, Jinja2 integration, context variable handling, channel-based organization, localization support, dynamic content insertion, caching and versioning strategies, testing approaches, and security considerations for template execution and user-generated content.

## Project Structure
The notification templates are organized by channel under a shared root:
- Channel folders: email, sms, push
- File naming convention: {type}.{extension} where extension is html for email and txt for sms/push
- The model resolves the path as "{channel}/{type}.html" for email and "{channel}/{type}.txt" otherwise

```mermaid
graph TB
subgraph "Templates Root"
T["templates/notifications"]
E["email/"]
S["sms/"]
P["push/"]
end
T --> E
T --> S
T --> P
E --> E1["booking_confirmation.html"]
E --> E2["system_alert.html"]
S --> S1["booking_confirmation.txt"]
S --> S2["system_alert.txt"]
P --> P1["booking_confirmation.json"]
P --> P2["system_alert.json"]
```

[No sources needed since this diagram shows conceptual structure]

**Section sources**
- [models.py:357-377](file://app/notifications/models.py#L357-L377)

## Core Components
- TemplateLoader: A thin wrapper around Jinja2 Environment that loads templates from the filesystem and renders them with autoescaping enabled for HTML/XML.
- NotificationTemplate: A database-backed template record that computes the template path based on channel and type, then delegates rendering to TemplateLoader.
- NotificationService: Orchestrates delivery and integrates with channel handlers; it also imports and uses the shared template_loader instance.

Key responsibilities:
- TemplateLoader: isolate Jinja2 configuration, provide a single render entry point, and include a safe fallback when a template file is missing.
- NotificationTemplate.render(): build the correct template path per channel/type and call TemplateLoader.
- Services integration: ensure consistent usage across channels and modules.

**Section sources**
- [template_loader.py:1-27](file://app/notifications/template_loader.py#L1-L27)
- [models.py:357-377](file://app/notifications/models.py#L357-L377)
- [services.py:1-40](file://app/notifications/services.py#L1-L40)

## Architecture Overview
The template rendering pipeline connects the domain model (NotificationTemplate) to the Jinja2 engine via TemplateLoader, which is used by both models and channel handlers.

```mermaid
sequenceDiagram
participant Caller as "Caller"
participant Model as "NotificationTemplate"
participant Loader as "TemplateLoader"
participant Jinja as "Jinja2 Environment"
participant FS as "Filesystem"
Caller->>Model : render(context)
Model->>Loader : render_template(path, context)
Loader->>Jinja : get_template(path)
Jinja->>FS : load template file
FS-->>Jinja : template source
Jinja-->>Loader : compiled template
Loader->>Jinja : render(**context)
Jinja-->>Loader : rendered string
Loader-->>Model : rendered string
Model-->>Caller : rendered string
```

**Diagram sources**
- [template_loader.py:8-27](file://app/notifications/template_loader.py#L8-L27)
- [models.py:369-374](file://app/notifications/models.py#L369-L374)

## Detailed Component Analysis

### TemplateLoader
- Purpose: Provide a centralized, secure, and configurable Jinja2 environment for notifications.
- Configuration:
  - Autoescape enabled for HTML and XML to mitigate XSS risks.
  - FileSystemLoader rooted at templates/notifications.
- Rendering:
  - Attempts to load and render the requested template path.
  - On any exception, returns a safe fallback string containing the context rather than crashing.

Security notes:
- Autoescaping reduces risk of injecting unsafe HTML.
- Fallback avoids leaking stack traces or failing loudly when templates are missing.

Optimization opportunities:
- Cache compiled templates if high throughput is required.
- Pre-warm frequently used templates at startup.

**Section sources**
- [template_loader.py:1-27](file://app/notifications/template_loader.py#L1-L27)

### NotificationTemplate
- Purpose: Store reusable templates per type and channel, including subject and optional HTML body variants.
- Path resolution:
  - For email: "{channel}/{type}.html"
  - For other channels: "{channel}/{type}.txt"
- Rendering:
  - Delegates to TemplateLoader.render_template with the computed path and context.

Versioning strategy:
- Use type names that encode versions (for example, booking_confirmed_v2).
- Keep legacy rows active during migration and switch callers gradually.

Localization:
- Extend type names with locale suffixes (for example, booking_confirmed.en) and maintain per-locale files.

Testing:
- Validate that each expected channel/type pair has a corresponding file.
- Assert rendered output contains expected variables.

**Section sources**
- [models.py:357-377](file://app/notifications/models.py#L357-L377)

### NotificationService Integration
- Imports and uses the shared template_loader instance.
- Coordinates channel selection, preferences, and delivery while ensuring templates are rendered consistently.

Channel handler usage:
- Email handler references template rendering paths and may use direct template access for specific flows.

**Section sources**
- [services.py:1-40](file://app/notifications/services.py#L1-L40)
- [email.py:40-60](file://app/notifications/channel_handlers/email.py#L40-L60)

### Context Variables and Dynamic Content
- Context is passed as a dictionary into TemplateLoader.render_template and exposed to Jinja2 templates.
- Recommended variables:
  - User profile fields (name, email, phone)
  - Business entities (booking, event, transaction)
  - Links and deep links
  - Locale and formatting hints
- Conditional content:
  - Use Jinja2 conditionals to show/hide sections based on context flags.
  - Example patterns:
    - Show payment details only when present
    - Render different subjects for internal vs external recipients

Practical examples:
- Create a custom template for a new notification type by adding a file under the appropriate channel folder and referencing it via NotificationTemplate.type.
- Use variables like {{ user.name }}, {{ booking.id }}, and {{ link }} inside templates.
- Apply conditionals such as {% if booking.is_paid %}...{% endif %} to control dynamic sections.

[No sources needed since this section provides general guidance]

### Localization Support
- Organize templates by locale using type names with language suffixes (for example, booking_confirmed.en).
- Maintain separate files per locale under the same channel directory.
- Resolve locale from user context and pass it into the template context.

[No sources needed since this section provides general guidance]

### Template Caching and Versioning Strategies
- Caching:
  - Current implementation does not cache compiled templates. Consider enabling Jinja2’s built-in caching or an application-level cache for hot templates.
  - Pre-warm critical templates at startup to reduce first-render latency.
- Versioning:
  - Encode version in the template type name (for example, booking_confirmed_v2).
  - Migrate callers incrementally and keep old rows active until all consumers switch.
- Rollback:
  - Keep previous versions available and route traffic back by switching the type reference.

[No sources needed since this section provides general guidance]

### Testing Approaches
- Unit tests:
  - Instantiate NotificationTemplate with known values and assert render() returns expected strings.
  - Verify fallback behavior when a template file is missing.
- Integration tests:
  - Ensure channel handlers can render templates without errors.
  - Validate that autoescaping works for user-provided content.
- Mock data:
  - Seed helper utilities can render arbitrary template strings for tests.

**Section sources**
- [mock_data.py:700-720](file://app/notifications/mock_data.py#L700-L720)

### Security Considerations
- Autoescaping:
  - Enabled for HTML and XML to prevent XSS.
- Input sanitization:
  - Avoid passing raw user input directly into templates without escaping; rely on autoescaping and avoid disabling it.
- Execution safety:
  - Do not enable dangerous Jinja2 features (for example, accessing Python objects) unless strictly necessary and reviewed.
- Secrets:
  - Never embed secrets in templates; pass only non-sensitive display values through context.

[No sources needed since this section provides general guidance]

## Dependency Analysis
The following diagram shows how components depend on each other during template rendering.

```mermaid
graph LR
Model["NotificationTemplate<br/>(models.py)"] --> Loader["TemplateLoader<br/>(template_loader.py)"]
Service["NotificationService<br/>(services.py)"] --> Loader
EmailHandler["Email Handler<br/>(channel_handlers/email.py)"] --> Loader
MockData["Mock Data Utilities<br/>(mock_data.py)"] --> Loader
```

**Diagram sources**
- [models.py:369-374](file://app/notifications/models.py#L369-L374)
- [template_loader.py:8-27](file://app/notifications/template_loader.py#L8-L27)
- [services.py:1-40](file://app/notifications/services.py#L1-L40)
- [email.py:40-60](file://app/notifications/channel_handlers/email.py#L40-L60)
- [mock_data.py:700-720](file://app/notifications/mock_data.py#L700-L720)

**Section sources**
- [models.py:357-377](file://app/notifications/models.py#L357-L377)
- [template_loader.py:1-27](file://app/notifications/template_loader.py#L1-L27)
- [services.py:1-40](file://app/notifications/services.py#L1-L40)
- [email.py:40-60](file://app/notifications/channel_handlers/email.py#L40-L60)
- [mock_data.py:700-720](file://app/notifications/mock_data.py#L700-L720)

## Performance Considerations
- First-render cost:
  - Without caching, each render compiles the template. For high-throughput scenarios, enable Jinja2 caching or pre-warm templates.
- I/O overhead:
  - FileSystemLoader reads from disk on every load if caching is disabled. Consider bundling templates or using a memory loader in tests.
- Context size:
  - Keep context minimal to reduce rendering time and memory usage.
- Fallback behavior:
  - The current fallback returns a simple string; ensure it does not mask real errors in production logs.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Template not found:
  - Verify the channel/type combination matches the file path convention.
  - Confirm the file exists under the correct channel folder.
- Empty or unexpected output:
  - Check that all required context keys are provided.
  - Inspect conditional blocks in templates to ensure they evaluate as expected.
- Autoescaping surprises:
  - If HTML appears escaped, confirm you intentionally want text output or use safe filters judiciously.
- Fallback message observed:
  - Indicates an exception during template loading/rendering; inspect logs for the underlying cause.

Operational tips:
- Add logging around template resolution and rendering to capture missing files or invalid context.
- Use seed helpers to validate that all referenced templates exist and render successfully.

**Section sources**
- [template_loader.py:19-25](file://app/notifications/template_loader.py#L19-L25)
- [mock_data.py:700-720](file://app/notifications/mock_data.py#L700-L720)

## Conclusion
The notification template management system centers on a small, secure, and extensible Jinja2 integration. NotificationTemplate defines the contract for channel-specific templates, while TemplateLoader provides a consistent rendering interface with autoescaping and a safe fallback. By organizing templates by channel, encoding versions and locales in type names, and adopting robust testing and caching strategies, teams can evolve notification content safely and efficiently.

[No sources needed since this section summarizes without analyzing specific files]