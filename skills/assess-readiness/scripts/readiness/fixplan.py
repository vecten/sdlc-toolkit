"""Turns an assessment report into an ordered plan of fixer-skill runs."""

import json
from dataclasses import dataclass

from readiness.model import (
    AppPath,
    Criterion,
    CriterionId,
    FixerName,
    Level,
    Outcome,
    Rubric,
)
from readiness.serialization import InputError

UNRESOLVED = frozenset({Outcome.UNKNOWN, Outcome.NEEDS_REVIEW})
# A consumer's criterion may name no fixer skill; its remediation text is then the fix.
UNASSIGNED_FIXER = FixerName("unassigned")


@dataclass(frozen=True, slots=True)
class ReportedCriterion:
    id: CriterionId
    score: float | None
    app_outcomes: tuple[tuple[AppPath, Outcome], ...]


@dataclass(frozen=True, slots=True)
class ReportForFixes:
    achieved_level: Level
    rubric_version: str
    repository: str
    commit: str
    criteria: tuple[ReportedCriterion, ...]


@dataclass(frozen=True, slots=True)
class FixItem:
    criterion: Criterion
    score: float
    failing_apps: tuple[AppPath, ...]
    also_fixed_by: tuple[FixerName, ...]


@dataclass(frozen=True, slots=True)
class FixerTask:
    fixer: FixerName
    items: tuple[FixItem, ...]


@dataclass(frozen=True, slots=True)
class FixPlan:
    repository: str
    commit: str
    achieved_level: Level
    tasks: tuple[FixerTask, ...]
    to_judge: tuple[CriterionId, ...]
    notes: tuple[str, ...]


def parse_report_for_fixes(text: str) -> ReportForFixes:
    try:
        document = json.loads(text)
    except json.JSONDecodeError as error:
        raise InputError(f"report is not valid JSON: {error}") from error
    if not isinstance(document, dict):
        raise InputError("report must be a JSON object")
    level = document.get("achieved_level")
    if not isinstance(level, int) or level not in {member.value for member in Level}:
        raise InputError(f"report: achieved_level must be 1-5, got {level!r}")
    raw_criteria = document.get("criteria")
    if not isinstance(raw_criteria, list):
        raise InputError(f"report: criteria must be a list, got {raw_criteria!r}")
    return ReportForFixes(
        achieved_level=Level(level),
        rubric_version=str(document.get("rubric_version", "")),
        repository=str(document.get("repository", "")),
        commit=str(document.get("commit", "")),
        criteria=tuple(_reported(item) for item in raw_criteria),
    )


def _reported(item: object) -> ReportedCriterion:
    if not isinstance(item, dict) or not isinstance(item.get("id"), str):
        raise InputError(f"report: criterion entry without an id: {item!r:.120}")
    score = item.get("score")
    if score is not None and not isinstance(score, int | float):
        raise InputError(f"report: {item['id']!r} score must be a number or null, got {score!r}")
    apps = item.get("apps", [])
    if not isinstance(apps, list):
        raise InputError(f"report: {item['id']!r} apps must be a list")
    outcomes: list[tuple[AppPath, Outcome]] = []
    allowed = {outcome.value for outcome in Outcome}
    for app in apps:
        if (
            not isinstance(app, dict)
            or not isinstance(app.get("app"), str)
            or app.get("outcome") not in allowed
        ):
            raise InputError(f"report: {item['id']!r} has a malformed app entry {app!r:.120}")
        outcomes.append((AppPath(app["app"]), Outcome(app["outcome"])))
    return ReportedCriterion(
        id=CriterionId(item["id"]),
        score=None if score is None else float(score),
        app_outcomes=tuple(outcomes),
    )


def plan_fixes(rubric: Rubric, report: ReportForFixes) -> FixPlan:
    by_id = {criterion.id: criterion for criterion in rubric.criteria}
    order = {criterion.id: index for index, criterion in enumerate(rubric.criteria)}
    items_by_fixer: dict[FixerName, list[FixItem]] = {}
    to_judge: list[CriterionId] = []
    for reported in report.criteria:
        criterion = by_id.get(reported.id)
        if criterion is None:
            raise InputError(
                f"report criterion {reported.id!r} is not in rubric {rubric.version}; "
                "re-assess with the current rubric"
            )
        if any(outcome in UNRESOLVED for _, outcome in reported.app_outcomes):
            to_judge.append(reported.id)
            continue
        if reported.score is None or reported.score >= 1.0:
            continue
        primary, *secondary = criterion.fixers or (UNASSIGNED_FIXER,)
        items_by_fixer.setdefault(primary, []).append(
            FixItem(
                criterion=criterion,
                score=reported.score,
                failing_apps=tuple(
                    app for app, outcome in reported.app_outcomes if outcome is Outcome.FAIL
                ),
                also_fixed_by=tuple(secondary),
            )
        )

    blocking_level = report.achieved_level

    def item_order(item: FixItem) -> tuple[bool, int, int]:
        blocks = _blocks(item, blocking_level)
        return (not blocks, item.criterion.level, order[item.criterion.id])

    tasks = [
        FixerTask(fixer=fixer, items=tuple(sorted(items, key=item_order)))
        for fixer, items in items_by_fixer.items()
    ]
    notes = []
    if report.rubric_version and report.rubric_version != rubric.version:
        notes.append(
            f"report used rubric {report.rubric_version}, this rubric is {rubric.version}: "
            "re-assess before fixing"
        )
    return FixPlan(
        repository=report.repository,
        commit=report.commit,
        achieved_level=report.achieved_level,
        tasks=tuple(sorted(tasks, key=lambda task: _task_order(task, blocking_level))),
        to_judge=tuple(to_judge),
        notes=tuple(notes),
    )


def _blocks(item: FixItem, blocking_level: Level) -> bool:
    """A gap at the level the repository must clear next; lower levels already cleared 80%."""
    return item.criterion.level is blocking_level and not item.criterion.informational


def _task_order(task: FixerTask, blocking_level: Level) -> tuple[int, int, int, str]:
    """Fixers clearing most of the blocking level first, then by their lowest-level gap."""
    blocking = sum(1 for item in task.items if _blocks(item, blocking_level))
    lowest = min(item.criterion.level for item in task.items)
    return (0 if blocking else 1, -blocking, lowest, task.fixer)
