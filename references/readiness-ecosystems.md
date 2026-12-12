# Tools by ecosystem for readiness fixes

Defaults for the `fix-*` skills. The repository's existing choice always wins; for an ecosystem not listed, use its de facto standard and confirm with the user. Ecosystem names match `fix_readiness.py facts`.

## Code quality

| Ecosystem | Linter | Formatter | Type checking |
|---|---|---|---|
| python | ruff | ruff format | ty, mypy or pyright |
| node | ESLint or Biome | Prettier or Biome | TypeScript `strict` (`tsc --noEmit`) |
| go | golangci-lint | gofmt / goimports | compiler + `go vet` |
| rust | clippy | rustfmt | compiler |
| jvm | Checkstyle/PMD (Java), detekt (Kotlin) | google-java-format / Spotless, ktlint | compiler |
| ruby | RuboCop | RuboCop | Sorbet or Steep |
| dotnet | .NET analyzers (`EnableNETAnalyzers`) | `dotnet format` | compiler, `<Nullable>enable</Nullable>` |
| php | PHP_CodeSniffer | PHP-CS-Fixer | PHPStan or Psalm |
| terraform | tflint | `terraform fmt` | `terraform validate` |

Pre-commit hooks: the `pre-commit` framework works for every ecosystem; lefthook or husky where the repo already uses them.

## Build and environment

| Ecosystem | Lockfile | Runtime pin | Dev container feature |
|---|---|---|---|
| python | uv.lock / poetry.lock | `.python-version` | python |
| node | package-lock / pnpm-lock / yarn.lock | `.nvmrc` or `engines` | node |
| go | go.sum | `go` directive in go.mod | go |
| rust | Cargo.lock | `rust-toolchain.toml` | rust |
| jvm | gradle.lockfile / Maven enforcer | `.java-version` or toolchain block | java |
| ruby | Gemfile.lock | `.ruby-version` | ruby |
| dotnet | `packages.lock.json` (`RestorePackagesWithLockFile`) | `global.json` | dotnet |
| php | composer.lock | `platform.php` in composer.json | php |

Cross-ecosystem: `.tool-versions` or `mise.toml` pins several runtimes at once. Task runner: keep the existing one; otherwise `make` (available everywhere) or `just`.

## Testing

| Ecosystem | Unit tests | Integration | Coverage | Flaky handling |
|---|---|---|---|---|
| python | pytest | pytest markers + testcontainers | pytest-cov (`fail_under`) | pytest-randomly, pytest-rerunfailures |
| node | Vitest or Jest | Testcontainers, Playwright | c8/istanbul thresholds | `retry` / `jest.retryTimes` with reporting |
| go | `go test` | build tag `integration`, testcontainers-go | `-coverprofile` | `go test -count` / gotestsum `--rerun-fails` |
| rust | `cargo test` | `tests/` + testcontainers | cargo-llvm-cov / tarpaulin | cargo-nextest retries |
| jvm | JUnit 5 | Testcontainers | JaCoCo rules | Gradle test-retry / Surefire `rerunFailingTestsCount` |
| ruby | RSpec / Minitest | Testcontainers | SimpleCov `minimum_coverage` | rspec-retry |
| dotnet | xUnit / NUnit | Testcontainers | coverlet thresholds | retry attribute with reporting |
| php | PHPUnit / Pest | Testcontainers | PHPUnit coverage + threshold | `--repeat` in CI |

With sharded CI, give every shard the run's seed for randomised order, and combine coverage across shards before enforcing a threshold.

## Security

| Concern | Default (any ecosystem) | Ecosystem-specific |
|---|---|---|
| Secret scanning | gitleaks in CI and pre-commit; platform secret scanning with push protection | - |
| Dependency vulnerabilities | osv-scanner (all lockfiles) | uv audit / pip-audit, npm audit, govulncheck, cargo audit, bundler-audit, `dotnet list package --vulnerable`, composer audit |
| SAST | Semgrep, or CodeQL on GitHub | bandit / ruff `S`, gosec, Brakeman |
| Dependency updates | Renovate (any platform) or Dependabot (GitHub) | - |

## Observability

| Ecosystem | Structured logging | Tracing and metrics | Error tracking |
|---|---|---|---|
| python | structlog or stdlib `logging` + JSON formatter | OpenTelemetry SDK + auto-instrumentation | Sentry SDK |
| node | pino | OpenTelemetry JS | Sentry SDK |
| go | `log/slog` (JSON handler) | OpenTelemetry Go | Sentry Go |
| rust | `tracing` + `tracing-subscriber` (JSON) | `tracing-opentelemetry` | Sentry Rust |
| jvm | Logback/Log4j2 JSON encoder | OpenTelemetry Java agent, Micrometer | Sentry Java |
| ruby | semantic_logger / lograge | OpenTelemetry Ruby | Sentry Ruby |
| dotnet | `ILogger` + JSON console formatter / Serilog | OpenTelemetry .NET | Sentry .NET |
| php | Monolog JSON formatter | OpenTelemetry PHP | Sentry PHP |

OpenTelemetry is the default for tracing and metrics because it is vendor-neutral: the exporter (OTLP) is configuration, the backend is the team's choice.
