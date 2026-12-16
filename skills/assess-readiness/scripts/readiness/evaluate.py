"""Checks each criterion against a repository's tracked files and GitHub facts."""

import statistics
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta
from pathlib import PurePosixPath
from typing import Protocol

from readiness.model import (
    HOSTING_CHECK_PARAMETERS,
    ROOT_APP,
    AppPath,
    AppResult,
    Criterion,
    CriterionResult,
    FileMatch,
    HostingCheck,
    HostingFacts,
    Judgements,
    Outcome,
    Rubric,
    Scope,
)

MAX_EVIDENCE_PATHS = 3

# Labels GitHub creates in every new repository; a repository with only these has no taxonomy.
DEFAULT_GITHUB_LABELS = frozenset(
    {
        "bug",
        "documentation",
        "duplicate",
        "enhancement",
        "good first issue",
        "help wanted",
        "invalid",
        "question",
        "wontfix",
    }
)


class RepoFiles(Protocol):
    """Read-only view of the files tracked at one revision of a repository."""

    def paths(self) -> Sequence[str]: ...

    def grep(self, pattern: str, paths: Sequence[str], ignore_case: bool) -> frozenset[str]: ...


def evaluate(
    rubric: Rubric,
    files: RepoFiles,
    *,
    apps: Sequence[AppPath],
    facts: HostingFacts,
    judgements: Judgements,
    now: datetime,
) -> tuple[CriterionResult, ...]:
    all_paths = files.paths()
    results: list[CriterionResult] = []
    for criterion in rubric.criteria:
        targets = apps if criterion.scope is Scope.APPLICATION else (ROOT_APP,)
        app_results = tuple(
            _judged(criterion, app, judgements)
            or _checked(criterion, app, files=files, all_paths=all_paths, facts=facts, now=now)
            for app in targets
        )
        results.append(CriterionResult(criterion=criterion, app_results=app_results))
    return tuple(results)


def _judged(criterion: Criterion, app: AppPath, judgements: Judgements) -> AppResult | None:
    judgement = judgements.for_one_app.get((criterion.id, app)) or judgements.for_all_apps.get(
        criterion.id
    )
    if judgement is None:
        return None
    return AppResult(
        app=app,
        outcome=judgement.outcome,
        evidence=(f"judged: {judgement.rationale}",),
        judged=True,
    )


def _checked(
    criterion: Criterion,
    app: AppPath,
    *,
    files: RepoFiles,
    all_paths: Sequence[str],
    facts: HostingFacts,
    now: datetime,
) -> AppResult:
    forbidden = _matched_paths(criterion, criterion.forbidden, app, files, all_paths)
    if forbidden:
        return AppResult(
            app=app,
            outcome=Outcome.FAIL,
            evidence=tuple(
                f"forbidden content in {path}" for path in forbidden[:MAX_EVIDENCE_PATHS]
            ),
        )
    matched = _matched_paths(criterion, criterion.file_matches, app, files, all_paths)
    evidence = tuple(matched[:MAX_EVIDENCE_PATHS])
    github_outcome, github_evidence = (
        _github_outcome(criterion.hosting_check, facts, now, criterion.hosting_params)
        if criterion.hosting_check is not None
        else (None, "")
    )
    if github_evidence:
        evidence = (*evidence, github_evidence)

    if criterion.needs_judgement:
        hint = "hint: matched" if matched else "hint: no matching file"
        return AppResult(app=app, outcome=Outcome.NEEDS_REVIEW, evidence=(hint, *evidence))
    if matched:
        return AppResult(app=app, outcome=Outcome.PASS, evidence=evidence)
    if github_outcome is not None:
        return AppResult(app=app, outcome=github_outcome, evidence=evidence)
    return AppResult(app=app, outcome=Outcome.FAIL, evidence=evidence)


def _matched_paths(
    criterion: Criterion,
    file_matches: Sequence[FileMatch],
    app: AppPath,
    files: RepoFiles,
    all_paths: Sequence[str],
) -> list[str]:
    roots = [app]
    if criterion.inherit_from_root and app != ROOT_APP:
        roots.append(ROOT_APP)
    matched: list[str] = []
    for root in roots:
        for file_match in file_matches:
            matched.extend(_match_under(root, file_match, files, all_paths))
    return sorted(set(matched))


