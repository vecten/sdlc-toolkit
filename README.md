# SDLC Toolkit

End-to-end software development lifecycle skills for AI agents. Config-driven, team-agnostic, and composable.

Covers the full loop: pick up a ticket, plan, implement, verify, commit, push, PR, release, and notify — all powered by a single `skills-config.yaml` that adapts to any project.

## Installation

### Claude Code

```
/plugin marketplace add vecten/sdlc-toolkit
/plugin install sdlc-toolkit@vecten
```

### Cursor

Add this repository as a plugin source in Cursor's plugin settings, then install `sdlc-toolkit`.

## Getting started

**First time?** Run the bootstrap skill to generate your project config:

```
> bootstrap config
```

This scans your workspace, discovers repos, resolves PM tool and Slack IDs, and writes `.cursor/skills-config.yaml` — the single config file all skills read from.

## What's included

| Skill | What it does |
|-------|-------------|
| `bootstrap-config` | Auto-generate or update `skills-config.yaml` by scanning repos, querying the configured PM tool and Slack, and asking structured questions for gaps. |
| `analyse-task` | Analyse a ticket (Linear or JIRA), explore the codebase, produce a tech or non-tech plan, update the ticket, prepare PM/client questions, notify Slack, and draft a client email. Optional step before `start-task`. |
| `start-task` | Fetch a ticket's details, move it to In Progress, prepare the local repo on the correct dev branch, and enter Plan mode. |
| `finish-task` | Stage relevant changes, verify (Docker/host/CI), commit, push, create a PR, move the issue to review, and notify Slack. |
| `create-ticket` | Create a structured issue in the configured PM tool with config-driven defaults, cached IDs, and a standardized description template. |
| `create-release` | Cut a release branch from dev, enrich notes with ticket metadata, create a PR, and notify Slack. |
| `finish-release` | Move released tickets to Done and draft a client-facing release email. |
| `debug-sentry` | Investigate a Sentry issue, diagnose root cause, create a ticket, then hand off to `start-task` and `finish-task`. |
| `triage-security` | Triage a security advisory (Slack brief, CVE, or pasted text) against the workspace stack, run bundled deterministic scanners (osv-scanner, trivy, npm audit, pip-audit, snyk, installed-pip/npm for runtime drift, and Docker image scans), draft a Slack response with affected/not-affected verdicts, and hand off remediations to `create-ticket`. |
| `manage-priorities` | Manage a priorities tracker in the configured knowledge base with Table/Board views, status cards, and detail subpages. |
| `manage-timeline` | Scan PM tool projects, detect schedule slippage, and cascade date adjustments across a sequential or multi-developer timeline. |
| `migrate-cursor` | Migrate workspace configuration, local skills, and rules from Cursor to Claude Code. Two-phase: export in Cursor, import in Claude Code. |
| `generate-skill` | Scaffold a new sdlc-toolkit skill with config awareness, proper structure, and consistency with existing skills. |
| `assess-readiness` | Score a repository's readiness for autonomous coding agents on a five-level ladder across nine pillars (modelled on Factory's Agent Readiness), with per-app scoring for monorepos, agent judgements for what files cannot prove, and comparison with an earlier report. Hands gaps to `create-ticket`. |
| `fix-readiness` | Turn an `assess-readiness` report into an ordered plan of `fix-*` skills (blocking level first) and run them; each criterion names its fixers and its mode (automated, interactive or guidance). |
| `fix-code-quality` | Linter, formatter, type checker and pre-commit hooks, for any ecosystem. |
| `fix-build-setup` | Lockfiles, runtime pins, one task-runner entry point, documented build and test commands. |
| `fix-agent-docs` | README, AGENTS.md (drafted from the code), contributing guide, architecture docs and ADRs. |
| `fix-dev-environment` | Dev container, `.env.example` from the env vars code reads, local services with one command. |
| `fix-test-suite` | Unit and integration tests, coverage threshold, flaky-test handling. |
| `fix-ci-pipeline` | Pull-request checks, fast feedback, automated releases and release cadence, on any CI. |
| `fix-repo-governance` | Branch rules as code, CODEOWNERS, issue and PR templates, label scheme, on GitHub, GitLab, Gitea/Forgejo, Bitbucket or Azure DevOps. |
| `fix-supply-chain-security` | Secret, dependency and static security scanning; Dependabot or Renovate with safe auto-merge. |
| `fix-observability` | Structured logging, OpenTelemetry tracing and metrics, error tracking. |
| `fix-product-experimentation` | Guidance, then implementation, for product analytics and feature flags. |
| `fix-agent-automation` | Agent skills for the repo's recurring work, agents in CI with approval gates, feedback loops. |

Also includes:

| Type | Name | What it does |
|------|------|-------------|
| Rule | `commit-message-task-id-prefix` | Require task ID prefix on every commit message. Template with `{{TICKET_PREFIX}}` filled by bootstrap. |

## Skill composability

Skills chain together for complex workflows:

