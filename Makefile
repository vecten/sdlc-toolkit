.DEFAULT_GOAL := help
SHELL := /bin/bash
.SHELLFLAGS := -euo pipefail -c

READINESS_SCRIPT := skills/assess-readiness/scripts/assess_readiness.py
REPO ?= .
REF ?= origin/main
APPS ?=
OUT ?= readiness-report

.PHONY: help sync lint format types test secrets preflight readiness

help: ## List the targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-10s %s\n", $$1, $$2}'

sync: ## Install the pinned dev tools (pytest, ruff, ty) from uv.lock
	uv sync --locked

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

preflight: lint types test secrets ## Everything to pass before a push

readiness: ## Assess a repo: make readiness REPO=../app REF=origin/main APPS="pkg/a pkg/b" OUT=/tmp/report
	uv run $(READINESS_SCRIPT) --repo "$(REPO)" --ref "$(REF)" $(foreach app,$(APPS),--app "$(app)") \
		--json-out "$(OUT).json" --markdown-out "$(OUT).md"
	@echo "wrote $(OUT).md and $(OUT).json"
