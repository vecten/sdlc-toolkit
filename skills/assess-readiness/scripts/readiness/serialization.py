"""JSON at the boundary: judgement files in, assessment reports out and back in."""

import json
from collections.abc import Mapping

from readiness.model import (
    AppPath,
    Assessment,
    CriterionId,
    Judgement,
    Judgements,
    Level,
    Outcome,
    PreviousAssessment,
    Rubric,
)
from readiness.scoring import criterion_score

APP_SEPARATOR = "@"
JUDGEABLE_OUTCOMES = frozenset({Outcome.PASS, Outcome.FAIL, Outcome.NOT_APPLICABLE})
APPROXIMATION_NOTICE = (
    "Scored against the sdlc-toolkit rubric, modelled on Factory's published levels, pillars and "
    "80% gating rule. Factory does not publish its full criterion list, so this is not Factory's "
    "score."
)


class InputError(ValueError):
    """A judgements file or previous report is malformed; the message names the bad entry."""


def parse_judgements(text: str, rubric: Rubric) -> Judgements:
    document = _json_object(text, "judgements")
    known = {criterion.id for criterion in rubric.criteria}
    for_all_apps: dict[CriterionId, Judgement] = {}
    for_one_app: dict[tuple[CriterionId, AppPath], Judgement] = {}
    for key, raw in document.items():
        raw_id, _, app = key.partition(APP_SEPARATOR)
        if raw_id not in known:
            raise InputError(f"judgements: unknown criterion {raw_id!r} in key {key!r}")
        judgement = _judgement(key, raw)
        if app:
            for_one_app[(CriterionId(raw_id), AppPath(app))] = judgement
        else:
            for_all_apps[CriterionId(raw_id)] = judgement
    return Judgements(for_all_apps=for_all_apps, for_one_app=for_one_app)


def _judgement(key: str, raw: object) -> Judgement:
    if not isinstance(raw, dict):
        raise InputError(f"judgements: {key!r} must map to an object, got {raw!r}")
    outcome = raw.get("outcome")
    allowed = sorted(outcome.value for outcome in JUDGEABLE_OUTCOMES)
    if outcome not in allowed:
        raise InputError(f"judgements: {key!r} outcome must be one of {allowed}, got {outcome!r}")
    rationale = raw.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip():
        raise InputError(f"judgements: {key!r} needs a non-empty rationale, got {rationale!r}")
    return Judgement(outcome=Outcome(outcome), rationale=rationale.strip())


def assessment_to_json(assessment: Assessment) -> str:
    document = {
        "tool": "assess-readiness",
        "notice": APPROXIMATION_NOTICE,
        "rubric_version": assessment.rubric_version,
        "repository": assessment.repository,
        "ref": assessment.ref,
        "commit": assessment.commit,
        "assessed_at": assessment.assessed_at.isoformat(),
        "achieved_level": int(assessment.achieved_level),
        "achieved_level_name": assessment.achieved_level.name.title(),
        "apps": list(assessment.apps),
        "levels": [
            {
                "level": int(summary.level),
                "name": summary.level.name.title(),
                "passed": round(summary.passed, 3),
                "evaluated": summary.evaluated,
                "ratio": round(summary.ratio, 3),
                "unresolved": summary.unresolved,
            }
            for summary in assessment.level_summaries
        ],
        "hosting_notes": list(assessment.hosting_notes),
        "criteria": [
            {
                "id": result.criterion.id,
                "title": result.criterion.title,
                "pillar": result.criterion.pillar.value,
                "level": int(result.criterion.level),
                "scope": result.criterion.scope.value,
                "score": criterion_score(result),
                "origin": result.criterion.origin,
                "informational": result.criterion.informational,
                "remediation": result.criterion.remediation,
                "apps": [
                    {
                        "app": app_result.app,
                        "outcome": app_result.outcome.value,
                        "evidence": list(app_result.evidence),
                        "judged": app_result.judged,
                    }
                    for app_result in result.app_results
                ],
            }
            for result in assessment.results
        ],
    }
    return json.dumps(document, indent=2) + "\n"


def parse_previous_assessment(text: str) -> PreviousAssessment:
    document = _json_object(text, "previous report")
    level = document.get("achieved_level")
    if not isinstance(level, int) or level not in {member.value for member in Level}:
        raise InputError(f"previous report: achieved_level must be 1-5, got {level!r}")
    commit = document.get("commit")
    if not isinstance(commit, str):
        raise InputError(f"previous report: commit must be a string, got {commit!r}")
    rubric_version = document.get("rubric_version")
    if not isinstance(rubric_version, str):
        raise InputError(
            f"previous report: rubric_version must be a string, got {rubric_version!r}"
        )
    criteria = document.get("criteria")
    if not isinstance(criteria, list):
        raise InputError(f"previous report: criteria must be a list, got {criteria!r}")
    scores: dict[CriterionId, float | None] = {}
    for item in criteria:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise InputError(f"previous report: criterion entry without an id: {item!r}")
        score = item.get("score")
        if score is not None and not isinstance(score, int | float):
            raise InputError(f"previous report: {item['id']!r} score must be a number or null")
        scores[CriterionId(item["id"])] = None if score is None else float(score)
    return PreviousAssessment(
        achieved_level=Level(level), commit=commit, rubric_version=rubric_version, scores=scores
    )


def _json_object(text: str, what: str) -> Mapping[str, object]:
    try:
        document = json.loads(text)
    except json.JSONDecodeError as error:
        raise InputError(f"{what} is not valid JSON: {error}") from error
    if not isinstance(document, dict):
        raise InputError(f"{what} must be a JSON object, got {type(document).__name__}")
    return document
