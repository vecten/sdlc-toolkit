---
name: fix-product-experimentation
description: >
  Guide a team to measure product changes and ship them safely behind flags:
  product analytics instrumentation and feature-flag or experiment
  infrastructure, vendor-neutral. Use when a readiness report flags product
  analytics or experiment criteria, or the user asks to "add feature flags",
  "instrument analytics" or "set up experiments".
---

# Fix Product Experimentation

Flags let agents ship small changes safely; analytics tell the team whether a change worked. Both start with product decisions (what to measure, which events are personal data, who owns a flag), so this skill guides a person and then implements what they decide. Follow `references/readiness-fix-protocol.md` (this plugin).

## Fixes

| Criterion | Mode | Fix |
|---|---|---|
| `product_analytics` | guidance | A tracking plan (events, properties, owner, privacy class), then one analytics client wrapper per app sending the planned events |
| `experiment_infrastructure` | guidance | OpenFeature as the flag API with the team's provider, a flag naming and expiry convention, and one flag guarding a real change |

## Guidance to give

1. Is this applicable? A library, CLI or self-hosted product without telemetry consent should be judged `not_applicable` in `assess-readiness` instead of fixed: say so and stop.
2. Tracking plan: the 5–10 events that answer the team's current product questions; the legal basis and consent for each; retention.
3. Flags: provider choice (self-hosted or SaaS), who may flip a flag in production, and when flags are deleted.

## Workflow

### Step 1 — Decide

Walk the person through the guidance; write the decisions into `docs/tracking-plan.md` and `docs/feature-flags.md`.

Done when: both docs exist with an owner, or the criteria are judged not applicable with a rationale.

### Step 2 — Implement what was decided

Add a thin client wrapper per app (one module, injected where used), configured from environment variables; analytics and flags are no-ops when unconfigured, so tests and local runs need no service.

Done when: one planned event is sent and one flag guards a code path, both covered by tests with an in-memory fake.

### Step 3 — Verify

Protocol step 6.
