# Context Switcher UI Component

<cite>
**Referenced Files in This Document**
- [workspace_context_switcher.html](file://templates/components/workspace_context_switcher.html)
- [base_user_dashboard.html](file://templates/user/base_user_dashboard.html)
- [context.py](file://app/auth/context.py)
- [routes.py](file://app/auth/routes.py)
- [__init__.py](file://app/__init__.py)
- [workspace-context-switcher.css](file://static/css/global/workspace-context-switcher.css)
- [shell.css](file://static/css/modules/user/shell.css)
- [test_auth_context.py](file://tests/test_auth_context.py)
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
This document explains the context switcher UI component used to switch between operating contexts such as personal, organization, event, driver, accommodation host, and platform workspaces. It covers the HTML template structure, JavaScript interactions, CSS styling, server-side context resolution, and integration patterns across multiple user interfaces including the personal dashboard, organization workspace, event management, and platform administration panels. It also documents behavior for multiple contexts of the same type, validation errors, keyboard navigation, responsive design, accessibility, and customization guidance.

## Project Structure
The context switcher is implemented through a combination of:
- A reusable Jinja macro that renders a form-based dropdown menu of available contexts.
- An inline shell header variant used by the personal dashboard.
- Server-side context enumeration and switching logic.
- Global and module-specific CSS for layout, variants, and responsive behavior.

```mermaid
graph TB
subgraph "Templates"
A["workspace_context_switcher.html"]
B["base_user_dashboard.html"]
end
subgraph "Server"
C["app/auth/context.py"]
D["app/auth/routes.py"]
E["app/__init__.py"]
end
subgraph "Styles"
F["static/css/global/workspace-context-switcher.css"]
G["static/css/modules/user/shell.css"]
end
A --> C
B --> C
A --> D
B --> D
E --> C
A --> F
B --> G
```

**Diagram sources**
- [workspace_context_switcher.html:1-27](file://templates/components/workspace_context_switcher.html#L1-L27)
- [base_user_dashboard.html:90-133](file://templates/user/base_user_dashboard.html#L90-L133)
- [context.py:580-779](file://app/auth/context.py#L580-L779)
- [routes.py:1555-1575](file://app/auth/routes.py#L1555-L1575)
- [__init__.py:2149-2220](file://app/__init__.py#L2149-L2220)
- [workspace-context-switcher.css:1-141](file://static/css/global/workspace-context-switcher.css#L1-L141)
- [shell.css:222-402](file://static/css/modules/user/shell.css#L222-L402)

**Section sources**
- [workspace_context_switcher.html:1-27](file://templates/components/workspace_context_switcher.html#L1-L27)
- [base_user_dashboard.html:90-133](file://templates/user/base_user_dashboard.html#L90-L133)
- [context.py:580-779](file://app/auth/context.py#L580-L779)
- [routes.py:1555-1575](file://app/auth/routes.py#L1555-L1575)
- [__init__.py:2149-2220](file://app/__init__.py#L2149-L2220)
- [workspace-context-switcher.css:1-141](file://static/css/global/workspace-context-switcher.css#L1-L141)
- [shell.css:222-402](file://static/css/modules/user/shell.css#L222-L402)

## Core Components
- Reusable macro: Renders a details/summary control with a list of POST forms, one per context. Each form submits type, public_id (when present), role, and CSRF token to the context switch endpoint. The selected context is visually highlighted and marked with aria-current.
- Personal dashboard shell: Provides an avatar toggle button and a panel containing a listbox of options. Options include icons based on context type, labels, roles, and selection state. The panel is controlled via data attributes and a dedicated shell script.
- Server-side context API: Enumerates eligible contexts, validates requests, switches session-scoped active context, resolves default landing URLs, and handles ambiguous multi-workspace scenarios safely.
- Styles: Global styles define the dropdown menu, option states, drawer and desktop variants, and responsive rules. Module-level styles handle the personal dashboard panel visibility and transitions.

Key responsibilities:
- Rendering: Templates iterate over available_contexts and render labels, roles, and selection indicators.
- Interaction: Forms submit to auth.switch_context; the dashboard shell uses JS to open/close the panel and trigger selection.
- Validation: Server validates requested context against eligible descriptors and raises an error when invalid or ambiguous.
- Styling: CSS provides accessible focus states, hover effects, current indicator, and mobile-friendly constraints.

**Section sources**
- [workspace_context_switcher.html:1-27](file://templates/components/workspace_context_switcher.html#L1-L27)
- [base_user_dashboard.html:90-133](file://templates/user/base_user_dashboard.html#L90-L133)
- [context.py:580-779](file://app/auth/context.py#L580-L779)
- [workspace-context-switcher.css:1-141](file://static/css/global/workspace-context-switcher.css#L1-L141)
- [shell.css:222-402](file://static/css/modules/user/shell.css#L222-L402)

## Architecture Overview
The context switcher integrates templates, client scripts, and server services into a cohesive workflow.

```mermaid
sequenceDiagram
participant User as "User"
participant Template as "Template<br/>workspace_context_switcher.html"
participant Shell as "Shell Script<br/>dashboard-shell.js"
participant Route as "auth.switch_context"
participant Service as "context.py"
participant Session as "Flask Session"
User->>Template : Click context option
alt Macro path
Template->>Route : POST {type, public_id?, role, csrf_token}
else Dashboard shell path
User->>Shell : Open panel / select option
Shell->>Route : POST {type, public_id?, role, csrf_token}
end
Route->>Service : validate_context()
Service-->>Route : Descriptor or None
alt Valid
Route->>Session : Write active_context_type/id/role
Route-->>User : Redirect to workspace URL
else Invalid
Route-->>User : Error response
end
```

**Diagram sources**
- [workspace_context_switcher.html:1-27](file://templates/components/workspace_context_switcher.html#L1-L27)
- [base_user_dashboard.html:90-133](file://templates/user/base_user_dashboard.html#L90-L133)
- [routes.py:1555-1575](file://app/auth/routes.py#L1555-L1575)
- [context.py:613-656](file://app/auth/context.py#L613-L656)

## Detailed Component Analysis

### Reusable Workspace Context Switcher Macro
The macro renders a compact details/summary control with a menu of selectable contexts. Each option is a form posting to the context switch endpoint. The macro:
- Requires authentication and more than one available context.
- Displays the active label or defaults to “Personal”.
- Marks the currently selected option using aria-current and a visual class.
- Submits type, optional public_id, role, and CSRF token.

Customization points:
- Variant parameter allows different layouts (e.g., drawer or desktop).
- CSS classes can be extended for branding or layout adjustments.
- The macro is safe for embedding in any authenticated page.

Accessibility:
- Uses details/summary semantics.
- Menu has an aria-label.
- Selected option sets aria-current.

Responsive behavior:
- Drawer and desktop variants are styled separately.
- Maximum width and height constrain overflow on small screens.

**Section sources**
- [workspace_context_switcher.html:1-27](file://templates/components/workspace_context_switcher.html#L1-L27)
- [workspace-context-switcher.css:1-141](file://static/css/global/workspace-context-switcher.css#L1-L141)

### Personal Dashboard Shell Switcher
The personal dashboard includes a header action with an avatar toggle and a panel listing available contexts. Features:
- Toggle button exposes aria-expanded and controls the panel.
- Panel contains a listbox with role-based icons and labels.
- Data attributes carry switch URL and CSRF token for the shell script.
- Selection updates aria-selected and highlights the active option.

JavaScript interaction:
- The shell script opens/closes the panel and triggers selection.
- On selection, it posts to the configured switch URL with the selected context payload.

Mobile considerations:
- Panel visibility toggles via hidden attribute and CSS.
- Focus management should be handled by the shell script to move focus into the panel when opened.

**Section sources**
- [base_user_dashboard.html:90-133](file://templates/user/base_user_dashboard.html#L90-L133)
- [shell.css:222-402](file://static/css/modules/user/shell.css#L222-L402)

### Server-Side Context Resolution and Switching
Context enumeration and switching are centralized:
- get_available_contexts(user) returns eligible contexts in stable order, deduplicating by type/public_id/role and filtering out non-operational platform personas.
- validate_context(user, requested) normalizes input and verifies eligibility.
- switch_context(user, requested) persists the active context in the session and returns the descriptor.
- resolve_default_context(user) selects the highest-priority eligible context and its landing URL.
- resolve_request_context(user, context_type, ...) enforces single-match semantics for ambiguous types like organisation or driver.

Ambiguity handling:
- When multiple contexts of the same type exist (e.g., multiple organisations), automatic resolution refuses to guess and requires explicit selection from the UI.

Error handling:
- Invalid or unassigned requests raise a context switch error, which routes should surface as a user-facing error.

Workspace URL mapping:
- Canonical landing endpoints are resolved per context type and role, with special handling for organisation slugs and event identifiers.

```mermaid
flowchart TD
Start(["Switch Request"]) --> Normalize["Normalize request<br/>ContextRequest.from_value()"]
Normalize --> Validate{"validate_context()"}
Validate --> |Invalid| Error["Raise ContextSwitchError"]
Validate --> |Valid| Persist["Write session keys:<br/>active_context_type/id/role"]
Persist --> ReturnDesc["Return ContextDescriptor"]
ReturnDesc --> Landing["Resolve workspace_url"]
Landing --> End(["Redirect to workspace"])
Error --> End
```

**Diagram sources**
- [context.py:28-98](file://app/auth/context.py#L28-L98)
- [context.py:587-656](file://app/auth/context.py#L587-L656)
- [context.py:154-200](file://app/auth/context.py#L154-L200)

**Section sources**
- [context.py:587-656](file://app/auth/context.py#L587-L656)
- [context.py:685-721](file://app/auth/context.py#L685-L721)
- [context.py:746-779](file://app/auth/context.py#L746-L779)
- [context.py:154-200](file://app/auth/context.py#L154-L200)

### Integration Patterns Across Interfaces
- Personal dashboard: Uses the shell header switcher with a listbox pattern and shell script-driven selection.
- Organization workspace: Available contexts include the user’s organizations; selection posts to the switch endpoint and redirects to org.org_dashboard with the resolved slug.
- Event management: Event contexts appear when eligible; selection redirects to events.organizer_dashboard with the event identifier.
- Platform administration: Platform roles map to admin dashboards; default context resolution picks the highest-priority platform role when available.

Global template injection:
- Application hooks inject active_context and available_contexts into templates, ensuring consistent rendering across pages.

**Section sources**
- [base_user_dashboard.html:90-133](file://templates/user/base_user_dashboard.html#L90-L133)
- [__init__.py:2149-2220](file://app/__init__.py#L2149-L2220)
- [__init__.py:2609-2656](file://app/__init__.py#L2609-L2656)
- [context.py:154-200](file://app/auth/context.py#L154-L200)

### Keyboard Navigation and Accessibility
- Macro: Uses details/summary for native keyboard support; selected option sets aria-current.
- Dashboard shell: Toggle button uses aria-expanded and aria-controls; panel uses role="listbox" and options use role="option" with aria-selected.
- Focus management: Ensure the shell script moves focus into the panel on open and restores focus on close.
- Screen readers: Labels and roles provide clear context; avoid relying solely on color for selection state.

**Section sources**
- [workspace_context_switcher.html:1-27](file://templates/components/workspace_context_switcher.html#L1-L27)
- [base_user_dashboard.html:90-133](file://templates/user/base_user_dashboard.html#L90-L133)

### Responsive Design Considerations
- Dropdown menu constrains width and height to fit small screens and scrolls vertically when needed.
- Drawer variant stacks content within a bordered card for mobile-first layouts.
- Desktop variant hides on narrow viewports; a separate desktop-only control can be shown.
- Avoid fixed widths that exceed viewport; rely on max-width and vw units.

**Section sources**
- [workspace-context-switcher.css:1-141](file://static/css/global/workspace-context-switcher.css#L1-L141)

### Customization Examples
- Add a new variant: Pass variant='drawer' or 'desktop' to the macro and extend CSS accordingly.
- Branding: Override CSS variables for colors and borders to match theme tokens.
- Icons: Extend icon mapping in the dashboard shell to reflect new context types.
- Layout: Wrap the macro in your own container to align with existing navigation patterns.

[No sources needed since this section provides general guidance]

### Behavior With Multiple Contexts of the Same Type
When a user has multiple contexts of the same type (for example, multiple organizations or drivers):
- Enumeration includes all eligible descriptors.
- Automatic resolution refuses ambiguity; users must explicitly choose from the switcher.
- The UI marks the currently selected context and prevents guessing.

Validation ensures only assigned contexts are accepted; invalid selections raise an error.

**Section sources**
- [context.py:587-610](file://app/auth/context.py#L587-L610)
- [context.py:685-721](file://app/auth/context.py#L685-L721)
- [test_auth_context.py:333-352](file://tests/test_auth_context.py#L333-L352)

### Context Validation Errors
- If the requested context is not eligible or malformed, validation fails.
- The switch service raises a context switch error.
- Routes should catch and return a user-facing error without changing the session.

**Section sources**
- [context.py:613-656](file://app/auth/context.py#L613-L656)

## Dependency Analysis
The component depends on:
- Templates for rendering and user interaction.
- Server-side context services for enumeration, validation, and persistence.
- CSS for layout, variants, and responsive behavior.
- Application hooks for injecting context data into templates.

```mermaid
graph LR
T1["workspace_context_switcher.html"] --> S1["context.py"]
T2["base_user_dashboard.html"] --> S1
T1 --> R1["routes.py"]
T2 --> R1
S1 --> S2["session"]
R1 --> S1
A1["__init__.py"] --> S1
T1 --> C1["workspace-context-switcher.css"]
T2 --> C2["shell.css"]
```

**Diagram sources**
- [workspace_context_switcher.html:1-27](file://templates/components/workspace_context_switcher.html#L1-L27)
- [base_user_dashboard.html:90-133](file://templates/user/base_user_dashboard.html#L90-L133)
- [context.py:587-656](file://app/auth/context.py#L587-L656)
- [routes.py:1555-1575](file://app/auth/routes.py#L1555-L1575)
- [__init__.py:2149-2220](file://app/__init__.py#L2149-L2220)
- [workspace-context-switcher.css:1-141](file://static/css/global/workspace-context-switcher.css#L1-L141)
- [shell.css:222-402](file://static/css/modules/user/shell.css#L222-L402)

**Section sources**
- [workspace_context_switcher.html:1-27](file://templates/components/workspace_context_switcher.html#L1-L27)
- [base_user_dashboard.html:90-133](file://templates/user/base_user_dashboard.html#L90-L133)
- [context.py:587-656](file://app/auth/context.py#L587-L656)
- [routes.py:1555-1575](file://app/auth/routes.py#L1555-L1575)
- [__init__.py:2149-2220](file://app/__init__.py#L2149-L2220)
- [workspace-context-switcher.css:1-141](file://static/css/global/workspace-context-switcher.css#L1-L141)
- [shell.css:222-402](file://static/css/modules/user/shell.css#L222-L402)

## Performance Considerations
- Keep available_contexts minimal by filtering ineligible contexts server-side.
- Avoid heavy queries inside template loops; precompute labels and roles.
- Use CSS variables for theming to reduce style recalculation.
- Debounce rapid clicks if client-side scripts perform additional actions before submission.
- Prefer form submissions over AJAX where possible to leverage CSRF protection natively.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Switcher does not appear:
  - Ensure the user is authenticated and has more than one available context.
  - Verify that available_contexts is injected into the template context.
- Selection has no effect:
  - Confirm the switch endpoint receives type, public_id (if applicable), role, and a valid CSRF token.
  - Check that validate_context returns a descriptor; otherwise, an error will be raised.
- Ambiguous workspace:
  - If multiple contexts of the same type exist, automatic resolution refuses to guess; require explicit selection.
- Mobile layout issues:
  - Ensure the panel respects max-width/max-height and scrolls when necessary.
  - Confirm the desktop variant is hidden on small screens.
- Accessibility problems:
  - Verify aria-expanded, aria-controls, role="listbox", role="option", and aria-selected are set correctly.
  - Ensure focus moves into the panel when opened and returns on close.

**Section sources**
- [workspace_context_switcher.html:1-27](file://templates/components/workspace_context_switcher.html#L1-L27)
- [base_user_dashboard.html:90-133](file://templates/user/base_user_dashboard.html#L90-L133)
- [context.py:613-656](file://app/auth/context.py#L613-L656)
- [workspace-context-switcher.css:1-141](file://static/css/global/workspace-context-switcher.css#L1-L141)
- [shell.css:222-402](file://static/css/modules/user/shell.css#L222-L402)

## Conclusion
The context switcher provides a secure, accessible, and responsive way to operate across multiple contexts. It combines a simple template macro and a dashboard shell pattern with robust server-side validation and canonical URL resolution. By following the integration, accessibility, and responsive guidelines here, teams can customize the component for personal dashboards, organization workspaces, event management, and platform administration while maintaining safety and usability.