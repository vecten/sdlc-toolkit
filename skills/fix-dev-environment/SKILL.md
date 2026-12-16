---
name: fix-dev-environment
description: >
  Give agents a ready development environment in any stack: a dev container,
  an environment-variable template and local services started with one
  command. Use when a readiness report flags devcontainer, env template or
  local services criteria, or the user asks to "add a devcontainer", "create
  .env.example" or "run services locally".
---

# Fix Dev Environment

An agent in a fresh sandbox needs the toolchain, the configuration surface and the backing services without guessing. Follow `references/readiness-fix-protocol.md` (this plugin).

## Fixes

| Criterion | Mode | Fix |
|---|---|---|
| `devcontainer` | automated | `fix_readiness.py scaffold devcontainer`: base image plus one feature per detected ecosystem and a setup command per component |
| `env_template` | automated | `fix_readiness.py scaffold env-template`: every environment variable runtime code reads, with where it is read; secrets get a secret-manager reference, never a value |
| `local_services` | interactive | A compose file (or the repo's existing equivalent) for the databases, queues and emulators the code talks to, started by one task-runner target |

## Decisions to ask (interactive)

For `local_services`: which external services the code needs locally, and for each cloud service its emulator (e.g. LocalStack, Azurite, cloud SDK emulators, MinIO) or a container of the real thing. A service with no emulator: say so and propose a sandbox account or an in-memory fake.

## Workflow

### Step 1 — Generate

Run the generators as dry runs; check the dev container's features against the CI runtime versions and the env template against configuration the code reads from files (settings classes, config loaders), which the scan cannot see. Then `--write`; merge by hand where a file exists.

Done when: the generated files are written and reviewed against the code.

### Step 2 — Local services

Find the services from the code's clients and connection strings. Write the compose file with pinned image versions, health checks and named volumes; add `up`/`down` task-runner targets; point the env template's endpoints at them.

Done when: `<runner> up` starts every service healthy and the test suite's service-backed tests pass against it.

### Step 3 — Verify

Protocol step 6, plus: the dev container builds (`devcontainer build` or the editor) and its setup command succeeds.
