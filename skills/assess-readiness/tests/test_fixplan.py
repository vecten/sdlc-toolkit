import json
import json as json_module
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from fakes import InMemoryRepoFiles, criterion, hosting_facts
from readiness.assessment import build_assessment
from readiness.fixplan import UNASSIGNED_FIXER, parse_report_for_fixes, plan_fixes
from readiness.fixplan_render import render_fix_plan
from readiness.model import (
    NO_JUDGEMENTS,
    AppPath,
    FileMatch,
    FixerName,
    FixMode,
    Level,
    Rubric,
    Scope,
)
from readiness.serialization import InputError, assessment_to_json


def fixable(
    criterion_id: str,
    fixers: tuple[str, ...],
    *,
    level: Level = Level.FUNCTIONAL,
    mode: FixMode = FixMode.AUTOMATED,
    globs: tuple[str, ...] = (),
    scope: Scope = Scope.REPOSITORY,
    needs_judgement: bool = False,
):
    return replace(
        criterion(
            criterion_id,
            level=level,
            scope=scope,
            file_matches=[FileMatch(globs=globs or (f"{criterion_id}.marker",))],
            needs_judgement=needs_judgement,
        ),
        fixers=tuple(FixerName(name) for name in fixers),
        fix_mode=mode,
    )


RUBRIC = Rubric(
    version="test",
    criteria=(
        fixable("readme", ("fix-agent-docs",), globs=("README*",)),
        fixable("linter", ("fix-code-quality",), mode=FixMode.INTERACTIVE),
        fixable("formatter", ("fix-code-quality",)),
        fixable(
            "unit_tests",
            ("fix-test-suite", "fix-ci-pipeline"),
            scope=Scope.APPLICATION,
            globs=("**/test_*.py",),
        ),
        fixable("agents_md", ("fix-agent-docs",), level=Level.DOCUMENTED),
        fixable(
            "branch_protection",
            ("fix-repo-governance",),
            level=Level.DOCUMENTED,
            mode=FixMode.GUIDANCE,
        ),
        fixable(
            "structured_logging",
            ("fix-observability",),
            level=Level.STANDARDIZED,
            needs_judgement=True,
        ),
    ),
)


def report(files: dict[str, str], apps: tuple[str, ...] = ("a", "b")) -> str:
    assessment = build_assessment(
        rubric=RUBRIC,
        files=InMemoryRepoFiles(files),
        apps=tuple(AppPath(app) for app in apps),
        facts=hosting_facts(),
        judgements=NO_JUDGEMENTS,
        assessed_at=datetime(2026, 12, 12, tzinfo=UTC),
        repository="acme/widgets",
        ref="origin/main",
        commit="abc123",
    )
    return assessment_to_json(assessment)


FILES = {"README.md": "", "a/test_x.py": "", "a/x.py": "", "b/y.py": ""}


def test_plan_lists_only_failing_criteria_grouped_by_primary_fixer() -> None:
    plan = plan_fixes(RUBRIC, parse_report_for_fixes(report(FILES)))
    by_fixer = {task.fixer: [item.criterion.id for item in task.items] for task in plan.tasks}
    assert by_fixer == {
        "fix-code-quality": ["linter", "formatter"],
        "fix-test-suite": ["unit_tests"],
        "fix-agent-docs": ["agents_md"],
        "fix-repo-governance": ["branch_protection"],
    }


def test_fixers_holding_the_blocking_level_come_first() -> None:
    plan = plan_fixes(RUBRIC, parse_report_for_fixes(report(FILES)))
    assert plan.achieved_level is Level.FUNCTIONAL
    assert [task.fixer for task in plan.tasks][:2] == ["fix-code-quality", "fix-test-suite"]


