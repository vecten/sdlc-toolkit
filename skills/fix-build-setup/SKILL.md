---
name: fix-build-setup
description: >
  Make a repository build and run reproducibly in any language: lockfiles,
  pinned runtime versions, one task-runner entry point, and documented setup,
  build and test commands. Use when a readiness report flags lockfile, runtime
  pin, task runner, build or test-command criteria, or the user asks to "pin
  dependencies", "add a Makefile" or "document the build".
---

# Fix Build Setup

An agent must get from clone to green tests with commands it can discover. Follow `references/readiness-fix-protocol.md` (this plugin); tools per ecosystem in `references/readiness-ecosystems.md` → Build and environment.

## Fixes

| Criterion | Mode | Fix |
|---|---|---|
| `dependencies_locked` | automated | Generate and commit the package manager's lockfile; make CI install from it (`--frozen`/`--locked`/`ci`) |
| `runtime_version_pinned` | automated | Pin the runtime version already used in CI or the Dockerfile (`.python-version`, `.nvmrc`, `rust-toolchain.toml`, `.tool-versions`…) |
| `task_runner` | automated | Add (or extend) a task runner with `setup`, `test`, `lint`, `run` and `help` targets, each wrapping the real command |
| `build_documented` | automated | Document setup and build commands in the README (and AGENTS.md if present), pointing at the task-runner targets |
| `tests_runnable_locally` | automated | One documented command runs the tests locally with no external services required, or states which ones it needs |

## Workflow

### Step 1 — Find the real commands

Run `fix_readiness.py facts` for the stack and existing commands. Read the CI workflow for the commands CI actually runs: those are the source of truth to wrap.

Done when: you can name, per app, the install, build and test commands CI uses.

### Step 2 — Pin and lock

Add missing lockfiles and runtime pins, using versions CI already runs. A lockfile that would change resolved versions is a decision for the user: show the diff of versions first.

Done when: a clean install from the lockfile succeeds locally.

### Step 3 — One entry point

Add or extend the task runner so every command from Step 1 has a short target with a one-line help text. Keep the existing runner if there is one.

Done when: `<runner> help` (or equivalent) lists setup, test, lint and run targets, and each target succeeds.

### Step 4 — Document

Add a "Development" section to the README with the targets; link it from AGENTS.md.

Done when: the README alone takes a new reader from clone to passing tests.
