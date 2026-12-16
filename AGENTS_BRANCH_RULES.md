> **CURRENT POLICY — 15 December 2026 (VERIFIED)**
> This repository (`afcon360-user-dev`) has **2 local working branches** for native apps:
> - `feat/native-user-app-integration-20261108` — User app integration (PRs #238, #239, #240)
> - `feat/native-driver-app-integration-20261108` — Driver app integration (parity + docs merged)
> - `main` exists ONLY as remote tracking (`origin/main`). **Never check out `main` locally** — it belongs to `afcon360_app` (website/backend).
> Direct commits, force-pushes, and deletions to protected branches are forbidden. Changes must enter through PR.
> All branch names, PR numbers, CI gates, and local-state descriptions below remain task-specific historical context; verify current repository policy before acting.

---
# AFCON360 React Native User App — Branch Constitution for Agents

**Effective:** 2026-12-15 (updated with verified state)
**Authority:** This document governs all agent work in the User app repository.
**Repository:** `C:\Users\OBED\Desktop\afcon360-user-dev` (only)
**Consolidated:** 2026-11-27 — merged with the copy that was held in `C:\Users\OBED\Desktop\afcon360_app`, which contributed §8. This is now the single copy; that checkout no longer carries its own.
**Precedence:** where §3.2 and §8 name different commit targets, §8 governs, because it is the only flow that GitHub branch protection on the canonical branch permits.

---

## 1. Protected Branch Structure (Verified)

| Role | Branch | Purpose |
|------|--------|---------|
| **Protected Baseline — User** | `feat/native-user-app-integration-20261108` | Native User integration destination. Force-pushes and deletions blocked; changes enter through PR. **This is the canonical branch for User app work.** |
| **Protected Baseline — Driver** | `feat/native-driver-app-integration-20261108` | Native Driver integration destination. Force-pushes and deletions blocked; changes enter through PR. **This is the canonical branch for Driver app work.** |
| **Protected Baseline — Website/Backend** | `main` | Website/backend integration destination. **EXISTS ONLY AS REMOTE TRACKING BRANCH (`origin/main`)** in this checkout. Never check out locally. Managed in `afcon360_app`. |
| **Task Working Branch** | `reconcile/user-local-files-20261121` | Historical retained branch for the reconciliation task. Not universal. |
| **Historical Consolidation Route** | PR #128 | Historical PR from `reconcile/user-local-files-20261121` to `feat/native-user-app-integration-20261108`. Dated — verify before assuming current. |

Use an explicitly authorized task or `work/<feature-slug>-YYYYMMDD` branch for new work. Do not create or push branches outside the current task's scope.

---

## 2. Repository Branch Mapping (VERIFIED — Critical)

| Checkout | Local Working Branches | Remote Tracking Only | Purpose |
|----------|------------------------|---------------------|---------|
| **`afcon360-user-dev`** (this repo) | `feat/native-user-app-integration-20261108`<br>`feat/native-driver-app-integration-20261108` | `origin/main`<br>`origin/feat/*`<br>`origin/fix/*`<br>`origin/work/*` | **Native apps only**. User and Driver work live here. `main` is NOT a local branch here. |
| **`afcon360_app`** (separate checkout) | `main` | `origin/feat/native-user-app-integration-20261108`<br>`origin/feat/native-driver-app-integration-20261108` | **Website/backend only**. Native app branches exist ONLY as remote tracking. |

**MANDATORY RULE**: Before ANY git operation, verify you are in the correct checkout:
```bash
pwd  # MUST be C:\Users\OBED\Desktop\afcon360-user-dev
git branch --show-current  # MUST be feat/native-user-app-integration-20261108 OR feat/native-driver-app-integration-20261108
```
If `git branch --show-current` returns `main` in this checkout — **STOP**. You are on the wrong branch.

---

## 3. Verified Current State (15 December 2026)

| Branch | Local Status | Contains |
|--------|--------------|----------|
| `feat/native-user-app-integration-20261108` | ✅ Local working branch | User app merges: PR #238 (OTA classifier fix), #239 (scratch cleanup), #240 (artifacts) |
| `feat/native-driver-app-integration-20261108` | ✅ Local working branch | Driver parity + docs: `work/driver-current-parity-20261214`, driver E2E contract, test DB contract |
| `main` | ❌ **No local branch** — only `origin/main` | Website/backend (managed in `afcon360_app`) |

**All work branches deleted after merge**: `work/driver-current-parity-20261214`, `docs/driver-authenticated-e2e-contract-20261214`, `docs/isolated-test-db-provisioning-contract-20261214` — removed locally.

---

## 4. Agent Rules — Mandatory

### 4.1 Workspace Verification (RUN FIRST)
```bash
# ALWAYS run these two commands before ANY git operation:
pwd
git branch --show-current
```
- **Must be in**: `C:\Users\OBED\Desktop\afcon360-user-dev`
- **Must be on**: `feat/native-user-app-integration-20261108` (User) OR `feat/native-driver-app-integration-20261108` (Driver)
- **NEVER** on `main` in this checkout

### 4.2 Protected Branch Rules
| Action | Rule |
|--------|------|
| **Current branch** | Use the branch explicitly assigned: User → `feat/native-user-app-integration-20261108`; Driver → `feat/native-driver-app-integration-20261108` |
| **Commits** | Commit only to the current task branch (`work/<feature-slug>-YYYYMMDD`). Never commit directly to a protected branch. |
| **Push** | Push only to `origin` for the current task branch. Never force-push or delete a protected branch. |
| **PR target** | User work → `feat/native-user-app-integration-20261108`; Driver work → `feat/native-driver-app-integration-20261108`; Website/backend → `main` (in `afcon360_app`) |
| **Direct commits to protected** | **FORBIDDEN** — all three baselines are protected. |
| **Merge to protected** | Only through PR after required checks and human review pass. |

### 4.3 Required CI Checks (must pass before PR merge)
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

### 4.4 Local Changes — Preserve
The working branch has uncommitted changes that are part of the development environment:
- **6 modified tracked files** (Metro auto-start, dependency updates, dev menu, etc.)
- **11 untracked files** (Metro scripts, connection screen, launchers, runtime state)

**Agents must never:**
- `git restore`, `git reset`, `git clean`, or `git stash` these files
- Delete or rename Metro/launcher scripts
- Commit them indiscriminately without review

### 4.5 Metro Development Environment
The local workspace runs a **live Metro + Flask + ADB reverse tunnel** stack:
- `metro_status.json` → `"status": "running", "port": 8081`
- `metro_trigger.json` → start trigger
- `start-all.ps1` / `start-all.bat` → orchestrators
- `launch-usb-dev.ps1` → USB ADB reverse + deep link

**Agents must not stop or disrupt** these services.

---

## 5. Agent Workflow — Standard Loop

```
1. cd C:\Users\OBED\Desktop\afcon360-user-dev
2. pwd && git branch --show-current    # VERIFY correct checkout + branch
3. DECLARE TARGET BASELINE: Explicitly state which protected branch this work targets:
   - User work → `feat/native-user-app-integration-20261108`
   - Driver work → `feat/native-driver-app-integration-20261108`
   - Website/backend → `main` (in afcon360_app ONLY)
4. Confirm the current task branch; use scoped `work/<feature-slug>-YYYYMMDD`
5. Do authorized work on the explicitly assigned task branch
6. git add <specific files>       # Never 'git add .' blindly
7. git commit -m "type(scope): message"
8. git push origin <task-branch>
9. Open a PR targeting the DECLARED baseline (User→User, Driver→Driver)
10. Verify that target's required checks pass
11. Merge only when PR checks and human review are complete
```

### 5.1 Sub-Branch Targeting Rule (MANDATORY)
- **Every work branch (`work/<feature-slug>-YYYYMMDD`) MUST be created from and target exactly ONE protected baseline.**
- The `gh pr create --base` argument MUST match the declared target baseline from step 3.
- **NEVER create a work branch from `main` in this checkout** — it does not exist locally here.
- **NEVER mix User and Driver changes in one work branch** — they target different baselines.
- If work spans both apps, create TWO separate work branches and TWO PRs (one per baseline).

---

## 6. Escalation

| Situation | Action |
|-----------|--------|
| Unsure about branch/commit | **STOP** — ask human |
| CI check failing unexpectedly | Report exact job + logs; do not force merge |
| Need to change baseline rules | Human decision required |
| Local Metro/Flask broken | Report; do not `git clean` |
| `git branch --show-current` returns `main` in this checkout | **STOP** — wrong branch, checkout correct one |

---

## 7. Quick Reference

| Command | Purpose |
|---------|---------|
| `pwd && git branch --show-current` | **MANDATORY FIRST STEP** — verify checkout + branch |
| `git branch --show-current` | Confirm the explicitly assigned task branch |
| `git status --short` | See working tree state |
| `gh pr view <number> --repo twikirize/afcon360 --json statusCheckRollup` | Check current PR gates |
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