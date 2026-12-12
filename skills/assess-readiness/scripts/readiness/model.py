"""Domain types for the agent-readiness assessment."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum, StrEnum
from typing import NewType

CriterionId = NewType("CriterionId", str)
AppPath = NewType("AppPath", str)
FixerName = NewType("FixerName", str)

ROOT_APP = AppPath(".")


class Level(IntEnum):
    FUNCTIONAL = 1
    DOCUMENTED = 2
    STANDARDIZED = 3
    OPTIMIZED = 4
    AUTONOMOUS = 5


class Pillar(StrEnum):
    STYLE_VALIDATION = "style_validation"
    BUILD_SYSTEM = "build_system"
    TESTING = "testing"
    DOCUMENTATION = "documentation"
    DEV_ENVIRONMENT = "dev_environment"
    OBSERVABILITY = "observability"
    SECURITY = "security"
    TASK_DISCOVERY = "task_discovery"
    PRODUCT_EXPERIMENTATION = "product_experimentation"


class Scope(StrEnum):
    REPOSITORY = "repository"
    APPLICATION = "application"


class Outcome(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    UNKNOWN = "unknown"
    NEEDS_REVIEW = "needs_review"
    NOT_APPLICABLE = "not_applicable"


class FixMode(StrEnum):
    """How a failing criterion is fixed: by the agent, with a person's decisions, or by a person."""

    AUTOMATED = "automated"
    INTERACTIVE = "interactive"
    GUIDANCE = "guidance"


class Platform(StrEnum):
    """Code-hosting platforms; Gitea covers Forgejo and Codeberg."""

    GITHUB = "github"
    GITLAB = "gitlab"
    GITEA = "gitea"
    BITBUCKET = "bitbucket"
    AZURE_DEVOPS = "azure_devops"


class HostingCheck(StrEnum):
    BRANCH_PROTECTION = "branch_protection"
    SECRET_SCANNING = "secret_scanning"
    CUSTOM_LABELS = "custom_labels"
    FAST_CI = "fast_ci"
    RELEASE_FREQUENCY = "release_frequency"


# Thresholds a hosting check reads, with their defaults; a criterion may set any of them.
HOSTING_CHECK_PARAMETERS: Mapping[HostingCheck, Mapping[str, float]] = {
    HostingCheck.BRANCH_PROTECTION: {},
    HostingCheck.SECRET_SCANNING: {},
    HostingCheck.CUSTOM_LABELS: {},
    HostingCheck.FAST_CI: {"max_median_minutes": 10.0},
    HostingCheck.RELEASE_FREQUENCY: {"window_days": 90.0, "minimum_releases": 3.0},
}
BASE_ORIGIN = "base"


@dataclass(frozen=True, slots=True)
class FileMatch:
    """Passes when a tracked path matches one of the globs and, if set, its text matches `contains`.

    `contains` is a POSIX extended regex restricted to the subset Python's `re` reads the same way.
    """

    globs: tuple[str, ...]
    contains: str | None = None
    ignore_case: bool = False
    exclude: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Criterion:
    id: CriterionId
    title: str
    pillar: Pillar
    level: Level
    scope: Scope
    remediation: str
    fixers: tuple[FixerName, ...] = ()
    fix_mode: FixMode = FixMode.GUIDANCE
    file_matches: tuple[FileMatch, ...] = ()
    # Any match fails the criterion, e.g. an unfilled template marker in a file that exists.
    forbidden: tuple[FileMatch, ...] = ()
    hosting_check: HostingCheck | None = None
    hosting_params: Mapping[str, float] = field(default_factory=dict)
    needs_judgement: bool = False
    inherit_from_root: bool = False
    # Reported but left out of the level, as Factory treats custom criteria.
    informational: bool = False
    # "base" for the bundled rubric, else the extension that added or last changed it.
    origin: str = BASE_ORIGIN


@dataclass(frozen=True, slots=True)
class Rubric:
    version: str
    criteria: tuple[Criterion, ...]


@dataclass(frozen=True, slots=True)
class HostingFacts:
    """What the GitHub API told us; None marks an unreadable fact, with the reason in notes."""

    branch_protected: bool | None
    secret_scanning_enabled: bool | None
    label_names: tuple[str, ...] | None
    release_dates: tuple[datetime, ...] | None
    pr_feedback_minutes: tuple[float, ...] | None
    notes: tuple[str, ...] = ()


UNAVAILABLE_HOSTING_FACTS = HostingFacts(
    branch_protected=None,
    secret_scanning_enabled=None,
    label_names=None,
    release_dates=None,
    pr_feedback_minutes=None,
    notes=("no GitHub repository given",),
)


@dataclass(frozen=True, slots=True)
class Judgement:
    """An agent's or person's verdict on one criterion, for every app or for one app."""

    outcome: Outcome
    rationale: str


@dataclass(frozen=True, slots=True)
class Judgements:
    for_all_apps: Mapping[CriterionId, Judgement]
    for_one_app: Mapping[tuple[CriterionId, AppPath], Judgement]


NO_JUDGEMENTS = Judgements(for_all_apps={}, for_one_app={})


@dataclass(frozen=True, slots=True)
class AppResult:
    app: AppPath
    outcome: Outcome
    evidence: tuple[str, ...]
    judged: bool = False


@dataclass(frozen=True, slots=True)
class CriterionResult:
    criterion: Criterion
    app_results: tuple[AppResult, ...]


@dataclass(frozen=True, slots=True)
class LevelSummary:
    level: Level
    passed: float
    evaluated: int
    unresolved: int

    @property
    def ratio(self) -> float:
        # A level with nothing evaluated cannot be claimed: it shows 0% and blocks the climb.
        return 0.0 if self.evaluated == 0 else self.passed / self.evaluated


@dataclass(frozen=True, slots=True)
class Assessment:
    repository: str
    ref: str
    commit: str
    assessed_at: datetime
    rubric_version: str
    apps: tuple[AppPath, ...]
    achieved_level: Level
    level_summaries: tuple[LevelSummary, ...]
    results: tuple[CriterionResult, ...]
    hosting_notes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PreviousAssessment:
    """The parts of an earlier report needed to show what changed."""

    achieved_level: Level
    commit: str
    rubric_version: str
    scores: Mapping[CriterionId, float | None]
