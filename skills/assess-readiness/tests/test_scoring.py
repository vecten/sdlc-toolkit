from dataclasses import replace as replaced

from fakes import criterion
from readiness.model import ROOT_APP, AppPath, AppResult, CriterionResult, Level, Outcome
from readiness.scoring import achieved_level, criterion_score, summarize_levels


def result(level: Level, *outcomes: Outcome) -> CriterionResult:
    return CriterionResult(
        criterion=criterion(f"c{level}_{len(outcomes)}_{outcomes}", level=level),
        app_results=tuple(
            AppResult(app=AppPath(f"app{index}"), outcome=outcome, evidence=())
            for index, outcome in enumerate(outcomes)
        ),
    )


def passing(level: Level) -> CriterionResult:
    return result(level, Outcome.PASS)


def failing(level: Level) -> CriterionResult:
    return result(level, Outcome.FAIL)


def test_score_is_the_share_of_evaluated_apps_that_pass() -> None:
    assert criterion_score(result(Level.FUNCTIONAL, Outcome.PASS, Outcome.FAIL, Outcome.PASS)) == (
        2 / 3
    )


def test_not_applicable_apps_leave_the_denominator() -> None:
    score = criterion_score(result(Level.FUNCTIONAL, Outcome.PASS, Outcome.NOT_APPLICABLE))
    assert score == 1.0


def test_criterion_with_only_not_applicable_apps_has_no_score() -> None:
    assert criterion_score(result(Level.FUNCTIONAL, Outcome.NOT_APPLICABLE)) is None


def test_unresolved_outcomes_count_as_not_passed() -> None:
    assert criterion_score(result(Level.FUNCTIONAL, Outcome.UNKNOWN, Outcome.NEEDS_REVIEW)) == 0.0


def test_level_summary_counts_unresolved_criteria() -> None:
    results = [
        passing(Level.FUNCTIONAL),
        result(Level.FUNCTIONAL, Outcome.UNKNOWN),
        result(Level.FUNCTIONAL, Outcome.NOT_APPLICABLE),
    ]
    summary = summarize_levels(results)[0]
    assert (summary.level, summary.passed, summary.evaluated, summary.unresolved) == (
        Level.FUNCTIONAL,
        1.0,
        2,
        1,
    )


def test_every_repository_starts_at_level_one() -> None:
    results = [failing(Level.FUNCTIONAL)]
    assert achieved_level(summarize_levels(results)) is Level.FUNCTIONAL


def test_eighty_percent_of_a_level_unlocks_the_next() -> None:
    results = [*(passing(Level.FUNCTIONAL) for _ in range(4)), failing(Level.FUNCTIONAL)]
    assert achieved_level(summarize_levels(results)) is Level.DOCUMENTED


def test_just_under_eighty_percent_does_not_unlock_the_next_level() -> None:
    results = [
        *(passing(Level.FUNCTIONAL) for _ in range(7)),
        *(failing(Level.FUNCTIONAL) for _ in range(2)),
    ]
    assert achieved_level(summarize_levels(results)) is Level.FUNCTIONAL


def test_levels_gate_in_order_even_when_a_higher_level_passes() -> None:
    results = [failing(Level.FUNCTIONAL), passing(Level.DOCUMENTED), passing(Level.STANDARDIZED)]
    assert achieved_level(summarize_levels(results)) is Level.FUNCTIONAL


def test_passing_every_level_reaches_autonomous() -> None:
    results = [passing(level) for level in Level]
    assert achieved_level(summarize_levels(results)) is Level.AUTONOMOUS


def test_partial_app_scores_add_up_towards_the_threshold() -> None:
    results = [
        result(Level.FUNCTIONAL, Outcome.PASS, Outcome.FAIL),
        passing(Level.FUNCTIONAL),
    ]
    summary = summarize_levels(results)[0]
    assert summary.ratio == 0.75


def test_summaries_cover_every_level_in_order() -> None:
    summaries = summarize_levels([passing(Level.OPTIMIZED)])
    assert [summary.level for summary in summaries] == list(Level)
    assert summaries[0].evaluated == 0
    assert ROOT_APP == "."


def test_informational_criteria_do_not_count_toward_a_level() -> None:
    informational = result(Level.FUNCTIONAL, Outcome.FAIL)
    informational = CriterionResult(
        criterion=replaced(informational.criterion, informational=True),
        app_results=informational.app_results,
    )
    summary = summarize_levels([passing(Level.FUNCTIONAL), informational])[0]
    assert (summary.passed, summary.evaluated) == (1.0, 1)
