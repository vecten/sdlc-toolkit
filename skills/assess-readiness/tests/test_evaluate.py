from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fakes import InMemoryRepoFiles, criterion, hosting_facts
from readiness.evaluate import evaluate, missing_apps
from readiness.model import (
    NO_JUDGEMENTS,
    ROOT_APP,
    AppPath,
    CriterionId,
    FileMatch,
    HostingCheck,
    HostingFacts,
    Judgement,
    Judgements,
    Outcome,
    Rubric,
    Scope,
)

NOW = datetime(2026, 12, 12, tzinfo=UTC)


def outcomes(
    criteria: list,
    files: dict[str, str],
    *,
    apps: tuple[AppPath, ...] = (ROOT_APP,),
    facts: HostingFacts | None = None,
    judgements: Judgements = NO_JUDGEMENTS,
) -> dict[tuple[str, str], Outcome]:
    results = evaluate(
        Rubric(version="test", criteria=tuple(criteria)),
        InMemoryRepoFiles(files),
        apps=apps,
        facts=facts or hosting_facts(),
        judgements=judgements,
        now=NOW,
    )
    return {
        (result.criterion.id, app_result.app): app_result.outcome
        for result in results
        for app_result in result.app_results
    }


README = criterion("readme", file_matches=[FileMatch(globs=("README*",))])


def test_a_matching_path_passes() -> None:
    assert outcomes([README], {"README.md": ""}) == {("readme", "."): Outcome.PASS}


def test_no_matching_path_fails() -> None:
    assert outcomes([README], {"src/main.py": ""}) == {("readme", "."): Outcome.FAIL}


def test_double_star_matches_files_at_any_depth_including_the_top() -> None:
    tests = criterion("unit_tests", file_matches=[FileMatch(globs=("**/test_*.py",))])
    assert outcomes([tests], {"test_a.py": ""})[("unit_tests", ".")] is Outcome.PASS
    assert outcomes([tests], {"a/b/test_a.py": ""})[("unit_tests", ".")] is Outcome.PASS


def test_contains_needs_the_text_in_a_matching_file() -> None:
    linter = criterion(
        "linter", file_matches=[FileMatch(globs=("pyproject.toml",), contains=r"^\[tool\.ruff")]
    )
    assert outcomes([linter], {"pyproject.toml": "[tool.ruff]\n"})[("linter", ".")] is Outcome.PASS
    assert outcomes([linter], {"pyproject.toml": "[project]\n"})[("linter", ".")] is Outcome.FAIL


def test_contains_can_ignore_case() -> None:
    hooks = criterion(
        "hooks", file_matches=[FileMatch(globs=("*.md",), contains="pre-commit", ignore_case=True)]
    )
    assert outcomes([hooks], {"README.md": "PRE-COMMIT"})[("hooks", ".")] is Outcome.PASS


def test_application_criteria_are_scored_per_app() -> None:
    tests = criterion(
        "unit_tests",
        scope=Scope.APPLICATION,
        file_matches=[FileMatch(globs=("**/test_*.py",))],
    )
    result = outcomes(
        [tests],
        {"apps/api/tests/test_x.py": "", "apps/web/src/index.ts": ""},
        apps=(AppPath("apps/api"), AppPath("apps/web")),
    )
    assert result == {
        ("unit_tests", "apps/api"): Outcome.PASS,
        ("unit_tests", "apps/web"): Outcome.FAIL,
    }


def test_an_app_path_does_not_match_a_sibling_with_the_same_prefix() -> None:
    tests = criterion(
        "unit_tests", scope=Scope.APPLICATION, file_matches=[FileMatch(globs=("**/test_*.py",))]
    )
    result = outcomes([tests], {"apps/api-v2/test_x.py": ""}, apps=(AppPath("apps/api"),))
    assert result[("unit_tests", "apps/api")] is Outcome.FAIL


def test_inherited_configuration_at_the_root_counts_for_each_app() -> None:
    linter = criterion(
        "linter",
        scope=Scope.APPLICATION,
        inherit_from_root=True,
        file_matches=[FileMatch(globs=("ruff.toml",))],
    )
    result = outcomes([linter], {"ruff.toml": ""}, apps=(AppPath("apps/api"),))
    assert result[("linter", "apps/api")] is Outcome.PASS


def test_without_inheritance_root_files_do_not_count_for_an_app() -> None:
    tests = criterion(
        "unit_tests", scope=Scope.APPLICATION, file_matches=[FileMatch(globs=("**/test_*.py",))]
    )
    result = outcomes([tests], {"tests/test_root.py": ""}, apps=(AppPath("apps/api"),))
    assert result[("unit_tests", "apps/api")] is Outcome.FAIL


