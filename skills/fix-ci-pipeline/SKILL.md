---
name: fix-ci-pipeline
description: >
  Make CI validate every change quickly and release automatically, on any CI
  system: checks on pull requests, faster feedback, automated releases and a
  regular release cadence. Use when a readiness report flags CI, fast CI,
  release automation or release frequency criteria, or the user asks to "add
  CI", "speed up CI" or "automate releases".
---

# Fix CI Pipeline

The pipeline is the agent's referee: every change checked, feedback within minutes, releases cheap. Follow `references/readiness-fix-protocol.md` (this plugin). Keep the CI system the repo already uses; for a repo without one, use the platform's native CI (GitHub Actions, GitLab CI, Gitea/Forgejo Actions, Bitbucket Pipelines, Azure Pipelines: see the protocol's "Hosting platforms").

## Fixes

| Criterion | Mode | Fix |
|---|---|---|
| `ci_validates_changes` | automated | A pull-request workflow running the task-runner targets: lint, types, unit tests (one job each, with timeouts) |
| `fast_ci` | interactive | Cut median PR feedback under 10 minutes: cache dependencies, run jobs in parallel, shard tests, move slow tiers to merge or nightly |
| `release_automation` | interactive | Releases cut from CI on a tag or a release PR (release-please, semantic-release, changesets, goreleaser or a publish workflow), with provenance where the registry supports it |
| `release_frequency` | guidance | A checklist for the team: small releases on a cadence, release automation in place, the release owner rotated |
| `coverage_tracking` | automated | Secondary to `fix-test-suite`: upload or enforce coverage in the CI test job |
| `self_improving_feedback` | guidance | Secondary to `fix-agent-automation`: a scheduled job re-running `assess-readiness` and opening an issue on regressions |

## Decisions to ask (interactive)

1. For `fast_ci`: which jobs may leave the pull-request path (nightly or on merge) and the budget for parallel runners.
2. For `release_automation`: versioning scheme (semver from commits, or manual), where artifacts publish, who approves a release.

## Workflow

### Step 1 — Measure

Read the current workflows. For `fast_ci`, list the slowest jobs and steps from recent runs (the platform CLI, e.g. `gh run view --log` or `glab ci view`, or the CI's timing API).

Done when: you can name each job's duration and the critical path.

### Step 2 — Change

Make the changes for the criteria in scope. Every job gets a timeout and least-privilege permissions; every third-party action is pinned to a commit SHA.

Done when: the workflow files parse (the CI's linter: actionlint for GitHub and Gitea/Forgejo Actions, `glab ci lint` for GitLab CI) and a pull request run is green.

### Step 3 — Verify

Protocol step 6. `fast_ci` and `release_frequency` read history: they pass only after enough runs or releases; report the measured value and when it will be re-assessed.