def _match_under(
    root: AppPath, file_match: FileMatch, files: RepoFiles, all_paths: Sequence[str]
) -> list[str]:
    candidates = [
        path
        for path in all_paths
        if (relative := _relative_to(path, root)) is not None
        and any(PurePosixPath(relative).full_match(glob) for glob in file_match.globs)
        and not any(PurePosixPath(relative).full_match(glob) for glob in file_match.exclude)
    ]
    if file_match.contains is None or not candidates:
        return candidates
    return sorted(files.grep(file_match.contains, candidates, file_match.ignore_case))


def _relative_to(path: str, root: AppPath) -> str | None:
    if root == ROOT_APP:
        return path
    prefix = root.rstrip("/") + "/"
    return path.removeprefix(prefix) if path.startswith(prefix) else None


def _github_outcome(
    check: HostingCheck, facts: HostingFacts, now: datetime, params: Mapping[str, float]
) -> tuple[Outcome, str]:
    settings = {**HOSTING_CHECK_PARAMETERS[check], **params}
    return HOSTING_CHECK_STRATEGIES[check](facts, now, settings)


def _branch_protection(
    facts: HostingFacts, _now: datetime, _settings: Mapping[str, float]
) -> tuple[Outcome, str]:
    return _from_flag(facts.branch_protected, "default branch protected")


def _secret_scanning(
    facts: HostingFacts, _now: datetime, _settings: Mapping[str, float]
) -> tuple[Outcome, str]:
    return _from_flag(facts.secret_scanning_enabled, "platform secret scanning")


def _custom_labels(
    facts: HostingFacts, _now: datetime, _settings: Mapping[str, float]
) -> tuple[Outcome, str]:
    if facts.label_names is None:
        return Outcome.UNKNOWN, "labels: unreadable"
    custom = sorted(set(facts.label_names) - DEFAULT_GITHUB_LABELS)
    return _from_flag(bool(custom), f"labels beyond the platform defaults ({len(custom)})")


def _fast_ci(
    facts: HostingFacts, _now: datetime, settings: Mapping[str, float]
) -> tuple[Outcome, str]:
    if not facts.pr_feedback_minutes:
        return Outcome.UNKNOWN, "no successful change-request CI runs readable"
    limit = settings["max_median_minutes"]
    median = statistics.median(facts.pr_feedback_minutes)
    outcome = Outcome.PASS if median <= limit else Outcome.FAIL
    return outcome, f"median change-request CI time {median:.1f} min (limit {limit:g})"


def _release_frequency(
    facts: HostingFacts, now: datetime, settings: Mapping[str, float]
) -> tuple[Outcome, str]:
    if facts.release_dates is None:
        return Outcome.UNKNOWN, "releases: unreadable"
    window = timedelta(days=settings["window_days"])
    minimum = settings["minimum_releases"]
    recent = sum(1 for date in facts.release_dates if timedelta(0) <= now - date <= window)
    outcome = Outcome.PASS if recent >= minimum else Outcome.FAIL
    return outcome, f"{recent} releases in the last {window.days} days (minimum {minimum:g})"


type HostingCheckStrategy = Callable[
    [HostingFacts, datetime, Mapping[str, float]], tuple[Outcome, str]
]

HOSTING_CHECK_STRATEGIES: Mapping[HostingCheck, HostingCheckStrategy] = {
    HostingCheck.BRANCH_PROTECTION: _branch_protection,
    HostingCheck.SECRET_SCANNING: _secret_scanning,
    HostingCheck.CUSTOM_LABELS: _custom_labels,
    HostingCheck.FAST_CI: _fast_ci,
    HostingCheck.RELEASE_FREQUENCY: _release_frequency,
}


def _from_flag(flag: bool | None, what: str) -> tuple[Outcome, str]:
    if flag is None:
        return Outcome.UNKNOWN, f"{what}: unreadable"
    return (Outcome.PASS, f"{what}: yes") if flag else (Outcome.FAIL, f"{what}: no")


def missing_apps(all_paths: Sequence[str], apps: Sequence[AppPath]) -> list[AppPath]:
    """Apps with no tracked file under them at the assessed ref."""
    return [
        app
        for app in apps
        if app != ROOT_APP and not any(_relative_to(path, app) is not None for path in all_paths)
    ]
