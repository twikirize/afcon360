> **CURRENT POLICY — 11 December 2026**
> This repository currently has 3 protected branches: `main`, `feat/native-user-app-integration-20261108`, and `feat/native-driver-app-integration-20261108`.
> Direct commits, force-pushes, and deletions to protected branches are forbidden. Changes must enter them through a pull request unless the explicit rules for that target say otherwise.
> All branch names, PR numbers, CI gates, and local-state descriptions below remain task-specific historical context; verify current repository policy before acting.

---
# AFCON360 React Native User App — Branch Constitution for Agents

**Effective:** 2026-11-23  
**Authority:** This document governs all agent work in the User app repository.  
**Repository:** `C:\Users\OBED\Desktop\afcon360-user-dev` (only)
**Consolidated:** 2026-11-27 — merged with the copy that was held in `C:\Users\OBED\Desktop\afcon360_app`, which contributed §8. This is now the single copy; that checkout no longer carries its own.
**Precedence:** where §3.2 and §8 name different commit targets, §8 governs, because it is the only flow that GitHub branch protection on the canonical branch permits.

---

## 1. Protected Branch Structure

| Role | Branch | Purpose |
|------|--------|---------|
| **Protected Baseline** | `main` | Website/backend integration destination. Force-pushes, deletions, and direct commits are blocked; native app files require the branch-boundary status check. |
| **Protected Baseline** | `feat/native-user-app-integration-20261108` | Native User integration destination. Force-pushes and deletions are blocked; changes enter through a PR. |
| **Protected Baseline** | `feat/native-driver-app-integration-20261108` | Native Driver integration destination. Force-pushes and deletions are blocked; changes enter through a PR. |
| **Task Working Branch** | `reconcile/user-local-files-20261121` | Historical retained branch for the reconciliation task. It is not the universal branch for every repository task. |
| **Historical Consolidation Route** | PR #128 | Historical PR from `reconcile/user-local-files-20261121` to `feat/native-user-app-integration-20261108`. PR #128 and its status are dated and must be verified rather than assumed current. |

Use an explicitly authorized task or `work/<feature-slug>-YYYYMMDD` branch for new work. Do not create or push branches outside the current task's scope.

---

## 2. Why This Structure Exists

| Problem | Solution |
|---------|----------|
| Multiple competing branches (`feat/native-mobile-apps-20261104`, `feat/native-user-app-integration-20261108`, `feat/user-offline-first-foundation-20261117`, etc.) caused confusion about integration targets | Each protected baseline now has an explicit role: `main`, Native User, or Native Driver |
| Work was fragmented across branches, hard to track | Use a single explicitly authorized task branch for the duration of one task |
| No clear merge gate | PR review and the required checks for the selected protected target are mandatory |
| Agents worked in wrong repo (`afcon360_app` instead of `afcon360-user-dev`) | This constitution locks workspace to `C:\Users\OBED\Desktop\afcon360-user-dev` |

---

## 3. Agent Rules — Mandatory

### 3.1 Workspace
```
ALWAYS work in: C:\Users\OBED\Desktop\afcon360-user-dev
NEVER enter:    C:\Users\OBED\Desktop\afcon360_app (or any other directory)
```

### 3.2 Protected Branch Rules
| Action | Rule |
|--------|------|
| **Current branch** | Use the branch explicitly assigned to the task. For this User reconciliation task, use `reconcile/user-local-files-20261121`; otherwise use a scoped `work/<feature-slug>-YYYYMMDD` branch. |
| **Commits** | Commit only to the current task branch. Never commit directly to a protected branch. |
| **Push** | Push only to `origin` for the current task branch. Never force-push or delete a protected branch. |
| **PR target** | Target the baseline that owns the change: `feat/native-user-app-integration-20261108` for Native User work, `feat/native-driver-app-integration-20261108` for Native Driver work, or `main` for website/backend work. |
| **Direct commits to protected branches** | **FORBIDDEN** — `main`, `feat/native-user-app-integration-20261108`, and `feat/native-driver-app-integration-20261108` are protected. |
| **Merge to protected branches** | Only through a PR after that target's required checks and human review pass. |

The 3 protected branches have distinct purposes and must not be used interchangeably. Do not assume PR #128 is the PR for a new task, and do not push another branch's changes into a protected branch outside the PR workflow.

### 3.3 Required CI Checks (must pass before PR merge)
| Check Job | Purpose |
|-----------|---------|
| Classify User changes — OTA or native rebuild | Change classification gate |
| Expo dependency and TypeScript checks | Static validation |
| Parse and lint mobile-workspace.yml | Workflow integrity |
| User pre-build backend integration and session-security tests | Backend contract |
| User APK — login, protected journeys, restore and logout | Core E2E (android-17) |
| Build or reuse local-first Metro User development-client APK | Artifact production |
| Qualify Metro, EAS fallback and startup on Android | Delivery qualification |

