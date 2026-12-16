---
name: fix-repo-governance
description: >
  Set up the repository rules and intake that let agents pick up and land work:
  branch protection, CODEOWNERS, issue and pull request templates, and a label
  scheme, on any hosting platform. Use when a readiness report flags branch
  protection, CODEOWNERS, template or label criteria, or the user asks to
  "protect main", "add CODEOWNERS", "add issue templates" or "set up labels".
---

# Fix Repo Governance

Well-formed issues give agents work they can start; protected branches and owners make sure a human reviews what they land. Follow `references/readiness-fix-protocol.md` (this plugin). Settings are kept as code in the repository and applied by a person with admin rights.

## Fixes

| Criterion | Mode | Fix |
|---|---|---|
| `pr_template` | automated | `fix_readiness.py scaffold pr-template` (summary, why, testing, risk) |
| `issue_templates` | automated | `fix_readiness.py scaffold issue-templates` (bug, feature, task: forms on GitHub and Gitea/Forgejo, Markdown on GitLab; settings on Bitbucket and Azure DevOps) |
| `issue_labels` | interactive | `fix_readiness.py scaffold labels`: type, priority, status and one area per component, as a file kept in the repo and synced by a pinned workflow or the platform CLI |
| `codeowners` | interactive | `fix_readiness.py scaffold codeowners --default-owner @org/team --owner path=@team …` |
| `branch_protection` | guidance | Branch rules kept as code where the platform allows (a GitHub ruleset JSON, GitLab protected branches and approval rules in Terraform), requiring reviewed changes, code-owner approval and passing checks, plus the steps for an admin to apply them; elsewhere, the admin checklist alone |

## Decisions to ask (interactive)

1. Owners: the default owning team and the owner of each area (handles or teams that exist on the platform).
2. Labels: keep, rename or delete existing labels that clash with the scheme.
3. For the ruleset (to write into the guidance): required approvals, required checks, who may bypass.

## Workflow

### Step 1 — Generate

Run the generators as dry runs, show them, then `--write`. Point the issue templates' labels at the label scheme.

Done when: the files are written and their labels match `labels.yml`.

### Step 2 — Settings as code

Write the ruleset file with the agreed values and a label-sync job (a pinned CI action, or the platform CLI: `gh label`, `glab label`, `tea labels`). Write the admin checklist: import the ruleset, enable it, run the label sync once, verify with a test pull request.

Done when: the files exist and the checklist names who applies them.

### Step 3 — Verify

Protocol step 6. `branch_protection` and `issue_labels` pass only after the admin applies the settings; re-assess then.