def test_repository_criteria_are_scored_once_for_the_root() -> None:
    result = outcomes([README], {"README.md": ""}, apps=(AppPath("a"), AppPath("b")))
    assert result == {("readme", "."): Outcome.PASS}


def test_a_criterion_needing_judgement_waits_for_review() -> None:
    logging = criterion(
        "structured_logging",
        needs_judgement=True,
        file_matches=[FileMatch(globs=("**/*.py",), contains="structlog")],
    )
    assert outcomes([logging], {"a.py": "import structlog"})[("structured_logging", ".")] is (
        Outcome.NEEDS_REVIEW
    )


def test_a_judgement_for_all_apps_decides_the_outcome() -> None:
    judgements = Judgements(
        for_all_apps={CriterionId("readme"): Judgement(Outcome.NOT_APPLICABLE, "template repo")},
        for_one_app={},
    )
    result = outcomes([README], {}, judgements=judgements)
    assert result[("readme", ".")] is Outcome.NOT_APPLICABLE


def test_a_judgement_for_one_app_beats_one_for_all_apps() -> None:
    tests = criterion(
        "unit_tests", scope=Scope.APPLICATION, file_matches=[FileMatch(globs=("**/test_*.py",))]
    )
    judgements = Judgements(
        for_all_apps={CriterionId("unit_tests"): Judgement(Outcome.FAIL, "too thin")},
        for_one_app={(CriterionId("unit_tests"), AppPath("b")): Judgement(Outcome.PASS, "covered")},
    )
    result = outcomes([tests], {}, apps=(AppPath("a"), AppPath("b")), judgements=judgements)
    assert result == {("unit_tests", "a"): Outcome.FAIL, ("unit_tests", "b"): Outcome.PASS}


def test_a_judged_result_carries_the_rationale_as_evidence() -> None:
    judgements = Judgements(
        for_all_apps={CriterionId("readme"): Judgement(Outcome.PASS, "README.rst is the readme")},
        for_one_app={},
    )
    [result] = evaluate(
        Rubric(version="test", criteria=(README,)),
        InMemoryRepoFiles({}),
        apps=(ROOT_APP,),
        facts=hosting_facts(),
        judgements=judgements,
        now=NOW,
    )
    assert result.app_results[0].judged
    assert "README.rst is the readme" in result.app_results[0].evidence[0]


BRANCH_PROTECTION = criterion("branch_protection", hosting_check=HostingCheck.BRANCH_PROTECTION)


@pytest.mark.parametrize(
    ("protected", "expected"),
    [(True, Outcome.PASS), (False, Outcome.FAIL), (None, Outcome.UNKNOWN)],
)
def test_branch_protection_follows_the_github_fact(
    protected: bool | None, expected: Outcome
) -> None:
    facts = hosting_facts(branch_protected=protected)
    assert outcomes([BRANCH_PROTECTION], {}, facts=facts)[("branch_protection", ".")] is expected


SECRET_SCANNING = criterion(
    "secret_scanning",
    hosting_check=HostingCheck.SECRET_SCANNING,
    file_matches=[FileMatch(globs=(".github/workflows/*",), contains="gitleaks")],
)


def test_a_file_match_passes_even_when_the_github_fact_is_unknown() -> None:
    files = {".github/workflows/ci.yml": "run: gitleaks git"}
    assert outcomes([SECRET_SCANNING], files)[("secret_scanning", ".")] is Outcome.PASS


def test_the_github_fact_passes_when_files_do_not() -> None:
    facts = hosting_facts(secret_scanning_enabled=True)
    assert outcomes([SECRET_SCANNING], {}, facts=facts)[("secret_scanning", ".")] is Outcome.PASS


def test_no_file_match_and_an_unknown_github_fact_is_unknown() -> None:
    assert outcomes([SECRET_SCANNING], {})[("secret_scanning", ".")] is Outcome.UNKNOWN


def test_no_file_match_and_a_negative_github_fact_fails() -> None:
    facts = hosting_facts(secret_scanning_enabled=False)
    assert outcomes([SECRET_SCANNING], {}, facts=facts)[("secret_scanning", ".")] is Outcome.FAIL


LABELS = criterion("issue_labels", hosting_check=HostingCheck.CUSTOM_LABELS)


def test_only_github_default_labels_fail() -> None:
    defaults = ["bug", "documentation", "duplicate", "enhancement", "good first issue"]
    facts = hosting_facts(label_names=defaults)
    assert outcomes([LABELS], {}, facts=facts)[("issue_labels", ".")] is Outcome.FAIL


def test_a_label_beyond_the_defaults_passes() -> None:
    facts = hosting_facts(label_names=["bug", "area: billing"])
    assert outcomes([LABELS], {}, facts=facts)[("issue_labels", ".")] is Outcome.PASS


