---
name: fix-agent-automation
description: >
  Put agents to work on the repository itself: committed skills or commands
  for its recurring workflows, agents running in CI with human approval gates,
  and feedback loops that improve the agent setup over time. Use when a
  readiness report flags agent workflow, agents-in-CI or feedback-loop
  criteria, or the user asks to "add agent skills to this repo" or "run an
  agent in CI".
---

# Fix Agent Automation

The top readiness levels need agents working inside the repository's own loop, with humans approving what lands. Follow `references/readiness-fix-protocol.md` (this plugin).

## Fixes

| Criterion | Mode | Fix |
|---|---|---|
| `agent_workflows` | interactive | Commit skills or commands (e.g. `.claude/skills/<name>/SKILL.md`, `.claude/commands/`) for the repo's recurring work: release, debugging, triage, a new component |
| `agents_in_ci` | interactive | A CI workflow running a coding agent on a trigger (pull-request review, issue triage, a labelled issue) with read-only defaults, write scopes only where needed, and a human merging |
| `self_improving_feedback` | guidance | A loop: a scheduled job re-runs `assess-readiness`, agent failures and review comments feed back into AGENTS.md, skills and evals, with an owner reviewing monthly |

## Decisions to ask (interactive)

1. Which recurring workflows cost the team most time (candidates for skills): read the last 90 days of PR titles and issues for repeats.
2. Agent in CI: which agent and trigger, where its credential lives (CI secret, never in the repo), the budget per run, and what it may do (comment only, or push to a branch).

## Workflow

### Step 1 — Skills for recurring work

Write one skill per agreed workflow: frontmatter with trigger phrases, steps with completion criteria, commands from the task runner. Check each by running it once on a real case.

Done when: each skill ran once end to end and its output was accepted by the user.

### Step 2 — Agent in CI

Add the workflow with: pinned action SHA, job timeout, least-privilege permissions, the credential from CI secrets, a concurrency limit, and a trigger that cannot be fired by untrusted forks with secrets in reach.

Done when: one triggered run completes and its result needs human approval to land.

### Step 3 — Feedback loop

Write the guidance: the scheduled re-assessment (`fix-ci-pipeline` adds the job), where failures are collected, who folds them into docs, skills and evals, and when.

Done when: the loop has an owner and a first scheduled run date.

### Step 4 — Verify

Protocol step 6. `self_improving_feedback` passes when the scheduled job or evals exist; the human loop is judged in `assess-readiness`.
