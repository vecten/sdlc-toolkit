---
name: fix-readiness
description: >
  Fix the gaps an agent-readiness assessment found: turns an assess-readiness
  report into an ordered plan of fix-* skills and runs them, blocking level
  first. Use when the user says "fix readiness", "fix the readiness gaps",
  "raise our readiness level", or asks to act on a readiness report.
---

# Fix Readiness

Route each failing criterion of an `assess-readiness` report to the `fix-*` skill that fixes it, in the order that raises the level soonest. Every criterion in `skills/assess-readiness/criteria.toml` names its fixers (`fixers`, first is primary) and how it is fixed (`fix_mode`: automated, interactive or guidance).

## Config dependency

This skill works without config but benefits from it. Optional keys:

- `repos` — locate the target repository by name.

## Required Inputs

- A JSON report from `assess-readiness` with every judgement settled. Without one, run `assess-readiness` first.

## Workflow

### Step 1 — Plan

```bash
uv run <plugin>/skills/assess-readiness/scripts/fix_readiness.py plan --report <report.json> \
  [--criteria-extension <repo>/.readiness/criteria.toml ...]
```

Pass the extensions the assessment used (the repository's `.readiness/criteria.toml` and any `--criteria-extension` files, in order); a different rubric is flagged in the plan's notes. Criteria an extension added without a fixer skill are planned under their remediation.

The plan lists fixers in order, each with its criteria, mode, score and failing apps. Criteria under "Judge first" are unresolved in the report: settle them with `assess-readiness` Step 4 and re-plan.

Done when: the plan has no "Judge first" section, or the user chose to leave those criteria out.

### Step 2 — Agree the scope

Show the plan. Recommend clearing the blocking level (the lowest level listed) first. Let the user drop criteria or fixers.

Done when: the user confirmed which fixers to run.

### Step 3 — Run each fixer

For each confirmed fixer, in plan order, use that skill with its criteria and the report. Each fixer follows `references/readiness-fix-protocol.md` (worktree, facts, fix by mode, one commit per criterion, re-assess). Run fixers one after another in separate worktrees, so each change set stays reviewable on its own.

Done when: every confirmed fixer reported its criteria as fixed, as guidance handed to a person, or as blocked with a reason.

### Step 4 — Re-assess

Run `assess-readiness` on each fixer's worktree (`--ref HEAD`, same apps and judgements, `--previous <report.json>`).

Done when: the comparison shows each fixed criterion improved, and you have the new level.

## Output format

```
<repo>: Level N → Level M (after merge)
fix-<name>: <criterion> ✅ fixed (<commit>) · <criterion> 📋 guidance for <who> · <criterion> ⛔ blocked: <reason>
Branches: readiness/<fixer> … (push and PR via finish-task, on approval)
```
