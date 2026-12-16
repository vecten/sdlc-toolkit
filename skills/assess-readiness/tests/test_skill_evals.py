"""Readiness skills ship skill-creator evals; a human runs them, since running calls a model."""

import json
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest
from eval_fixture import load_fixture
from fakes import InMemoryRepoFiles
from readiness.assessment import build_assessment
from readiness.model import NO_JUDGEMENTS, UNAVAILABLE_HOSTING_FACTS, AppPath
from readiness.rubric import load_rubric

SKILLS_DIR = Path(__file__).resolve().parents[2]
CRITERIA = SKILLS_DIR / "assess-readiness" / "criteria.toml"
FIXTURES = SKILLS_DIR.parent / "evals" / "fixtures"
READINESS_SKILLS = sorted(
    ["assess-readiness", *(path.name for path in SKILLS_DIR.glob("fix-*") if path.is_dir())]
)


SCRIPTS = SKILLS_DIR / "assess-readiness" / "scripts"
COMMAND_LINES = (
    ("assess_readiness.py",),
    ("fix_readiness.py", "plan"),
    ("fix_readiness.py", "facts"),
    ("fix_readiness.py", "scaffold"),
)
OPTION = re.compile(r"--[a-z][a-z-]*")


def evals(skill: str) -> dict:
    return json.loads((SKILLS_DIR / skill / "evals" / "evals.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("skill", READINESS_SKILLS)
def test_evals_follow_the_skill_creator_schema(skill: str) -> None:
    document = evals(skill)
    assert document["skill_name"] == skill
    cases = document["evals"]
    assert cases
    assert [case["id"] for case in cases] == list(range(1, len(cases) + 1))
    for case in cases:
        assert case["prompt"].strip()
        assert case["expected_output"].strip()
        assert case["expectations"]
        assert all(isinstance(item, str) and item.strip() for item in case["expectations"])
        for file in case["files"]:
            path = (SKILLS_DIR / skill / "evals" / file).resolve()
            assert path.is_file(), (skill, file)
            if path.parent.name == "fixtures":
                load_fixture(path.read_text(encoding="utf-8"))


def test_every_criterion_is_exercised_by_an_eval_of_one_of_its_fixers() -> None:
    rubric = load_rubric(CRITERIA.read_text(encoding="utf-8"))
    for criterion in rubric.criteria:
        texts = [json.dumps(evals(fixer)) for fixer in criterion.fixers]
        assert any(f"`{criterion.id}`" in text for text in texts), criterion.id


@dataclass(frozen=True, slots=True)
class FixtureAssessment:
    level: int
    outcomes: dict[str, dict[str, str]]


def assess_fixture(name: str, apps: tuple[str, ...] = (".",)) -> FixtureAssessment:
    """Outcome per criterion and app for a fixture, scored with the bundled rubric."""
    fixture = load_fixture((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    assessment = build_assessment(
        rubric=load_rubric(CRITERIA.read_text(encoding="utf-8")),
        files=InMemoryRepoFiles(fixture.files),
        apps=tuple(AppPath(app) for app in apps),
        facts=UNAVAILABLE_HOSTING_FACTS,
        judgements=NO_JUDGEMENTS,
        assessed_at=datetime(2026, 12, 12, tzinfo=UTC),
        repository=name,
        ref="HEAD",
        commit="fixture",
    )
    outcomes = {
        str(result.criterion.id): {str(item.app): item.outcome.value for item in result.app_results}
        for result in assessment.results
    }
    return FixtureAssessment(level=int(assessment.achieved_level), outcomes=outcomes)


def test_python_service_fixture_starts_where_its_evals_say() -> None:
    assessed = assess_fixture("python-service")
    outcomes = assessed.outcomes
    assert assessed.level == 1
    level_one_gaps = {"linter", "type_checker", "formatter", "build_documented"}
    assert {criterion for criterion in level_one_gaps if outcomes[criterion]["."] == "fail"} == (
        level_one_gaps
    )
    assert outcomes["structured_logging"]["."] == "needs_review"


def test_node_monorepo_fixture_starts_where_its_evals_say() -> None:
    outcomes = assess_fixture("node-monorepo", apps=("apps/web", "apps/api")).outcomes
    assert outcomes["unit_tests"] == {"apps/web": "fail", "apps/api": "pass"}
    assert outcomes["local_services"]["."] == "pass"
    assert outcomes["dependencies_locked"] == {"apps/web": "pass", "apps/api": "pass"}
    assert outcomes["devcontainer"]["."] == "fail"
    assert outcomes["env_template"] == {"apps/web": "fail", "apps/api": "fail"}


def test_go_cli_fixture_starts_where_its_evals_say() -> None:
    outcomes = assess_fixture("go-cli").outcomes
    assert outcomes["agents_md"]["."] == "fail"
    assert outcomes["ci_validates_changes"]["."] == "fail"
    assert outcomes["readme"]["."] == "pass"


def test_every_option_an_eval_names_exists_in_the_scripts() -> None:
    known: set[str] = set()
    for script, *subcommand in COMMAND_LINES:
        help_text = subprocess.run(
            [sys.executable, str(SCRIPTS / script), *subcommand, "--help"],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        ).stdout
        known.update(OPTION.findall(help_text))
    named = {
        option for skill in READINESS_SKILLS for option in OPTION.findall(json.dumps(evals(skill)))
    }
    assert named - known == set()
