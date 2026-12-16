.DEFAULT_GOAL := help
SHELL := /bin/bash
.SHELLFLAGS := -euo pipefail -c

READINESS_SCRIPT := skills/assess-readiness/scripts/assess_readiness.py
FIX_SCRIPT := skills/assess-readiness/scripts/fix_readiness.py
REPO ?= .
REF ?= origin/main
ACTIONLINT_PY_VERSION := 1.7.12.25
ZIZMOR_VERSION := 1.33.1
PRE_COMMIT_VERSION := 4.7.0
APPS ?=
OUT ?= readiness-report
REPORT ?= readiness-report.json
GEN ?=
FIXTURE ?=
ARGS ?=

.PHONY: help sync hooks lint format types test secrets workflows preflight eval-fixture readiness fix-plan facts scaffold

help: ## List the targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-11s %s\n", $$1, $$2}'

sync: ## Install the pinned dev tools (pytest, ruff, ty) from uv.lock
	uv sync --locked

hooks: ## Install the pre-commit hooks (ruff, gitleaks) into this clone
	uvx "pre-commit==$(PRE_COMMIT_VERSION)" install

lint: ## Ruff lint and format check
	uv run --locked ruff check .
	uv run --locked ruff format --check .

format: ## Apply ruff fixes and formatting
	uv run --locked ruff check --fix .
	uv run --locked ruff format .

types: ## Type check the helper scripts with ty
	uv run --locked ty check

test: ## Run the offline test suite
	uv run --locked pytest

secrets: ## Scan the git history for secrets with gitleaks (must be installed)
	@command -v gitleaks >/dev/null || { echo "gitleaks is not installed: brew install gitleaks" >&2; exit 1; }
	gitleaks git --redact --no-banner .

workflows: ## Lint the CI workflows (actionlint, zizmor)
	uvx --from "actionlint-py==$(ACTIONLINT_PY_VERSION)" actionlint
	uvx "zizmor==$(ZIZMOR_VERSION)" --offline .github/workflows

preflight: lint types test workflows secrets ## Everything CI checks, before a push

readiness: ## Assess a repo: make readiness REPO=../app REF=origin/main APPS="pkg/a pkg/b" OUT=/tmp/report
	uv run $(READINESS_SCRIPT) --repo "$(REPO)" --ref "$(REF)" $(foreach app,$(APPS),--app "$(app)") \
		--json-out "$(OUT).json" --markdown-out "$(OUT).md"
	@echo "wrote $(OUT).md and $(OUT).json"

fix-plan: ## Ordered fixer plan from a report: make fix-plan REPORT=/tmp/report.json
	uv run $(FIX_SCRIPT) plan --report "$(REPORT)"

facts: ## Stack, env vars and commands of a repo as JSON: make facts REPO=../app REF=HEAD
	uv run $(FIX_SCRIPT) facts --repo "$(REPO)" --ref "$(REF)"

scaffold: ## Dry-run a generator: make scaffold GEN=labels REPO=../app ARGS="--write"
	@test -n "$(GEN)" || { echo "GEN is required, e.g. GEN=labels" >&2; exit 2; }
	uv run $(FIX_SCRIPT) scaffold "$(GEN)" --repo "$(REPO)" $(ARGS)

eval-fixture: ## Create a skill-eval starting repo: make eval-fixture FIXTURE=evals/fixtures/go-cli.json OUT=/tmp/go-cli
	@test -n "$(FIXTURE)" || { echo "FIXTURE is required" >&2; exit 2; }
	uv run scripts/eval_fixture.py "$(FIXTURE)" "$(OUT)"
