---
name: fix-test-suite
description: >
  Build the tests agents rely on in any language: unit and integration tests,
  coverage measurement and flaky-test handling. Use when a readiness report
  flags unit test, integration test, coverage, flaky test or local test
  criteria, or the user asks to "add tests", "measure coverage" or "deal with
  flaky tests".
---

# Fix Test Suite

Tests are how an agent knows its change works. Follow `references/readiness-fix-protocol.md` (this plugin); tools per ecosystem in `references/readiness-ecosystems.md` → Testing.

## Fixes

| Criterion | Mode | Fix |
|---|---|---|
| `unit_tests` | interactive | Test runner configured per app and a first set of tests for the most-changed modules |
| `integration_tests` | interactive | A marked integration tier running against real dependencies (containers or emulators), excluded from the fast unit run, run in CI |
| `coverage_tracking` | automated | Measure coverage in the test command and CI, with a threshold at today's value so it can only rise |
| `flaky_test_detection` | interactive | Randomised order, reruns that report (not hide) flakes, and a quarantine marker with an issue per quarantined test |
| `tests_runnable_locally` | automated | Secondary to `fix-build-setup`: one documented test command that needs no external services |

## Decisions to ask (interactive)

1. Which modules to cover first (recommended: the most changed in `git log` over 90 days, then the riskiest).
2. Where integration tests get their dependencies (containers, emulators, a shared sandbox).
3. Flake policy: how many reruns before a test is quarantined, and who owns the quarantine list.

## Workflow

### Step 1 — Runner and first tests

Configure the runner per failing app. Write tests for behaviour through public interfaces, using in-memory fakes for I/O; each test fails before the code it covers works.

Done when: the test command passes and each failing app has tests.

### Step 2 — Tiers

Mark integration tests so the default run stays fast and offline; add a CI job for the integration tier.

Done when: the unit run needs no network or services, and CI runs both tiers.

### Step 3 — Coverage and flakes

Add coverage with a threshold at the current value; enable randomised order and reporting reruns; add the quarantine marker and document it in CONTRIBUTING.

Randomised order and test sharding interact: a shuffle that runs before the shard split gives each CI shard a different order, so the shards overlap and miss tests. Give every shard of a run the same seed (e.g. the CI run id) and add a test that shards sharing a seed partition the suite. Coverage split across shards is enforced only after combining the shards' data; a per-shard threshold means nothing.

Done when: CI fails when coverage drops below the threshold and reports reruns.

### Step 4 — Verify

Protocol step 6.
