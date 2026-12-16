---
name: fix-observability
description: >
  Make running services observable in any language: structured logging,
  distributed tracing, metrics and error tracking, vendor-neutral by default.
  Use when a readiness report flags logging, tracing, metrics or error
  tracking criteria, or the user asks to "add structured logging", "add
  OpenTelemetry" or "set up error tracking".
---

# Fix Observability

Agents debug from evidence: structured logs, traces and metrics tell them what happened in production. Follow `references/readiness-fix-protocol.md` (this plugin); libraries in `references/readiness-ecosystems.md` → Observability. These are code changes in every service, so each is interactive and lands per app.

## Fixes

| Criterion | Mode | Fix |
|---|---|---|
| `structured_logging` | interactive | One logging setup per app emitting JSON with level, logger, message, a correlation/run id and context fields; existing log calls keep working |
| `distributed_tracing` | interactive | OpenTelemetry SDK with auto-instrumentation for the app's framework and clients; context propagated across calls; OTLP exporter configured by environment |
| `metrics` | interactive | OpenTelemetry metrics (or the existing Prometheus client) for request rate, errors and latency per endpoint or job |
| `error_tracking` | interactive | The error tracker's SDK initialised at startup with release and environment tags, unhandled errors reported, secrets scrubbed |

## Decisions to ask (interactive)

1. Which apps are long-running services (they need all four) and which are CLIs or jobs (logging and error tracking).
2. Backend for traces, metrics and errors (any OTLP backend; an error tracker the team uses). With none chosen, ship the instrumentation with exporters off by default and record the choice as an open decision.
3. Fields that must never be logged (PII, secrets) for the scrubber.

## Workflow

### Step 1 — Find the seams

Per app, find startup (where to initialise), the HTTP/RPC framework and clients (for auto-instrumentation) and the current logging calls.

Done when: each app has its init point and framework named.

### Step 2 — Instrument

Add one setup module per app, initialised at startup, configured from environment variables (add them to `.env.example`). Keep instrumentation at the edges; business logic stays free of tracing calls except deliberate spans.

Done when: running the app locally prints JSON logs, and with a local collector (e.g. the OpenTelemetry Collector or Jaeger in the compose file) shows traces and metrics.

### Step 3 — Verify

Protocol step 6, plus: a test asserting a log line is valid JSON with the correlation id.