def test_a_repository_past_a_level_works_on_the_level_it_must_clear_next() -> None:
    document = json.loads(report(FILES))
    document["achieved_level"] = int(Level.DOCUMENTED)
    plan = plan_fixes(RUBRIC, parse_report_for_fixes(json.dumps(document)))
    fixers = [task.fixer for task in plan.tasks]
    assert fixers[:2] == ["fix-agent-docs", "fix-repo-governance"]
    agent_docs = next(task for task in plan.tasks if task.fixer == "fix-agent-docs")
    assert [item.criterion.id for item in agent_docs.items] == ["agents_md"]


def test_an_item_names_its_failing_apps_mode_and_secondary_fixers() -> None:
    plan = plan_fixes(RUBRIC, parse_report_for_fixes(report(FILES)))
    [task] = [task for task in plan.tasks if task.fixer == "fix-test-suite"]
    [item] = task.items
    assert item.failing_apps == ("b",)
    assert item.criterion.fix_mode is FixMode.AUTOMATED
    assert item.also_fixed_by == ("fix-ci-pipeline",)
    assert item.score == 0.5


def test_unresolved_criteria_are_listed_for_judgement_not_fixing() -> None:
    plan = plan_fixes(RUBRIC, parse_report_for_fixes(report(FILES)))
    assert plan.to_judge == ("structured_logging",)
    assert all(
        item.criterion.id != "structured_logging" for task in plan.tasks for item in task.items
    )


def test_a_fully_passing_report_has_nothing_to_fix() -> None:
    files = {
        **FILES,
        "b/test_y.py": "",
        "linter.marker": "",
        "formatter.marker": "",
        "agents_md.marker": "",
        "branch_protection.marker": "",
        "structured_logging.marker": "",
    }
    plan = plan_fixes(RUBRIC, parse_report_for_fixes(report(files)))
    assert plan.tasks == ()


def test_a_report_criterion_missing_from_the_rubric_is_rejected() -> None:
    document = json.loads(report(FILES))
    document["criteria"].append({"id": "ghost", "score": 0.0, "apps": []})
    with pytest.raises(InputError, match="ghost"):
        plan_fixes(RUBRIC, parse_report_for_fixes(json.dumps(document)))


def test_a_rubric_version_mismatch_is_noted() -> None:
    document = json.loads(report(FILES))
    document["rubric_version"] = "older"
    plan = plan_fixes(RUBRIC, parse_report_for_fixes(json.dumps(document)))
    assert any("older" in note for note in plan.notes)


def test_rejects_a_report_without_criteria() -> None:
    with pytest.raises(InputError, match="criteria"):
        parse_report_for_fixes(json.dumps({"achieved_level": 1, "rubric_version": "x"}))


def test_rendered_plan_names_each_fixer_mode_and_criterion() -> None:
    plan = plan_fixes(RUBRIC, parse_report_for_fixes(report(FILES)))
    text = render_fix_plan(plan)
    assert "fix-code-quality" in text
    assert "linter" in text
    assert "interactive" in text
    assert "guidance" in text
    assert "structured_logging" in text
    assert text.index("fix-code-quality") < text.index("fix-repo-governance")


def test_a_criterion_without_fixers_is_planned_as_unassigned() -> None:
    rubric = Rubric(
        version="test",
        criteria=(*RUBRIC.criteria, replace(fixable("ci_budget", ("fix-ci-pipeline",)), fixers=())),
    )
    files = {**FILES}
    report_text = report(files).replace('"rubric_version": "test"', '"rubric_version": "test"')
    document = json_module.loads(report_text)
    document["criteria"].append(
        {
            "id": "ci_budget",
            "score": 0.0,
            "apps": [{"app": ".", "outcome": "fail", "evidence": [], "judged": False}],
        }
    )
    plan = plan_fixes(rubric, parse_report_for_fixes(json_module.dumps(document)))
    assert any(task.fixer == UNASSIGNED_FIXER for task in plan.tasks)
    text = render_fix_plan(plan)
    assert "add ci_budget" in text.split("no fixer skill", 1)[1]
