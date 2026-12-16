# Readiness fix protocol

Shared by every `fix-*` skill. A fixer skill says *what* fixes its criteria; this file says *how* every fix is carried out, so each fixer stays small.

The tools live in `skills/assess-readiness/scripts/` of this plugin (stdlib Python 3.13+, run with `uv run` or `python3`):

- `assess_readiness.py`: the assessment (see the `assess-readiness` skill).
- `fix_readiness.py plan --report <report.json>`: which fixer handles which failing criterion, in order.
- `fix_readiness.py facts --repo <dir>`: JSON facts: stack (ecosystem, directory, package manager, workspace root), environment variables read in runtime code, task-runner commands, top-level directories.
- `fix_readiness.py scaffold <generator> --repo <dir> [--write]`: generates files (`dependency-updates`, `pr-template`, `issue-templates`, `labels`, `env-template`, `devcontainer`, `codeowners`, `agents-md`). Without `--write` it prints them; with `--write` it writes them and refuses to overwrite any file. Exit codes: `0` done, `2` invalid input, `3` repo unreadable, `4` refused (nothing written).

## Hosting platforms

Nothing here assumes one platform. The platform comes from the `origin` remote (override with `--platform`); generators write each platform's own paths and refuse, with the reason, what a platform keeps in its settings instead of the repository.

| Platform | CLI for facts and settings | Native CI (workflow lint) | Settings kept as code |
|---|---|---|---|
| GitHub | `gh` | GitHub Actions (actionlint, zizmor) | rulesets JSON, `.github/` templates, CODEOWNERS |
| GitLab (incl. self-hosted) | `glab` | GitLab CI (`glab ci lint`) | `.gitlab/` templates, CODEOWNERS; protected branches and approval rules via the GitLab Terraform provider |
| Gitea / Forgejo / Codeberg | `tea` | Gitea/Forgejo Actions (actionlint) | `.gitea/` templates, CODEOWNERS; branch protection by an admin |
| Bitbucket | REST API (no official CLI) | Bitbucket Pipelines | `.bitbucket/CODEOWNERS`; branch restrictions, default reviewers and PR template in settings |
| Azure DevOps | `az repos` / `az pipelines` | Azure Pipelines | `.azuredevops/` PR template; branch policies in settings |

`assess_readiness.py` reads hosting facts (branch protection, labels, releases, CI timings) through `gh` or `glab`; on other platforms those facts come back `unknown`, to settle as judgements. Use the platform's CLI wherever a step reads or changes the platform, and the platform's change-request name (pull request, merge request) in messages to the user.

## 1. Scope

Take the criteria to fix from the fix plan, or from the user. For each, note its mode in `skills/assess-readiness/criteria.toml` (`fix_mode`) and the failing apps from the report.

Done when: you can list each criterion, its mode and the apps it fails for.

## 2. Workspace

Work in the target repository on a new worktree and branch off an up-to-date default branch: `git fetch origin`, `git worktree add -b readiness/<fixer> ../<repo>-<fixer> origin/<default>`. Check `git worktree list` first and leave other worktrees alone.

Done when: `git branch --show-current` in the worktree prints the new branch.

## 3. Facts

Run `fix_readiness.py facts --repo <worktree>`. Pick tools per ecosystem from `references/readiness-ecosystems.md`, preferring what the repository already uses (an existing linter config, an existing CI system, an existing task runner): extend, never add a second tool for the same job. A new dependency or third-party service is a decision for the user.

Done when: every failing app has its ecosystem and chosen tool named.

## 4. Fix, by mode

- **automated**: make the change. For a generator, show the dry run first, then rerun with `--write`. When a target file exists, merge the generated content into it by hand.
- **interactive**: ask the decisions the fixer skill lists, one question at a time, each with a recommended default; then make the change.
- **guidance**: write a checklist for the person who must act: what to change, where (setting, console, team process), why it matters for agents, and how to verify. Repository settings (branch rules, labels, security features) are applied as code in the repository where the platform supports it; otherwise they are the person's step. Never change live settings through an API or console yourself.

Pin every third-party CI action or image you add to a full commit SHA or digest, and give every new CI job a timeout.

Done when: each criterion has its change made, or its checklist written.

## 5. Commit

One commit per criterion, Conventional Commits: `chore(readiness): <criterion_id> - <what changed>` (`feat`/`ci`/`docs`/`test` where that fits better). Check the staged diff for secrets first.

Done when: `git log` shows one commit per fixed criterion and `git status` is clean.

## 6. Verify

Run the repository's own checks through its task runner (lint, types, tests). Then re-assess the worktree: `assess_readiness.py --repo <worktree> --ref HEAD [--app ...] --previous <report.json>`, with the same apps as the original report. Judgements override file checks: re-judge each criterion you changed against HEAD, citing the files as they are now, and carry over only the judgements for criteria you did not touch.

Done when: every automated or interactive criterion you fixed now passes in the new report, or you state why it does not (e.g. the matcher does not know the chosen tool: add a judgement naming the file). Guidance criteria stay failing until the person acts; list them.

## 7. Hand off

Summarise per criterion: changed files, commit, new result. Offer the `finish-task` skill to push and open the pull request; pushing needs the user's approval. Offer `create-ticket` for guidance checklists the team wants tracked.
