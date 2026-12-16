"""Turns criterion results into per-level pass ratios and the level a repository reaches."""

from collections.abc import Sequence

from readiness.model import CriterionResult, Level, LevelSummary, Outcome

# Factory's published gating rule: 80% of a level's criteria unlock the next level.
PASS_THRESHOLD = 0.8

UNRESOLVED_OUTCOMES = frozenset({Outcome.UNKNOWN, Outcome.NEEDS_REVIEW})


def criterion_score(result: CriterionResult) -> float | None:
    """Share of evaluated apps that pass; None when every app is not applicable."""
    evaluated = [
        app_result
        for app_result in result.app_results
        if app_result.outcome is not Outcome.NOT_APPLICABLE
    ]
    if not evaluated:
        return None
    passed = sum(1 for app_result in evaluated if app_result.outcome is Outcome.PASS)
    return passed / len(evaluated)


def is_unresolved(result: CriterionResult) -> bool:
    return any(app_result.outcome in UNRESOLVED_OUTCOMES for app_result in result.app_results)


def summarize_levels(results: Sequence[CriterionResult]) -> tuple[LevelSummary, ...]:
    summaries: list[LevelSummary] = []
    for level in Level:
        at_level = [
            result
            for result in results
            if result.criterion.level is level and not result.criterion.informational
        ]
        scores = [score for result in at_level if (score := criterion_score(result)) is not None]
        summaries.append(
            LevelSummary(
                level=level,
                passed=sum(scores),
                evaluated=len(scores),
                unresolved=sum(1 for result in at_level if is_unresolved(result)),
            )
        )
    return tuple(summaries)


def achieved_level(summaries: Sequence[LevelSummary]) -> Level:
    """Every repository starts at level 1 and climbs while each level clears the threshold."""
    by_level = {summary.level: summary for summary in summaries}
    reached = Level.FUNCTIONAL
    for level in list(Level)[:-1]:
        if by_level[level].ratio < PASS_THRESHOLD:
            break
        reached = Level(level + 1)
    return reached
