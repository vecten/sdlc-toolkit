"""Assembles one assessment from a rubric, a repository's files and its GitHub facts."""

from collections.abc import Sequence
from datetime import datetime

from readiness.evaluate import RepoFiles, evaluate
from readiness.model import AppPath, Assessment, HostingFacts, Judgements, Rubric
from readiness.scoring import achieved_level, summarize_levels


def build_assessment(
    *,
    rubric: Rubric,
    files: RepoFiles,
    apps: Sequence[AppPath],
    facts: HostingFacts,
    judgements: Judgements,
    assessed_at: datetime,
    repository: str,
    ref: str,
    commit: str,
) -> Assessment:
    results = evaluate(
        rubric, files, apps=apps, facts=facts, judgements=judgements, now=assessed_at
    )
    summaries = summarize_levels(results)
    return Assessment(
        repository=repository,
        ref=ref,
        commit=commit,
        assessed_at=assessed_at,
        rubric_version=rubric.version,
        apps=tuple(apps),
        achieved_level=achieved_level(summaries),
        level_summaries=summaries,
        results=results,
        hosting_notes=facts.notes,
    )
