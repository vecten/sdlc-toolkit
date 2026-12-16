"""Adapters: a repository through the git CLI, its hosting settings through the platform CLI."""

import json
import logging
import re
import statistics
import subprocess
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

from readiness.generators import GeneratedFile
from readiness.model import HostingFacts, Platform

COMMAND_TIMEOUT_SECONDS = 60
GREP_PATHS_PER_CALL = 200
GIT_GREP_NO_MATCH = 1
RECENT_PR_COMMITS = 20
GITHUB_DEFAULT_HOST = "github.com"
GITLAB_NO_ACCESS = 0
REPOSITORY_NAME = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
SCP_REMOTE = re.compile(r"^[\w.-]+@(?P<host>[^:/]+):(?P<path>.+)$")
URL_REMOTE = re.compile(r"^[a-z+]+://(?:[^@/]+@)?(?P<host>[^:/]+)(?::\d+)?/(?P<path>.+)$")
# Host fragments mapping a remote to its platform; self-hosted instances usually keep the name.
PLATFORM_HOSTS: tuple[tuple[str, Platform], ...] = (
    ("github", Platform.GITHUB),
    ("gitlab", Platform.GITLAB),
    ("codeberg", Platform.GITEA),
    ("gitea", Platform.GITEA),
    ("forgejo", Platform.GITEA),
    ("bitbucket", Platform.BITBUCKET),
    ("dev.azure.com", Platform.AZURE_DEVOPS),
    ("visualstudio.com", Platform.AZURE_DEVOPS),
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class HostedRepository:
    platform: Platform
    host: str
    path: str


def hosted_repository_from_remote(url: str) -> HostedRepository | None:
    """Platform, host and repository path of a remote URL; None for an unrecognised host."""
    text = url.strip()
    match = URL_REMOTE.match(text) or SCP_REMOTE.match(text)
    if match is None:
        return None
    host = match["host"].lower()
    platform = next((platform for fragment, platform in PLATFORM_HOSTS if fragment in host), None)
    if platform is None:
        return None
    path = match["path"].strip("/").removesuffix(".git")
    return HostedRepository(platform=platform, host=host, path=path)


def platform_from_remote(url: str) -> Platform | None:
    hosted = hosted_repository_from_remote(url)
    return None if hosted is None else hosted.platform


class SourceError(RuntimeError):
    """A repository or API could not be read; the message names the command and its error."""


class WriteRefusedError(SourceError):
    """Writing would overwrite a file or leave the working tree; nothing was written."""


@dataclass(frozen=True, slots=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str


class CommandRunner(Protocol):
    def run(self, args: Sequence[str], cwd: Path | None = None) -> CommandResult: ...


class SubprocessRunner:
    """Runs a command with a timeout and without a shell."""

    def run(self, args: Sequence[str], cwd: Path | None = None) -> CommandResult:
        try:
            completed = subprocess.run(
                list(args),
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=COMMAND_TIMEOUT_SECONDS,
                check=False,
            )
        except FileNotFoundError as error:
            raise SourceError(f"{args[0]} is not installed or not on PATH") from error
        except subprocess.TimeoutExpired as error:
            raise SourceError(
                f"{' '.join(args[:3])} timed out after {COMMAND_TIMEOUT_SECONDS}s"
            ) from error
        return CommandResult(completed.returncode, completed.stdout, completed.stderr)


class GitRepoFiles:
    """Files tracked at one git ref; the working tree and untracked files are never read."""

    def __init__(self, repo_dir: Path, ref: str, runner: CommandRunner) -> None:
        self._repo_dir = repo_dir
        self._ref = ref
        self._runner = runner
        self._paths: tuple[str, ...] | None = None

    def commit(self) -> str:
        return self._git("rev-parse", "--verify", "--quiet", f"{self._ref}^{{commit}}").strip()

    def paths(self) -> Sequence[str]:
        if self._paths is None:
            listing = self._git("ls-tree", "-r", "-z", "--name-only", self._ref)
            self._paths = tuple(sorted(path for path in listing.split("\0") if path))
        return self._paths

    def read_text(self, path: str) -> str:
        result = self._run("show", f"{self._ref}:{path}")
        self._check(result, "show", path)
        return result.stdout

    def grep(self, pattern: str, paths: Sequence[str], ignore_case: bool) -> frozenset[str]:
        matched: set[str] = set()
        prefix = f"{self._ref}:"
        for start in range(0, len(paths), GREP_PATHS_PER_CALL):
            chunk = paths[start : start + GREP_PATHS_PER_CALL]
            args = ["grep", "-I", "-l", "-z", "-E", *(["-i"] if ignore_case else [])]
            result = self._run(*args, "-e", pattern, self._ref, "--", *chunk)
            if result.returncode == GIT_GREP_NO_MATCH:
                continue
            self._check(result, "grep", pattern)
            matched.update(
                entry.removeprefix(prefix) for entry in result.stdout.split("\0") if entry
            )
        return frozenset(matched)

    def _git(self, *args: str) -> str:
        result = self._run(*args)
        self._check(result, args[0], self._ref)
        return result.stdout

    def _run(self, *args: str) -> CommandResult:
        # Literal pathspecs: tracked paths are passed back verbatim and may contain glob characters.
        return self._runner.run(
            ["git", "-C", str(self._repo_dir), "--literal-pathspecs", *args], cwd=None
        )

    def _check(self, result: CommandResult, command: str, subject: str) -> None:
        if result.returncode != 0:
            detail = result.stderr.strip() or f"exit code {result.returncode}"
            raise SourceError(
                f"git {command} failed in {self._repo_dir} for {subject!r} (ref {self._ref!r}): "
                f"{detail}"
            )


class _ApiCallFailedError(Exception):
    pass


class GitHubCliFactsSource:
    """Reads GitHub settings with `gh api`; a fact it cannot read stays None with a note why."""

    def __init__(
        self, repository: str, runner: CommandRunner, host: str = GITHUB_DEFAULT_HOST
    ) -> None:
        if not REPOSITORY_NAME.match(repository):
            raise SourceError(f"GitHub repository must be owner/name, got {repository!r}")
        self._repository = repository
        self._runner = runner
        self._host = host

    def fetch(self) -> HostingFacts:
        notes: list[str] = []
        base = f"repos/{self._repository}"
        try:
            repo = self._json(base)
        except _ApiCallFailedError as error:
            return HostingFacts(None, None, None, None, None, notes=(f"repository: {error}",))
        if not isinstance(repo, dict):
            raise SourceError(f"gh api {base}: expected an object, got {type(repo).__name__}")
        default_branch = str(repo.get("default_branch", "main"))

        return HostingFacts(
            branch_protected=self._attempt(
                "branch protection", notes, lambda: self._branch_protected(base, default_branch)
            ),
            secret_scanning_enabled=self._secret_scanning(repo, notes),
            label_names=self._attempt("labels", notes, lambda: self._labels(base)),
            release_dates=self._attempt("releases", notes, lambda: self._releases(base)),
            pr_feedback_minutes=self._attempt(
                "pull-request CI runs", notes, lambda: self._pr_feedback(base)
            ),
            notes=tuple(notes),
        )

    def _attempt[T](self, what: str, notes: list[str], read: "_Reader[T]") -> T | None:
        try:
            return read()
        except _ApiCallFailedError as error:
            notes.append(f"{what}: {error}")
            logger.warning("github fact unreadable", extra={"fact": what, "error": str(error)})
            return None

    def _branch_protected(self, base: str, branch: str) -> bool:
        """True only when a merge into the branch needs at least one approving review."""
        encoded = quote(branch, safe="")
        rules_readable = True
        try:
            rules = self._json(f"{base}/rules/branches/{encoded}")
            if isinstance(rules, list) and any(
                _requires_approval(rule.get("parameters"))
                for rule in rules
                if isinstance(rule, dict) and rule.get("type") == "pull_request"
            ):
                return True
        except _ApiCallFailedError:
            rules_readable = False
            logger.info("branch rules unreadable, falling back to classic branch protection")
        branch_info = self._json(f"{base}/branches/{encoded}")
        if not (isinstance(branch_info, dict) and branch_info.get("protected") is True):
            if rules_readable:
                return False
            raise _ApiCallFailedError(
                f"rulesets for {branch!r} unreadable and the branch has no classic protection"
            )
        # The protected flag is also set by status-check or force-push rules alone.
        try:
            reviews = self._json(
                f"{base}/branches/{encoded}/protection/required_pull_request_reviews"
            )
        except _ApiCallFailedError as error:
            raise _ApiCallFailedError(
                f"{branch!r} is protected but its review requirement is unreadable "
                f"(needs admin access): {error}"
            ) from error
        return _requires_approval(reviews)

    def _secret_scanning(self, repo: dict[str, object], notes: list[str]) -> bool | None:
        settings = repo.get("security_and_analysis")
        scanning = settings.get("secret_scanning") if isinstance(settings, dict) else None
        status = scanning.get("status") if isinstance(scanning, dict) else None
        if status not in {"enabled", "disabled"}:
            notes.append("secret scanning: setting hidden from this token (needs admin access)")
            return None
        return status == "enabled"

    def _labels(self, base: str) -> tuple[str, ...]:
        output = self._call("--paginate", f"{base}/labels?per_page=100", "--jq", ".[].name")
        return tuple(line for line in output.splitlines() if line)

    def _releases(self, base: str) -> tuple[datetime, ...]:
        releases = self._json(f"{base}/releases?per_page=100")
        if not isinstance(releases, list):
            raise _ApiCallFailedError(f"expected a list of releases, got {releases!r:.80}")
        return tuple(
            datetime.fromisoformat(release["published_at"])
            for release in releases
            if isinstance(release, dict)
            and not release.get("draft")
            and isinstance(release.get("published_at"), str)
        )

    def _pr_feedback(self, base: str) -> tuple[float, ...]:
        """Minutes from the first run queued to the last run finished, per pull-request commit.

        Re-run attempts are skipped: their creation time is the original run's, so the span
        would include however long nobody looked.
        """
        runs = self._json(f"{base}/actions/runs?event=pull_request&status=success&per_page=100")
        workflow_runs = runs.get("workflow_runs") if isinstance(runs, dict) else None
        if not isinstance(workflow_runs, list):
            raise _ApiCallFailedError(f"expected workflow_runs, got {runs!r:.80}")
        first_queued: dict[str, datetime] = {}
        last_finished: dict[str, datetime] = {}
        for run in workflow_runs:
            if not isinstance(run, dict) or run.get("run_attempt", 1) != 1:
                continue
            created, finished = run.get("created_at"), run.get("updated_at")
            if not isinstance(created, str) or not isinstance(finished, str):
                continue
            sha = str(run.get("head_sha"))
            queued_at = datetime.fromisoformat(created)
            finished_at = datetime.fromisoformat(finished)
            first_queued[sha] = min(first_queued.get(sha, queued_at), queued_at)
            last_finished[sha] = max(last_finished.get(sha, finished_at), finished_at)
        durations = tuple(
            (last_finished[sha] - first_queued[sha]).total_seconds() / 60
            for sha in list(first_queued)[:RECENT_PR_COMMITS]
        )
        if durations:
            logger.info(
                "pull-request feedback times read",
                extra={"commits": len(durations), "median": statistics.median(durations)},
            )
        return durations

    def _json(self, endpoint: str) -> object:
        output = self._call(endpoint)
        try:
            return json.loads(output)
        except json.JSONDecodeError as error:
            raise _ApiCallFailedError(
                f"gh api {endpoint} returned invalid JSON: {error}"
            ) from error

    def _call(self, *args: str) -> str:
        result = self._runner.run(["gh", "api", "--hostname", self._host, *args])
        if result.returncode != 0:
            first_line = (result.stderr.strip().splitlines() or [f"exit {result.returncode}"])[0]
            raise _ApiCallFailedError(f"gh api failed: {first_line}")
        return result.stdout


class _Reader[T](Protocol):
    def __call__(self) -> T: ...


def _requires_approval(parameters: object) -> bool:
    if not isinstance(parameters, dict):
        return False
    count = parameters.get("required_approving_review_count")
    return isinstance(count, int) and count >= 1


class WorkingTreeWriter:
    """Writes generated files into a working tree, never over an existing file."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def write(self, files: Sequence[GeneratedFile]) -> None:
        """Writes every file, or none when any would overwrite or escape the tree."""
        targets = [(self._root / file.path).resolve() for file in files]
        outside = [
            file.path
            for file, target in zip(files, targets, strict=True)
            if not target.is_relative_to(self._root)
        ]
        if outside:
            raise WriteRefusedError(f"refusing to write outside {self._root}: {outside}")
        existing = [
            file.path for file, target in zip(files, targets, strict=True) if target.exists()
        ]
        if existing:
            raise WriteRefusedError(
                f"refusing to overwrite existing file(s) in {self._root}: {existing}; "
                "merge the generated content by hand"
            )
        for file, target in zip(files, targets, strict=True):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(file.content, encoding="utf-8")
            logger.info("wrote generated file", extra={"path": file.path})


class HostingFactsSource(Protocol):
    def fetch(self) -> HostingFacts: ...


class GitLabCliFactsSource:
    """Reads GitLab project settings with `glab api`; unreadable facts stay None with a note."""

    def __init__(self, host: str, project_path: str, runner: CommandRunner) -> None:
        self._host = host
        self._project = f"projects/{quote(project_path, safe='')}"
        self._runner = runner

    def fetch(self) -> HostingFacts:
        notes = [
            "secret scanning: GitLab secret detection and push protection are project settings "
            "or a CI template; the CI configuration is checked instead"
        ]
        try:
            project = self._json(self._project)
        except _ApiCallFailedError as error:
            return HostingFacts(None, None, None, None, None, notes=(f"project: {error}",))
        branch = str(project.get("default_branch", "main")) if isinstance(project, dict) else "main"
        return HostingFacts(
            branch_protected=self._attempt(
                "branch protection", notes, lambda: self._protected(branch)
            ),
            secret_scanning_enabled=None,
            label_names=self._attempt("labels", notes, self._labels),
            release_dates=self._attempt("releases", notes, self._releases),
            pr_feedback_minutes=self._attempt("merge request pipelines", notes, self._pipelines),
            notes=tuple(notes),
        )

    def _attempt[T](self, what: str, notes: list[str], read: "_Reader[T]") -> T | None:
        try:
            return read()
        except _ApiCallFailedError as error:
            notes.append(f"{what}: {error}")
            return None

    def _protected(self, branch: str) -> bool:
        """True only when no one may push directly and a merge request needs an approval."""
        rules = self._json(f"{self._project}/protected_branches?per_page=100")
        if not isinstance(rules, list):
            raise _ApiCallFailedError(f"expected a list of protected branches, got {rules!r:.80}")
        matching = [
            rule
            for rule in rules
            if isinstance(rule, dict) and _gitlab_branch_matches(str(rule.get("name", "")), branch)
        ]
        # GitLab applies the most permissive of the matching rules.
        if not matching or not all(_gitlab_blocks_pushes(rule) for rule in matching):
            return False
        approval_rules = self._json(f"{self._project}/approval_rules?per_page=100")
        if not isinstance(approval_rules, list):
            raise _ApiCallFailedError(
                f"expected a list of approval rules, got {approval_rules!r:.80}"
            )
        matching_names = {str(rule.get("name")) for rule in matching}
        return any(
            _gitlab_approval_applies(rule, matching_names)
            for rule in approval_rules
            if isinstance(rule, dict)
        )

    def _labels(self) -> tuple[str, ...]:
        labels = self._json(f"{self._project}/labels?per_page=100")
        if not isinstance(labels, list):
            raise _ApiCallFailedError(f"expected a list of labels, got {labels!r:.80}")
        return tuple(
            str(label["name"]) for label in labels if isinstance(label, dict) and "name" in label
        )

    def _releases(self) -> tuple[datetime, ...]:
        releases = self._json(f"{self._project}/releases?per_page=100")
        if not isinstance(releases, list):
            raise _ApiCallFailedError(f"expected a list of releases, got {releases!r:.80}")
        return tuple(
            datetime.fromisoformat(release["released_at"])
            for release in releases
            if isinstance(release, dict) and isinstance(release.get("released_at"), str)
        )

    def _pipelines(self) -> tuple[float, ...]:
        pipelines = self._json(
            f"{self._project}/pipelines?source=merge_request_event&status=success&per_page=100"
        )
        if not isinstance(pipelines, list):
            raise _ApiCallFailedError(f"expected a list of pipelines, got {pipelines!r:.80}")
        slowest: dict[str, float] = defaultdict(float)
        for pipeline in pipelines:
            if not isinstance(pipeline, dict):
                continue
            started, finished = pipeline.get("created_at"), pipeline.get("updated_at")
            if not isinstance(started, str) or not isinstance(finished, str):
                continue
            minutes = (
                datetime.fromisoformat(finished) - datetime.fromisoformat(started)
            ).total_seconds() / 60
            sha = str(pipeline.get("sha"))
            slowest[sha] = max(slowest[sha], minutes)
        return tuple(list(slowest.values())[:RECENT_PR_COMMITS])

    def _json(self, endpoint: str) -> object:
        result = self._runner.run(["glab", "api", "--hostname", self._host, endpoint])
        if result.returncode != 0:
            first_line = (result.stderr.strip().splitlines() or [f"exit {result.returncode}"])[0]
            raise _ApiCallFailedError(f"glab api failed: {first_line}")
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as error:
            raise _ApiCallFailedError(
                f"glab api {endpoint} returned invalid JSON: {error}"
            ) from error


def _gitlab_branch_matches(pattern: str, branch: str) -> bool:
    """GitLab protected-branch names match literally, with `*` as the only wildcard."""
    expression = ".*".join(re.escape(part) for part in pattern.split("*"))
    return re.fullmatch(expression, branch) is not None


def _gitlab_blocks_pushes(rule: dict[str, object]) -> bool:
    levels = rule.get("push_access_levels")
    return isinstance(levels, list) and all(
        isinstance(level, dict)
        and level.get("access_level") == GITLAB_NO_ACCESS
        and not any(level.get(key) for key in ("user_id", "group_id", "deploy_key_id"))
        for level in levels
    )


def _gitlab_approval_applies(rule: dict[str, object], protected_names: set[str]) -> bool:
    required = rule.get("approvals_required")
    if not isinstance(required, int) or required < 1:
        return False
    branches = rule.get("protected_branches")
    if rule.get("applies_to_all_protected_branches") is True or not branches:
        return True
    return isinstance(branches, list) and any(
        isinstance(entry, dict) and entry.get("name") in protected_names for entry in branches
    )


def hosting_facts_source(
    hosted: HostedRepository, runner: CommandRunner
) -> HostingFactsSource | None:
    """The facts adapter for a platform; None where no CLI adapter exists yet."""
    match hosted.platform:
        case Platform.GITHUB:
            return GitHubCliFactsSource(hosted.path, runner, host=hosted.host)
        case Platform.GITLAB:
            return GitLabCliFactsSource(hosted.host, hosted.path, runner)
        case _:
            return None
