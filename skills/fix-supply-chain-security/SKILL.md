---
name: fix-supply-chain-security
description: >
  Secure what agents commit and depend on, in any ecosystem: secret scanning,
  dependency vulnerability scanning, static security analysis, automated
  dependency updates and safe auto-merging. Use when a readiness report flags
  secret, dependency, SAST or dependency-update criteria, or the user asks to
  "scan for secrets", "add Dependabot/Renovate" or "add security scanning".
---

# Fix Supply-Chain Security

Agents write code fast; scanners and update bots keep what they add safe. Follow `references/readiness-fix-protocol.md` (this plugin); tools in `references/readiness-ecosystems.md` → Security.

## Fixes

| Criterion | Mode | Fix |
|---|---|---|
| `secret_scanning` | interactive | gitleaks in CI (on the change request's commit range) and in pre-commit; on GitLab the Secret-Detection template; checklist for an admin to enable the platform's secret scanning and push protection where it has them (GitHub, GitLab) |
| `dependency_scanning` | automated | A CI job auditing every lockfile (osv-scanner, or the ecosystem auditor), on pull requests and weekly |
| `static_analysis_security` | automated | Semgrep in CI on any platform, CodeQL on GitHub, the SAST template on GitLab, or the ecosystem's SAST rules in the linter |
| `dependency_updates` | interactive | `fix_readiness.py scaffold dependency-updates --tool dependabot|renovate`: one entry per detected ecosystem, workspace members covered by their root |
| `automated_dependency_merges` | interactive | `--automerge`: patch updates merge themselves once required checks pass |
| `pre_commit_hooks` | automated | Secondary to `fix-code-quality`: add the secret-scan hook |

## Decisions to ask (interactive)

1. Update tool: Renovate (any platform; app or self-hosted runner) or, on GitHub only, Dependabot. The generator refuses Dependabot elsewhere.
2. Auto-merge scope (recommended: patch only, and only with required checks and branch protection on).
3. Existing findings: fix now, or baseline (gitleaks `.gitleaksignore`, a SAST baseline) with an issue per finding.

## Workflow

### Step 1 — Scan first

Run gitleaks over the full history and the dependency auditor locally before adding gates.

Done when: you know the current findings; any live secret is reported to the user at once for rotation (never printed in full).

### Step 2 — Add the gates

Add the CI jobs, hooks and update config. Pin scanner versions and actions to commit SHAs. For the auto-merge workflow, replace the `<pin-to-commit-sha>` placeholder with a real SHA.

Done when: CI runs every scanner on a pull request and the update config validates (e.g. Renovate's `renovate-config-validator`).

### Step 3 — Verify

Protocol step 6, plus the admin checklist for platform features (secret scanning, push protection, allowing auto-merge).