**Do not require** Android version matrix jobs (android-8.0, 9, 11, 12, 14, 15) — currently failing due to uninstall dialog differences.

### 3.4 Local Changes — Preserve
The working branch has **uncommitted changes** that are part of the development environment:
- **6 modified tracked files** (Metro auto-start, dependency updates, dev menu, etc.)
- **11 untracked files** (Metro scripts, connection screen, launchers, runtime state)

**Agents must never:**
- `git restore`, `git reset`, `git clean`, or `git stash` these files
- Delete or rename Metro/launcher scripts
- Commit them indiscriminately without review

### 3.5 Metro Development Environment
The local workspace runs a **live Metro + Flask + ADB reverse tunnel** stack:
- `metro_status.json` → `"status": "running", "port": 8081`
- `metro_trigger.json` → start trigger
- `start-all.ps1` / `start-all.bat` → orchestrators
- `launch-usb-dev.ps1` → USB ADB reverse + deep link

**Agents must not stop or disrupt** these services.

---

## 4. Current State (2026-11-23 — dated snapshot, not current state)

| Item | Status |
|------|--------|
| Local HEAD | `5f094a56` (aligned with `origin/reconcile/user-local-files-20261121`) |
| PR #128 | Open, draft, **MERGEABLE** — Android journey test in progress |
| Required checks | 7/7 passing (android-17); Android matrix partially failing |
| Backup | `C:\Users\OBED\Desktop\afcon360-user-dev-backup-20261123-140555` |

---

## 5. Agent Workflow — Standard Loop

```
1. cd to the checkout and run git status
2. Confirm the current task branch; use reconcile/user-local-files-20261121 only for that reconciliation task
3. Do authorized work on the explicitly assigned task branch
4. git add <specific files>       # Never 'git add .' blindly
5. git commit -m "type(scope): message"
6. git push origin <task-branch>
7. Open a PR targeting the branch that owns the change
8. Verify that target's required checks pass
9. Merge only when the PR checks and human review are complete
```

---

## 6. Escalation

| Situation | Action |
|-----------|--------|
| Unsure about branch/commit | **STOP** — ask human |
| CI check failing unexpectedly | Report exact job + logs; do not force merge |
| Need to change baseline rules | Human decision required |
| Local Metro/Flask broken | Report; do not `git clean` |

---

## 7. Quick Reference

| Command | Purpose |
|---------|---------|
| `git branch --show-current` | Confirm the explicitly assigned task branch |
| `git status --short` | See 6 modified + 11 untracked (expected) |
| `gh pr view <number> --repo twikirize/afcon360 --json statusCheckRollup` | Check the current PR gates |
| `cat metro_status.json` | Verify Metro running |

---

## 8. User APK Canonical Branch — PR Workflow (GitHub Branch Protection)

The User APK canonical branch is `feat/native-user-app-integration-20261108`.
GitHub branch protection on that branch requires changes to arrive via pull request.

**MANDATORY: agents must always create a pull request with a shareable link for human review and merge. Direct pushes to the canonical branch are blocked by branch protection.**

**Authorized workflow for agents:**

1. Create a temporary branch: `work/<feature-slug>-YYYYMMDD` (e.g. `work/user-tabs-docs-20261127`)
2. Commit changes to the temporary branch (use explicit `git add <files>`, not `git add -A`)
3. Push the temporary branch to origin
4. Create a PR from the temporary branch into `feat/native-user-app-integration-20261108`:
   ```bash
   gh pr create --base feat/native-user-app-integration-20261108 --head work/<feature-slug>-YYYYMMDD --title "type(scope): description" --body "## Summary\n...\n\n## Testing\n..."
   ```
5. **Share the PR URL with the human** for review and squash-merge (`https://github.com/twikirize/afcon360/pull/<number>`)
6. After merge, delete the temporary branch (auto-deleted by squash-merge when `--delete-branch` is used)

**Runtime file guard:** never stage `metro_status.json`, `metro_trigger.json`, or other runtime artifacts. Use explicit file paths in `git add`.

**Native app work must not enter `main` without a reviewed PR that passes the branch-boundary guard.** Changes in native app paths are checked by the repository ruleset and will be rejected where the guard is applicable.

---

**This constitution is binding.** Agents that violate it will be corrected. The human owns branch governance; agents execute within these boundaries.

*End of Document*