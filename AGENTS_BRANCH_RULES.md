> **CURRENT POLICY — 15 December 2026 (VERIFIED)**
> This repository (`afcon360_app`) has **1 local working branch** for website/backend:
> - `main` — Website/backend integration destination (PRs #237, #244, #245)
> - `feat/native-user-app-integration-20261108` and `feat/native-driver-app-integration-20261108` exist ONLY as remote tracking (`origin/...`). **Never check them out locally** — they belong to `afcon360-user-dev` (native apps).
> Direct commits, force-pushes, and deletions to protected branches are forbidden. Changes must enter through PR.
> All branch names, PR numbers, CI gates, and local-state descriptions below remain task-specific historical context; verify current repository policy before acting.

---
# AFCON360 React Native User App — Branch Constitution for Agents

**Effective:** 2026-12-15 (updated with verified state)
**Authority:** This document governs all agent work in the website/backend repository.
**Repository:** `$env:USERPROFILE\Desktop\afcon360_app` (only)
**Consolidated:** 2026-11-27 — merged with the copy that was held in `$env:USERPROFILE\Desktop\afcon360-user-dev`. This is now the single copy for website/backend.
**Precedence:** Website/backend work targets `main`; native app work targets branches in `afcon360-user-dev`.

---

## 1. Protected Branch Structure (Verified)

| Role | Branch | Purpose |
|------|--------|---------|
| **Protected Baseline — Website/Backend** | `main` | Website/backend integration destination. Force-pushes, deletions, and direct commits blocked; native app files require branch-boundary status check. **This is the canonical branch for website/backend work.** |
| **Protected Baseline — User** | `feat/native-user-app-integration-20261108` | Native User integration destination. **EXISTS ONLY AS REMOTE TRACKING BRANCH (`origin/...`)** in this checkout. Never check out locally. Managed in `afcon360-user-dev`. |
| **Protected Baseline — Driver** | `feat/native-driver-app-integration-20261108` | Native Driver integration destination. **EXISTS ONLY AS REMOTE TRACKING BRANCH (`origin/...`)** in this checkout. Never check out locally. Managed in `afcon360-user-dev`. |
| **Task Working Branch** | `reconcile/user-local-files-20261121` | Historical retained branch for the reconciliation task. Not universal. |
| **Historical Consolidation Route** | PR #128 | Historical PR from `reconcile/user-local-files-20261121` to `feat/native-user-app-integration-20261108`. Dated — verify before assuming current. |

Use an explicitly authorized task or `work/<feature-slug>-YYYYMMDD` branch for new work. Do not create or push branches outside the current task's scope.

---

## 2. Repository Branch Mapping (VERIFIED — Critical)

| Checkout | Local Working Branches | Remote Tracking Only | Purpose |
|----------|------------------------|---------------------|---------|
| **`afcon360_app`** (this repo) | `main` | `origin/feat/native-user-app-integration-20261108`<br>`origin/feat/native-driver-app-integration-20261108`<br>`origin/feat/*`<br>`origin/fix/*`<br>`origin/work/*` | **Website/backend only**. Native app branches are NOT local here. |
| **`afcon360-user-dev`** (separate checkout) | `feat/native-user-app-integration-20261108`<br>`feat/native-driver-app-integration-20261108` | `origin/main`<br>`origin/feat/*`<br>`origin/fix/*`<br>`origin/work/*` | **Native apps only**. `main` is NOT a local branch there. |

**MANDATORY RULE**: Before ANY git operation, verify you are in the correct checkout:
```bash
pwd  # MUST be $env:USERPROFILE\Desktop\afcon360_app
git branch --show-current  # MUST be main
```
If `git branch --show-current` returns anything other than `main` in this checkout — **STOP**. You are on the wrong branch.

---

## 3. Verified Current State (15 December 2026)

| Branch | Local Status | Contains |
|--------|--------------|----------|
| `main` | ✅ Local working branch | Website/backend merges: PR #237 (healthcheck), #244 (coord validation), #245 (coord validation + backlog) |
| `feat/native-user-app-integration-20261108` | ❌ **No local branch** — only `origin/...` | User app (managed in `afcon360-user-dev`) |
| `feat/native-driver-app-integration-20261108` | ❌ **No local branch** — only `origin/...` | Driver app (managed in `afcon360-user-dev`) |

**All work branches deleted after merge**: Native app branches removed locally (exist only as remote tracking).

---

## 4. Agent Rules — Mandatory

### 4.1 Workspace Verification (RUN FIRST)
```bash
# ALWAYS run these two commands before ANY git operation:
pwd
git branch --show-current
```
- **Must be in**: `$env:USERPROFILE\Desktop\afcon360_app`
- **Must be on**: `main`
- **NEVER** on `feat/native-user-app-integration-20261108` or `feat/native-driver-app-integration-20261108` in this checkout

### 4.2 Protected Branch Rules
| Action | Rule |
|--------|------|
| **Current branch** | Use the branch explicitly assigned: Website/backend → `main` |
| **Commits** | Commit only to the current task branch (`work/<feature-slug>-YYYYMMDD`). Never commit directly to a protected branch. |
| **Push** | Push only to `origin` for the current task branch. Never force-push or delete a protected branch. |
| **PR target** | Website/backend work → `main` (in this repo); Native User work → `feat/native-user-app-integration-20261108` (in `afcon360-user-dev`); Native Driver work → `feat/native-driver-app-integration-20261108` (in `afcon360-user-dev`) |
| **Direct commits to protected** | **FORBIDDEN** — all three baselines are protected. |
| **Merge to protected** | Only through PR after required checks and human review pass. |

### 4.3 Required CI Checks (must pass before PR merge)
| Check Job | Purpose |
|-----------|---------|
| Backend tests (unit, integration) | API contract validation |
| Database migration checks | Schema compatibility |
| Security scans | Vulnerability detection |
| Build verification | Docker image builds correctly |

---

## 5. Agent Workflow — Standard Loop

```
1. cd $env:USERPROFILE\Desktop\afcon360_app
2. pwd && git branch --show-current    # VERIFY correct checkout + branch
3. DECLARE TARGET BASELINE: Explicitly state which protected branch this work targets:
   - Website/backend work → `main` (this repo)
   - Native User work → `feat/native-user-app-integration-20261108` (in afcon360-user-dev)
   - Native Driver work → `feat/native-driver-app-integration-20261108` (in afcon360-user-dev)
4. Confirm the current task branch; use scoped `work/<feature-slug>-YYYYMMDD`
5. Do authorized work on the explicitly assigned task branch
6. git add <specific files>       # Never 'git add .' blindly
7. git commit -m "type(scope): message"
8. git push origin <task-branch>
9. Open a PR targeting the DECLARED baseline
10. Verify that target's required checks pass
11. Merge only when PR checks and human review are complete
```

### 5.1 Sub-Branch Targeting Rule (MANDATORY)
- **Every work branch (`work/<feature-slug>-YYYYMMDD`) MUST be created from and target exactly ONE protected baseline.**
- The `gh pr create --base` argument MUST match the declared target baseline from step 3.
- **NEVER create a work branch targeting native app baselines from this checkout** — those baselines don't exist locally here.
- **If work spans website/backend and native apps, create SEPARATE work branches in EACH checkout and SEPARATE PRs** (one per baseline per checkout).

---

## 6. Escalation

| Situation | Action |
|-----------|--------|
| Unsure about branch/commit | **STOP** — ask human |
| CI check failing unexpectedly | Report exact job + logs; do not force merge |
| Need to change baseline rules | Human decision required |
| Local services broken | Report; do not `git clean` |
| `git branch --show-current` returns not `main` in this checkout | **STOP** — wrong branch, checkout `main` |

---

## 7. Quick Reference

| Command | Purpose |
|---------|---------|
| `pwd && git branch --show-current` | **MANDATORY FIRST STEP** — verify checkout + branch |
| `git branch --show-current` | Confirm the explicitly assigned task branch |
| `git status --short` | See working tree state |
| `gh pr view <number> --repo twikirize/afcon360 --json statusCheckRollup` | Check current PR gates |

---

**This constitution is binding.** Agents that violate it will be corrected. The human owns branch governance; agents execute within these boundaries.

*End of Document*