```
debug-sentry     --> [analyse-task] -->  start-task  -->  (implementation)  -->  finish-task
triage-security  -->  create-ticket  -->  start-task  -->  (implementation)  -->  finish-task
create-ticket    --> [analyse-task] -->  start-task  -->  (implementation)  -->  finish-task
                                        create-release  -->  (deployment)  -->  finish-release
migrate-cursor   -->  bootstrap-config  (verify/update migrated config)
assess-readiness -->  fix-readiness  -->  fix-*  -->  assess-readiness (verify)  -->  finish-task
assess-readiness -->  create-ticket  (one ticket per gap the team wants tracked)
```

`[analyse-task]` is optional — devs can skip straight to `start-task` when the task is already well-understood.

## MCP integrations

| MCP Server | Config key | Used by |
|------------|-----------|---------|
| Linear | `pm_tool: linear` | `analyse-task`, `create-ticket`, `start-task`, `finish-task`, `create-release`, `finish-release`, `debug-sentry`, `manage-timeline` |
| Jira (Atlassian) | `pm_tool: jira` | `analyse-task` |
| Sentry | `error_tracking_tool: sentry` | `debug-sentry` |
| Slack | — | `analyse-task`, `finish-task`, `create-release`, `finish-release`, `triage-security` |
| Notion | `knowledge_base_tool: notion` | `manage-priorities` |

## Configuration

All skills read from `<workspace>/.cursor/skills-config.yaml`. Run `bootstrap-config` to generate it. See `references/skills-config-example.yaml` for the full annotated schema.

Key sections:

- **pm_tool / knowledge_base_tool / error_tracking_tool** — which external tools the project uses (e.g., `linear`, `notion`, `sentry`). Skills read these to decide which MCP tools to call.
- **repos** — workspace repositories with paths and remotes
- **git** — per-repo branch names, prefixes, commit format
- **linear** — team, projects, labels, ticket prefix (used when `pm_tool: linear`)
- **jira** — instance URL, project key, default priority (used when `pm_tool: jira`)
- **slack** — channels (review, release, analysis, security_news, security_draft), reviewers with Slack IDs, notification toggles
- **security** — `draft_only`, `scanners` (toggle automated scans, pick which scanners to run, set severity threshold), and `custom_input` for `triage-security`. The skill always scans every repo in `repos` and detects the stack from manifests — no hardcoded stack list.
- **testing** — runner type (docker/host/ci-only), per-repo commands
- **notion** — priority statuses, cached database ID (used when `knowledge_base_tool: notion`)
- **timeline** — developer capacity, execution order, parallel groups, ongoing projects (used by `manage-timeline`)
- **release_email** — greeting, sign-off, and custom instructions

Each section includes a `custom_input` area for free-form, repo-specific instructions that skills incorporate as context.

## Trigger examples

| Skill | Example phrases |
|-------|----------------|
| `bootstrap-config` | `bootstrap config`, `setup skills config`, `initialize workspace` |
| `analyse-task` | `analyse task DST-322`, `analyze ticket ENG-123`, `plan task`, `review ticket`, `what does this ticket need` |
| `start-task` | `start task ENG-123`, `begin task ENG-456`, `pick up ticket ENG-789` |
| `finish-task` | `finish task ENG-123`, `wrap up ticket ENG-123`, `prepare branch and PR for ENG-123` |
| `create-ticket` | `create ticket`, `open ticket for this`, `log this request` |
| `create-release` | `create release`, `cut release`, `prepare release` |
| `finish-release` | `finish release`, `close release`, `release deployed` |
| `debug-sentry` | `debug sentry <url>`, `fix sentry issue <url>`, `investigate this Sentry issue` |
| `triage-security` | `triage security`, `security advisory`, `security news`, `check security brief`, `any security issues today` |
| `manage-priorities` | `manage top priorities`, `update priorities board`, `bootstrap priorities tracker` |
| `manage-timeline` | `manage timeline`, `update timeline`, `check timeline`, `are we on track` |
| `migrate-cursor` | `migrate cursor`, `migrate from cursor`, `import cursor config`, `export cursor skills`, `switch to claude code` |
| `generate-skill` | `create a new skill`, `generate skill for this workflow`, `add a skill to sdlc-toolkit` |
| `assess-readiness` | `assess readiness`, `how agent-ready is this repo`, `readiness report`, `re-assess and compare` |
| `fix-readiness` | `fix readiness`, `fix the readiness gaps`, `raise our readiness level` |
| `fix-*` | `set up linting`, `add a devcontainer`, `add CODEOWNERS`, `add Dependabot`, `add OpenTelemetry`, `run an agent in CI` |

## References

- `references/skills-config-example.yaml` — full annotated config example
- `references/readiness-fix-protocol.md` — how every `fix-*` skill works: worktree, facts, fix by mode, commit, re-assess
- `references/readiness-ecosystems.md` — default tools per ecosystem for the `fix-*` skills
- `references/readiness-extension-example.toml` — how a team adds, overrides or disables readiness criteria (e.g. a 3-minute CI budget)

## License

MIT — see [LICENSE](LICENSE).
