import json
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from fakes import InMemoryRepoFiles, criterion, hosting_facts
from readiness.assessment import build_assessment
from readiness.model import (
    NO_JUDGEMENTS,
    ROOT_APP,
    AppPath,
    Assessment,
    CriterionId,
    FileMatch,
    Level,
    Outcome,
    Rubric,
)
from readiness.serialization import (
    InputError,
    assessment_to_json,
    parse_judgements,
    parse_previous_assessment,
)

RUBRIC = Rubric(
    version="test",
    criteria=(
        criterion("readme", file_matches=[FileMatch(globs=("README*",))]),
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


def test_parses_judgements_for_all_apps_and_for_one_app() -> None:
    text = json.dumps(
        {
            "readme": {"outcome": "not_applicable", "rationale": "template repo"},
            "agents_md@apps/api": {"outcome": "pass", "rationale": "CLAUDE.md imports it"},
        }
    )
    judgements = parse_judgements(text, RUBRIC)
    assert judgements.for_all_apps[CriterionId("readme")].outcome is Outcome.NOT_APPLICABLE
    one = judgements.for_one_app[(CriterionId("agents_md"), AppPath("apps/api"))]
    assert one.rationale == "CLAUDE.md imports it"


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ({"nope": {"outcome": "pass", "rationale": "x"}}, "unknown criterion 'nope'"),
        ({"readme": {"outcome": "unknown", "rationale": "x"}}, "outcome"),
        ({"readme": {"outcome": "pass", "rationale": " "}}, "rationale"),
        ({"readme": "pass"}, "readme"),
    ],
)
def test_rejects_invalid_judgements(entry: dict, message: str) -> None:
    with pytest.raises(InputError, match=message):
        parse_judgements(json.dumps(entry), RUBRIC)


def test_rejects_judgements_that_are_not_json() -> None:
    with pytest.raises(InputError, match="JSON"):
        parse_judgements("{", RUBRIC)


def test_a_report_round_trips_into_a_previous_assessment() -> None:
    report = assessment({"README.md": "", "AGENTS.md": ""})
    previous = parse_previous_assessment(assessment_to_json(report))
    assert previous.achieved_level is report.achieved_level
    assert previous.commit == "abc123"
    assert previous.rubric_version == "test"
    assert previous.scores == {"readme": 1.0, "agents_md": 1.0}


def test_report_json_records_each_app_outcome() -> None:
    document = json.loads(assessment_to_json(assessment({"README.md": ""})))
    [readme] = [item for item in document["criteria"] if item["id"] == "readme"]
    assert readme["apps"] == [
        {"app": ".", "outcome": "pass", "evidence": ["README.md"], "judged": False}
    ]
    assert document["achieved_level"] == 2


def test_rejects_a_previous_report_missing_fields() -> None:
    with pytest.raises(InputError, match="achieved_level"):
        parse_previous_assessment(json.dumps({"criteria": []}))


def test_report_json_records_origin_and_informational() -> None:
    custom = replace(
        criterion("ci_budget", file_matches=[FileMatch(globs=("x",))]),
        origin="acme-1",
        informational=True,
    )
    rubric = Rubric(version="test+acme-1", criteria=(*RUBRIC.criteria, custom))
    report = build_assessment(
        rubric=rubric,
        files=InMemoryRepoFiles({}),
        apps=(ROOT_APP,),
        facts=hosting_facts(),
        judgements=NO_JUDGEMENTS,
        assessed_at=datetime(2026, 12, 12, tzinfo=UTC),
        repository="acme/widgets",
        ref="HEAD",
        commit="abc",
    )
    [item] = [
        entry
        for entry in json.loads(assessment_to_json(report))["criteria"]
        if entry["id"] == "ci_budget"
    ]
    assert (item["origin"], item["informational"]) == ("acme-1", True)
