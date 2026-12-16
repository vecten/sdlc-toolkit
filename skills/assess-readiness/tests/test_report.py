from dataclasses import replace
from datetime import UTC, datetime

from fakes import InMemoryRepoFiles, criterion, hosting_facts
from readiness.assessment import build_assessment
from readiness.model import (
    NO_JUDGEMENTS,
    ROOT_APP,
    Assessment,
    CriterionId,
    FileMatch,
    HostingCheck,
    Level,
    PreviousAssessment,
    Rubric,
)
from readiness.report import render_markdown

RUBRIC = Rubric(
    version="test",
    criteria=(
        criterion("readme", file_matches=[FileMatch(globs=("README*",))]),
        criterion("linter", file_matches=[FileMatch(globs=("ruff.toml",))]),
        criterion(
            "agents_md", level=Level.DOCUMENTED, file_matches=[FileMatch(globs=("AGENTS.md",))]
        ),
    ),
)


def assessment(files: dict[str, str]) -> Assessment:
    return build_assessment(
        rubric=RUBRIC,
        files=InMemoryRepoFiles(files),
        apps=(ROOT_APP,),
        facts=hosting_facts(),
        judgements=NO_JUDGEMENTS,
        assessed_at=datetime(2026, 12, 12, tzinfo=UTC),
        repository="acme/widgets",
        ref="origin/main",
        commit="abc123",
    )


def test_report_states_the_level_and_the_approximation() -> None:
    text = render_markdown(assessment({"README.md": ""}), previous=None)
    assert "Level 1 (Functional)" in text
    assert "not Factory" in text
    assert "acme/widgets" in text
    assert "abc123" in text


def test_report_lists_failing_criteria_with_their_remediation() -> None:
    text = render_markdown(assessment({"README.md": ""}), previous=None)
    assert "linter" in text
    assert "add linter" in text


def test_report_shows_what_changed_since_the_previous_assessment() -> None:
    previous = PreviousAssessment(
        achieved_level=Level.FUNCTIONAL,
        commit="old999",
        rubric_version="test",
        scores={
            CriterionId("readme"): 1.0,
            CriterionId("linter"): 0.0,
            CriterionId("agents_md"): 1.0,
        },
    )
    text = render_markdown(assessment({"README.md": "", "ruff.toml": ""}), previous=previous)
    assert "old999" in text
    assert "Improved" in text
    assert "Regressed" in text
    improved = text.split("Improved")[1].split("Regressed")[0]
    assert "linter" in improved
    regressed = text.split("Regressed")[1]
    assert "agents_md" in regressed


def test_comparing_across_rubric_versions_warns() -> None:
    previous = PreviousAssessment(
        achieved_level=Level.FUNCTIONAL,
        commit="old999",
        rubric_version="older",
        scores={},
    )
    text = render_markdown(assessment({"README.md": ""}), previous=previous)
    assert "rubric changed from older to test" in text


def test_report_marks_custom_and_informational_criteria() -> None:
    custom = replace(
        criterion("ci_budget", file_matches=[FileMatch(globs=("x",))]),
        origin="acme-1",
        informational=True,
    )
    assessment_with_custom = build_assessment(
        rubric=Rubric(version="test+acme-1", criteria=(*RUBRIC.criteria, custom)),
        files=InMemoryRepoFiles({"README.md": ""}),
        apps=(ROOT_APP,),
        facts=hosting_facts(),
        judgements=NO_JUDGEMENTS,
        assessed_at=datetime(2026, 12, 12, tzinfo=UTC),
        repository="acme/widgets",
        ref="origin/main",
        commit="abc123",
    )
    text = render_markdown(assessment_with_custom, previous=None)
    row = next(line for line in text.splitlines() if line.startswith("| ci_budget"))
    assert "acme-1" in row
    assert "informational" in row


def test_a_criterion_that_became_unreadable_is_not_reported_as_regressed() -> None:
    hosted = criterion("branch_protection", hosting_check=HostingCheck.BRANCH_PROTECTION)
    unreadable = build_assessment(
        rubric=Rubric(version="test", criteria=(hosted,)),
        files=InMemoryRepoFiles({}),
        apps=(ROOT_APP,),
        facts=hosting_facts(),
        judgements=NO_JUDGEMENTS,
        assessed_at=datetime(2026, 12, 12, tzinfo=UTC),
        repository="acme/widgets",
        ref="HEAD",
        commit="new",
    )
    previous = PreviousAssessment(
        achieved_level=Level.FUNCTIONAL,
        commit="old",
        rubric_version="test",
        scores={CriterionId("branch_protection"): 1.0},
    )
    text = render_markdown(unreadable, previous=previous)
    regressed = text.split("### Regressed")[1].split("###")[0].split("Still not")[0]
    assert "branch_protection" not in regressed
    assert "branch_protection" in text.split("### No longer readable")[1]


def test_a_failing_informational_criterion_is_not_a_gap_that_blocks_the_level() -> None:
    note_only = replace(
        criterion("adr_index", file_matches=[FileMatch(globs=("docs/adr/README.md",))]),
        informational=True,
    )
    result = build_assessment(
        rubric=Rubric(version="test", criteria=(*RUBRIC.criteria, note_only)),
        files=InMemoryRepoFiles({"README.md": ""}),
        apps=(ROOT_APP,),
        facts=hosting_facts(),
        judgements=NO_JUDGEMENTS,
        assessed_at=datetime(2026, 12, 12, tzinfo=UTC),
        repository="acme/widgets",
        ref="origin/main",
        commit="abc123",
    )
    gaps = render_markdown(result, previous=None).split("## Gaps at", 1)[1].split("\n## ", 1)[0]
    assert "linter" in gaps
    assert "adr_index" not in gaps