FAST_CI = criterion("fast_ci", hosting_check=HostingCheck.FAST_CI)


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [
        ([4.0, 6.0, 30.0], Outcome.PASS),
        ([12.0, 15.0, 3.0], Outcome.FAIL),
        ([], Outcome.UNKNOWN),
    ],
)
def test_fast_ci_uses_the_median_feedback_time(minutes: list[float], expected: Outcome) -> None:
    facts = hosting_facts(pr_feedback_minutes=minutes)
    assert outcomes([FAST_CI], {}, facts=facts)[("fast_ci", ".")] is expected


RELEASES = criterion("release_frequency", hosting_check=HostingCheck.RELEASE_FREQUENCY)


def test_three_releases_in_ninety_days_pass() -> None:
    dates = [NOW - timedelta(days=days) for days in (1, 40, 89)]
    facts = hosting_facts(release_dates=dates)
    assert outcomes([RELEASES], {}, facts=facts)[("release_frequency", ".")] is Outcome.PASS


def test_upcoming_releases_do_not_count() -> None:
    dates = [NOW - timedelta(days=1), NOW + timedelta(days=5), NOW + timedelta(days=30)]
    facts = hosting_facts(release_dates=dates)
    assert outcomes([RELEASES], {}, facts=facts)[("release_frequency", ".")] is Outcome.FAIL


def test_releases_older_than_ninety_days_do_not_count() -> None:
    dates = [NOW - timedelta(days=days) for days in (1, 40, 91)]
    facts = hosting_facts(release_dates=dates)
    assert outcomes([RELEASES], {}, facts=facts)[("release_frequency", ".")] is Outcome.FAIL


def test_apps_missing_from_the_tree_are_reported() -> None:
    paths = ["apps/api/main.py", "README.md"]
    assert missing_apps(paths, [AppPath("apps/api"), AppPath("apps/ap"), ROOT_APP]) == ["apps/ap"]


def test_excluded_paths_never_match() -> None:
    metrics = criterion(
        "metrics",
        file_matches=[
            FileMatch(globs=("**/*.py",), contains="statsd", exclude=("**/tests/**",)),
        ],
    )
    files = {"pkg/tests/test_dag.py": "statsd_host", "pkg/app.py": "import logging"}
    assert outcomes([metrics], files)[("metrics", ".")] is Outcome.FAIL
    files["pkg/metrics.py"] = "from statsd import StatsClient"
    assert outcomes([metrics], files)[("metrics", ".")] is Outcome.PASS


def test_a_forbidden_match_fails_a_criterion_that_otherwise_passes() -> None:
    agents = replace(
        criterion("agents_md", file_matches=[FileMatch(globs=("AGENTS.md",))]),
        forbidden=(FileMatch(globs=("AGENTS.md",), contains="<!-- fill:"),),
    )
    assert outcomes([agents], {"AGENTS.md": "# Rules\n"})[("agents_md", ".")] is Outcome.PASS
    result = outcomes([agents], {"AGENTS.md": "<!-- fill: purpose -->"})
    assert result[("agents_md", ".")] is Outcome.FAIL


def test_a_forbidden_match_names_the_file_as_evidence() -> None:
    agents = replace(
        criterion("agents_md", file_matches=[FileMatch(globs=("AGENTS.md",))]),
        forbidden=(FileMatch(globs=("AGENTS.md",), contains="<!-- fill:"),),
    )
    [result] = evaluate(
        Rubric(version="test", criteria=(agents,)),
        InMemoryRepoFiles({"AGENTS.md": "<!-- fill: purpose -->"}),
        apps=(ROOT_APP,),
        facts=hosting_facts(),
        judgements=NO_JUDGEMENTS,
        now=NOW,
    )
    evidence = result.app_results[0].evidence
    assert any("forbidden" in item and "AGENTS.md" in item for item in evidence)


def test_fast_ci_reads_its_threshold_from_the_criterion() -> None:
    budget = replace(FAST_CI, hosting_params={"max_median_minutes": 3.0})
    facts = hosting_facts(pr_feedback_minutes=[4.0, 5.0, 6.0])
    assert outcomes([budget], {}, facts=facts)[("fast_ci", ".")] is Outcome.FAIL
    assert outcomes([FAST_CI], {}, facts=facts)[("fast_ci", ".")] is Outcome.PASS


def test_release_frequency_reads_its_window_and_minimum() -> None:
    strict = replace(RELEASES, hosting_params={"window_days": 30.0, "minimum_releases": 2.0})
    dates = [NOW - timedelta(days=days) for days in (1, 40, 60)]
    facts = hosting_facts(release_dates=dates)
    assert outcomes([strict], {}, facts=facts)[("release_frequency", ".")] is Outcome.FAIL
