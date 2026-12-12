"""In-memory stand-ins for the repository and GitHub sources."""

import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime

from readiness.model import (
    Criterion,
    CriterionId,
    FileMatch,
    HostingCheck,
    HostingFacts,
    Level,
    Pillar,
    Scope,
)


class InMemoryRepoFiles:
    def __init__(self, files: Mapping[str, str]) -> None:
        self._files = dict(files)

    def paths(self) -> Sequence[str]:
        return sorted(self._files)

    def grep(self, pattern: str, paths: Sequence[str], ignore_case: bool) -> frozenset[str]:
        compiled = re.compile(pattern, re.MULTILINE | (re.IGNORECASE if ignore_case else 0))
        return frozenset(path for path in paths if compiled.search(self._files[path]))

    def read_text(self, path: str) -> str:
        return self._files[path]


def hosting_facts(
    *,
    branch_protected: bool | None = None,
    secret_scanning_enabled: bool | None = None,
    label_names: Iterable[str] | None = None,
    release_dates: Iterable[datetime] | None = None,
    pr_feedback_minutes: Iterable[float] | None = None,
) -> HostingFacts:
    return HostingFacts(
        branch_protected=branch_protected,
        secret_scanning_enabled=secret_scanning_enabled,
        label_names=None if label_names is None else tuple(label_names),
        release_dates=None if release_dates is None else tuple(release_dates),
        pr_feedback_minutes=None if pr_feedback_minutes is None else tuple(pr_feedback_minutes),
    )


def criterion(
    criterion_id: str,
    *,
    level: Level = Level.FUNCTIONAL,
    scope: Scope = Scope.REPOSITORY,
    file_matches: Sequence[FileMatch] = (),
    hosting_check: HostingCheck | None = None,
    needs_judgement: bool = False,
    inherit_from_root: bool = False,
) -> Criterion:
    return Criterion(
        id=CriterionId(criterion_id),
        title=criterion_id.replace("_", " "),
        pillar=Pillar.TESTING,
        level=level,
        scope=scope,
        remediation=f"add {criterion_id}",
        file_matches=tuple(file_matches),
        hosting_check=hosting_check,
        needs_judgement=needs_judgement,
        inherit_from_root=inherit_from_root,
    )
