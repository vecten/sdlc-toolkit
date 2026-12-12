---
name: fix-code-quality
description: >
  Add or tighten linting, formatting, type checking and pre-commit hooks in any
  language. Use when a readiness report flags linter, type checker, formatter
  or pre-commit criteria, or the user asks to "set up linting", "add a
  formatter", "enable type checking" or "add pre-commit hooks".
---

# Fix Code Quality

Give agents fast, local feedback on every change: a linter, a formatter and a type checker per app, run by pre-commit hooks and CI. Follow `references/readiness-fix-protocol.md` (this plugin) for the workspace, commits and verification; pick tools from `references/readiness-ecosystems.md` → Code quality.

## Fixes

| Criterion | Mode | Fix |
|---|---|---|
| `linter` | interactive | Configure the ecosystem's linter per failing app (root config when apps share a toolchain); start from the recommended rule set |
| `type_checker` | interactive | Enable the type checker; new code strict, existing violations baselined |
| `formatter` | automated | Configure the formatter, format the tree in its own commit, add a check to CI |
| `pre_commit_hooks` | automated | Add hooks running format, lint and a secret scan on staged files, plus a task-runner target that installs them |

## Decisions to ask (interactive)

1. Strictness on existing code: fix all violations now, or baseline them (recommended for large repos: a baseline file or per-rule ignores, tightened later).
2. One root config or one per app (recommended: root, when the apps share an ecosystem).

## Workflow

### Step 1 — Configure

For each failing app, add the config for the chosen tool, extending any existing config instead of replacing it. Add task-runner targets (`lint`, `format`, `types`) if missing.

Done when: each tool runs from the task runner with exit code 0 on the current tree (after fixes or a baseline).

### Step 2 — Enforce

Add the checks to CI (`fix-ci-pipeline` owns the pipeline: add jobs there in the same style) and to pre-commit hooks. Formatting the whole tree goes in its own commit, so review of real changes stays readable.

Done when: CI runs lint, format check and type check on pull requests, and the hook runs on commit.

### Step 3 — Verify

Protocol step 6: each criterion above passes in the re-assessment.
