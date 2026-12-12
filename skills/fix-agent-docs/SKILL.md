---
name: fix-agent-docs
description: >
  Write the documentation agents orient by: README, AGENTS.md, contributing
  guide and architecture docs, drafted from the code and completed with the
  team's knowledge. Use when a readiness report flags README, AGENTS.md,
  contributing or architecture criteria, or the user asks to "write an
  AGENTS.md", "document the architecture" or "add a contributing guide".
---

# Fix Agent Docs

Docs that let an agent orient itself without asking: what the repo is, how to work in it, which rules hold. Follow `references/readiness-fix-protocol.md` (this plugin). Facts come from the code; intent, history and rules come from people, so most of this skill is interactive.

## Fixes

| Criterion | Mode | Fix |
|---|---|---|
| `readme` | interactive | README: purpose, status, quick start (from the task runner), links to docs |
| `agents_md` | interactive | `fix_readiness.py scaffold agents-md` drafts stack, commands and layout; you fill every `<!-- fill: -->` marker with the user |
| `contributing_guide` | interactive | CONTRIBUTING.md: branching, commit style, review, how to run checks, release flow |
| `architecture_docs` | interactive | `docs/architecture.md` (components, data flow, boundaries) and `docs/adr/` with a first ADR recording a decision the team already made |
| `build_documented` | automated | Secondary to `fix-build-setup`: add the setup and build commands to the README |

## Decisions to ask (interactive)

Ask only what the code cannot tell: the repo's purpose and users, rules an agent must never break (generated files, protected areas, deployment), branching and review rules, and the main architectural decisions with their reasons.

## Workflow

### Step 1 — Draft from facts

Run `fix_readiness.py facts` and, for AGENTS.md, `scaffold agents-md` (dry run, then `--write`; when AGENTS.md exists, merge into it). Read the existing README, CI and task runner before writing.

Done when: each doc has a draft with every fact sourced from a file you read.

### Step 2 — Fill with the team

Ask the decisions above, one at a time. Replace every `<!-- fill: -->` marker. Keep AGENTS.md short: commands, layout, rules; link out for detail. If CLAUDE.md exists, make it import AGENTS.md (`@AGENTS.md`) instead of duplicating it.

Done when: `grep -r "<!-- fill" .` finds nothing in the files you wrote.

### Step 3 — Verify

Protocol step 6, plus: follow the README's quick start in a fresh clone; every command works.
