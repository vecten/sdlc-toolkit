from pathlib import Path

import pytest
from readiness.model import HostingCheck, Level
from readiness.rubric import RubricError, extend_rubric, load_rubric, rubric_with_extensions

BASE = load_rubric(
    (Path(__file__).resolve().parents[1] / "criteria.toml").read_text(encoding="utf-8")
)


def by_id(rubric):
    return {criterion.id: criterion for criterion in rubric.criteria}


CI_BUDGET = """
version = "acme-1"

[[criteria]]
id = "ci_budget"
title = "CI feedback within 3 minutes"
pillar = "build_system"
level = 4
scope = "repository"
remediation = "Keep the pull-request pipeline under three minutes."
fix_mode = "interactive"
hosting = "fast_ci"
[criteria.hosting_params]
max_median_minutes = 3
"""


def test_an_extension_adds_a_criterion_without_fixers() -> None:
    rubric = extend_rubric(BASE, CI_BUDGET)
    budget = by_id(rubric)["ci_budget"]
    assert budget.hosting_check is HostingCheck.FAST_CI
    assert budget.hosting_params == {"max_median_minutes": 3.0}
    assert budget.fixers == ()
    assert budget.origin == "acme-1"
    assert len(rubric.criteria) == len(BASE.criteria) + 1


def test_the_combined_version_names_base_and_extension() -> None:
    assert extend_rubric(BASE, CI_BUDGET).version == f"{BASE.version}+acme-1"


def test_base_criteria_keep_the_base_origin() -> None:
    assert by_id(extend_rubric(BASE, CI_BUDGET))["readme"].origin == "base"


def test_an_override_changes_a_base_criterion_threshold_and_level() -> None:
    text = """
version = "acme-2"
[[override]]
id = "fast_ci"
level = 3
[override.hosting_params]
max_median_minutes = 3
"""
    fast_ci = by_id(extend_rubric(BASE, text))["fast_ci"]
    assert fast_ci.level is Level.STANDARDIZED
    assert fast_ci.hosting_params == {"max_median_minutes": 3.0}
    assert fast_ci.origin == "base, overridden by acme-2"


def test_a_disabled_criterion_is_removed_with_a_reason() -> None:
    text = 'version = "acme-3"\n[[disable]]\nid = "product_analytics"\nreason = "internal tool"\n'
    assert "product_analytics" not in by_id(extend_rubric(BASE, text))


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('version = "x"\n[[disable]]\nid = "readme"\n', "reason"),
        ('version = "x"\n[[disable]]\nid = "ghost"\nreason = "r"\n', "ghost"),
        ('version = "x"\n[[override]]\nid = "ghost"\nlevel = 2\n', "ghost"),
        ('version = "x"\n[[override]]\nid = "readme"\nglobs = ["x"]\n', "globs"),
        ('[[disable]]\nid = "readme"\nreason = "r"\n', "version"),
        (CI_BUDGET.replace('id = "ci_budget"', 'id = "readme"'), "readme"),
        (CI_BUDGET.replace("max_median_minutes", "max_minutes"), "max_minutes"),
    ],
)
def test_rejects_invalid_extensions(text: str, message: str) -> None:
    with pytest.raises(RubricError, match=message):
        extend_rubric(BASE, text)


def test_hosting_params_need_a_hosting_check() -> None:
    text = CI_BUDGET.replace('hosting = "fast_ci"\n', "needs_judgement = true\n")
    with pytest.raises(RubricError, match="hosting_params"):
        extend_rubric(BASE, text)


def test_extensions_apply_in_order() -> None:
    second = 'version = "acme-9"\n[[override]]\nid = "ci_budget"\nlevel = 5\n'
    rubric = extend_rubric(extend_rubric(BASE, CI_BUDGET), second)
    assert by_id(rubric)["ci_budget"].level is Level.AUTONOMOUS
    assert rubric.version == f"{BASE.version}+acme-1+acme-9"


def test_an_informational_criterion_is_marked() -> None:
    text = CI_BUDGET.replace(
        'fix_mode = "interactive"', 'fix_mode = "interactive"\ninformational = true'
    )
    assert by_id(extend_rubric(BASE, text))["ci_budget"].informational


def test_rubric_with_extensions_folds_them_in_order() -> None:
    second = 'version = "acme-9"\n[[override]]\nid = "ci_budget"\nlevel = 5\n'
    rubric = rubric_with_extensions(BASE, [CI_BUDGET, second])
    assert rubric.version == f"{BASE.version}+acme-1+acme-9"


def test_the_documented_example_extension_applies_to_the_base_rubric() -> None:
    example = (
        Path(__file__).resolve().parents[3] / "references" / "readiness-extension-example.toml"
    )
    rubric = extend_rubric(BASE, example.read_text(encoding="utf-8"))
    criteria = by_id(rubric)
    assert criteria["ci_budget"].hosting_params == {"max_median_minutes": 3.0}
    assert criteria["adr_index"].informational
    assert criteria["release_frequency"].hosting_params == {
        "window_days": 30.0,
        "minimum_releases": 2.0,
    }
    assert "experiment_infrastructure" not in criteria
