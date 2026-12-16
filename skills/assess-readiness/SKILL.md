---
name: assess-readiness
description: >
  Assess how ready a repository is for autonomous coding agents: scores it on a
  five-level ladder (Functional → Autonomous) across nine pillars, modelled on
  Factory's Agent Readiness, and reports the gaps blocking the next level. Use
  when the user says "assess readiness", "agent readiness", "how agent-ready is
  this repo", "readiness report", or asks to re-assess and compare with an
  earlier report.
---

# Assess Readiness

Score one or more repositories against the rubric in `criteria.toml` (next to this file) and report the level reached, the gaps blocking the next level, and what changed since a previous report.

The scanner (`scripts/assess_readiness.py`, standard library only) reads tracked files at one git ref and hosting settings through the platform CLI (`gh` for GitHub, `glab` for GitLab; on other platforms those facts are `unknown` until judged). It decides what files can prove; the criteria it cannot settle come back as `needs_review` or `unknown`, and you settle them with a **judgement** backed by evidence from the code.

## Config dependency

This skill works without config but benefits from it. Optional keys:

- `repos` — when the user asks for the whole workspace, assess every repo listed here (`path`, `remote`).

## Guardrails

1. Read-only on the assessed repo: write reports to a temporary directory unless the user asks for them inside the repo.
2. Every report states it is an approximation of Factory's method (the script adds the notice); keep that framing in your summary, so nobody quotes it as a Factory score.
3. Every judgement names the file, setting or fact it rests on.

## Required Inputs

- Repository path(s); default: the current repository.
- Optional: a previous JSON report to compare against.

## Workflow

### Step 1 — Pick the ref

Assess what is merged, not a local checkout: run `git fetch origin`, then use `origin/<default-branch>` as the ref. Use `HEAD` only when the user asks for their working branch.

Done when: each repo has a resolved ref.

### Step 2 — Identify the apps

Application-scoped criteria (linter, tests, logging…) score per app. An app is an independently built, deployed or published unit: a workspace package with its own manifest that ships. Test fixtures, scaffold templates and examples are not apps. A single-service repo is one app: the root (pass no `--app`).

Done when: you can name every app path and why it ships.

### Step 3 — First pass

```bash
uv run <this-skill-dir>/scripts/assess_readiness.py \
  --repo <path> --ref origin/<branch> [--app <path> ...] \
  --json-out <tmp>/report.json --markdown-out <tmp>/report.md
```

`python3` 3.13+ runs it too. Exit codes: `0` assessed, `2` invalid input (message names the bad argument or file), `3` repo unreadable. Logs are JSON on stderr. The hosting platform is read from the `origin` remote; pass `--remote <url>` or `--no-hosting` otherwise. Settings that need admin access (secret scanning) come back `unknown`: say so in the summary.

Done when: the script exits `0` and `report.json` exists.

### Step 4 — Judge what files cannot prove

Open `report.md` → "Needs a judgement". For every `needs_review` and `unknown` entry, inspect the code and decide `pass`, `fail` or `not_applicable`. The hint (matched / no matching file) is a lead, never the verdict.

Read every file you cite, at the assessed ref (`git show <ref>:<path>`), before the judgement rests on it: a title, a file name or a branch name is a lead, not evidence. For a `fail`, cite the search that came back empty (what you searched and where).

Also judge deterministic results the matcher got wrong, both directions: an equivalent tool the patterns do not know (a `pass` naming the file), a match that only appears in tests or docs (a `fail`), or a criterion that cannot apply (`not_applicable`, e.g. product analytics for a library, tracing for a template repo). Use `not_applicable` only when no version of the repo would need it.

Write `<tmp>/judgements.json`:

```json
{
  "structured_logging": {"outcome": "fail", "rationale": "stdlib logging with plain-text formatter in src/app/log.py"},
  "metrics@packages/api": {"outcome": "pass", "rationale": "prometheus_client exporter in packages/api/src/metrics.py"}
}
```

A key `<id>` applies to every app; `<id>@<app>` to one app and wins over it.

Done when: every `needs_review` and `unknown` entry has a judgement, or you tell the user which ones stay open and why (e.g. a setting only an admin can read).

### Step 5 — Final pass

Rerun Step 3's command adding `--judgements <tmp>/judgements.json`, and `--previous <old-report.json>` when comparing. The comparison warns when the rubric version changed between reports.

Done when: the final report has no unjudged entries except those you named in Step 4.

### Step 6 — Report and hand off

Summarise for the user, per repo: the level, each level's share against the 80% gate, the gaps at the blocking level with the top three fixes, judgements you made, and facts left unknown. Offer the hand-off: the `create-ticket` skill for each gap the user wants tracked.

## Extending the rubric

The bundled `criteria.toml` is the base. A team adds its own criteria, changes a base criterion's level or thresholds, or disables one, in an extension file with the same fields; `references/readiness-extension-example.toml` (this plugin) shows each, including a 3-minute CI budget.

- The assessed repository's own `.readiness/criteria.toml` applies automatically, read at the assessed ref.
- `--criteria-extension <file>` adds more (an organisation-wide file), applied after it and in order. Pass the same files to `fix_readiness.py plan`.
- Custom criteria count toward the level unless marked `informational = true`. The report labels each with its extension, and the rubric version combines them (`<base>+<extension>`), so a comparison warns when the extensions changed.
- Hosting checks take parameters: `fast_ci` → `max_median_minutes` (default 10); `release_frequency` → `window_days` (90), `minimum_releases` (3).

To change the base itself, edit `criteria.toml` (its header documents the fields), bump its `version` and run `make test`: it checks the rubric loads, every criterion has a fixer skill, and its patterns stay portable between `git grep -E` and Python `re`.

## Output format

```
<repo> @ <ref> <short-sha>: Level N (<Name>)   [approximation of Factory's levels]
L1 x/y ✅ · L2 x/y ✅ · L3 x/y ❌ (80% gate) · …
Gaps blocking Level N+1: <id> — <fix> (top three first)
Judged: <id> → <outcome> (<evidence>)
Unknown: <fact> — <why>
Reports: <tmp>/report.md, <tmp>/report.json
```
