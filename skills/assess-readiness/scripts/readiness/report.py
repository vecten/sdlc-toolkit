"""Renders an assessment as a Markdown report, optionally compared with an earlier one."""

from collections.abc import Sequence

from readiness.model import (
    BASE_ORIGIN,
    Assessment,
    CriterionResult,
    Level,
    Outcome,
    Pillar,
    PreviousAssessment,
)
from readiness.scoring import PASS_THRESHOLD, criterion_score, is_unresolved
from readiness.serialization import APPROXIMATION_NOTICE

OUTCOME_MARKS = {
    Outcome.PASS: "✅",
    Outcome.FAIL: "❌",
    Outcome.UNKNOWN: "❔",
    Outcome.NEEDS_REVIEW: "🔍",
    Outcome.NOT_APPLICABLE: "n/a ",
}
SCORE_EPSILON = 1e-9


def render_markdown(assessment: Assessment, previous: PreviousAssessment | None) -> str:
    sections = [
        _header(assessment),
        _levels(assessment),
        _gaps(assessment),
        _unresolved(assessment),
        _changes(assessment, previous) if previous is not None else "",
        _all_criteria(assessment),
        _hosting_notes(assessment),
    ]
    return "\n\n".join(section for section in sections if section) + "\n"


def _level_name(level: Level) -> str:
    return f"Level {int(level)} ({level.name.title()})"


def _header(assessment: Assessment) -> str:
    apps = ", ".join(f"`{app}`" for app in assessment.apps)
    return "\n".join(
        [
            f"# Agent readiness: {assessment.repository}: {_level_name(assessment.achieved_level)}",
            "",
            f"> {APPROXIMATION_NOTICE}",
            "",
            f"- Ref: `{assessment.ref}` at `{assessment.commit}`",
            f"- Assessed: {assessment.assessed_at.isoformat()}",
            f"- Rubric version: {assessment.rubric_version}",
            f"- Apps: {apps}",
        ]
    )


def _levels(assessment: Assessment) -> str:
    rows = ["| Level | Passed | Share | Gate (80%) | Unresolved |", "|---|---|---|---|---|"]
    for summary in assessment.level_summaries:
        gate = "✅" if summary.ratio >= PASS_THRESHOLD else "❌"
        if summary.level is Level.AUTONOMOUS:
            gate = "top level"
        rows.append(
            f"| {_level_name(summary.level)} | {summary.passed:g}/{summary.evaluated} "
            f"| {summary.ratio:.0%} | {gate} | {summary.unresolved} |"
        )
    return "## Levels\n\n" + "\n".join(rows)


def _gaps(assessment: Assessment) -> str:
    """Failing criteria at the level the repository must clear next, which block progress."""
    blocking_level = assessment.achieved_level
    failing = [
        result
        for result in assessment.results
        if result.criterion.level is blocking_level
        and not result.criterion.informational
        and (score := criterion_score(result)) is not None
        and score < 1.0
    ]
    if not failing:
        return ""
    lines = [
        f"## Gaps at {_level_name(blocking_level)} (clearing these unlocks the next level)",
        "",
    ]
    lines.extend(
        f"- **{result.criterion.id}**: {result.criterion.title}. {_app_marks(result)} "
        f"Fix: {result.criterion.remediation}"
        for result in failing
    )
    return "\n".join(lines)


def _unresolved(assessment: Assessment) -> str:
    pending = [
        (result, app_result)
        for result in assessment.results
        for app_result in result.app_results
        if app_result.outcome in {Outcome.UNKNOWN, Outcome.NEEDS_REVIEW}
    ]
    if not pending:
        return ""
    lines = ["## Needs a judgement (counted as not passed until judged)", ""]
    lines.extend(
        f"- {OUTCOME_MARKS[app_result.outcome]} **{result.criterion.id}** (`{app_result.app}`): "
        f"{result.criterion.title}. Evidence: {_evidence(app_result.evidence)}"
        for result, app_result in pending
    )
    return "\n".join(lines)


def _changes(assessment: Assessment, previous: PreviousAssessment) -> str:
    improved: list[str] = []
    regressed: list[str] = []
    unreadable: list[str] = []
    for result in assessment.results:
        now = criterion_score(result)
        before = previous.scores.get(result.criterion.id)
        if now is None or before is None:
            continue
        if now < before - SCORE_EPSILON and is_unresolved(result):
            unreadable.append(
                f"- {result.criterion.id}: {before:.0%} → unknown or awaiting judgement"
            )
        elif now > before + SCORE_EPSILON:
            improved.append(f"- {result.criterion.id}: {before:.0%} → {now:.0%}")
        elif now < before - SCORE_EPSILON:
            regressed.append(f"- {result.criterion.id}: {before:.0%} → {now:.0%}")
    still_failing = sum(
        1
        for result in assessment.results
        if (score := criterion_score(result)) is not None
        and score < 1.0
        and (previous.scores.get(result.criterion.id) or 0.0) < 1.0
    )
    rubric_warning = (
        [
            f"> ⚠️ The rubric changed from {previous.rubric_version} to "
            f"{assessment.rubric_version}: some changes below may come from the rubric, "
            "not the repository.",
            "",
        ]
        if previous.rubric_version != assessment.rubric_version
        else []
    )
    return "\n".join(
        [
            f"## Changes since `{previous.commit}`",
            "",
            *rubric_warning,
            f"{_level_name(previous.achieved_level)} → {_level_name(assessment.achieved_level)}",
            "",
            "### Improved",
            *(improved or ["- none"]),
            "",
            "### Regressed",
            *(regressed or ["- none"]),
            "",
            *(["### No longer readable", *unreadable, ""] if unreadable else []),
            f"Still not fully passing: {still_failing}",
        ]
    )


def _all_criteria(assessment: Assessment) -> str:
    lines = ["## All criteria"]
    for pillar in Pillar:
        in_pillar = [result for result in assessment.results if result.criterion.pillar is pillar]
        if not in_pillar:
            continue
        lines += [
            "",
            f"### {pillar.value.replace('_', ' ').title()}",
            "",
            "| Criterion | Level | Score | Apps | Evidence |",
            "|---|---|---|---|---|",
        ]
        lines.extend(_criterion_row(result) for result in in_pillar)
    return "\n".join(lines)


def _criterion_row(result: CriterionResult) -> str:
    score = criterion_score(result)
    score_text = "n/a" if score is None else f"{score:.0%}"
    evidence = "; ".join(
        f"`{app_result.app}`: {_evidence(app_result.evidence)}" for app_result in result.app_results
    )
    notes = [] if result.criterion.origin == BASE_ORIGIN else [result.criterion.origin]
    if result.criterion.informational:
        notes.append("informational")
    label = result.criterion.id + (f" ({'; '.join(notes)})" if notes else "")
    return (
        f"| {label} | {int(result.criterion.level)} | {score_text} "
        f"| {_app_marks(result)} | {evidence} |"
    )


def _app_marks(result: CriterionResult) -> str:
    return " ".join(
        f"{OUTCOME_MARKS[app_result.outcome]}`{app_result.app}`"
        for app_result in result.app_results
    )


def _evidence(evidence: Sequence[str]) -> str:
    return ", ".join(item.replace("|", "\\|") for item in evidence) or "none"


def _hosting_notes(assessment: Assessment) -> str:
    if not assessment.hosting_notes:
        return ""
    return "## GitHub facts not read\n\n" + "\n".join(
        f"- {note}" for note in assessment.hosting_notes
    )
