# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Assess a repository's agent readiness at one git ref and write Markdown and JSON reports.

Reads only: tracked files at --ref through git, and GitHub settings through `gh api`.

Exit codes: 0 assessed, 2 invalid input (arguments, rubric, judgements, previous report),
3 a source could not be read (not a git repository, unknown ref, git missing).
"""

import argparse
import json
import logging
import sys
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from enum import IntEnum
from pathlib import Path

from readiness.assessment import build_assessment
from readiness.evaluate import missing_apps
from readiness.model import (
    NO_JUDGEMENTS,
    ROOT_APP,
    UNAVAILABLE_GITHUB_FACTS,
    AppPath,
    GitHubFacts,
)
from readiness.report import render_markdown
from readiness.rubric import RubricError, load_rubric
from readiness.serialization import (
    InputError,
    assessment_to_json,
    parse_judgements,
    parse_previous_assessment,
)
from readiness.sources import (
    REPOSITORY_NAME,
    CommandRunner,
    GhCliGitHubFactsSource,
    GitRepoFiles,
    SourceError,
    SubprocessRunner,
    github_repository_from_remote,
)

BUNDLED_CRITERIA = Path(__file__).resolve().parent.parent / "criteria.toml"
STANDARD_LOG_RECORD_FIELDS = frozenset(vars(logging.makeLogRecord({}))) | {"message", "asctime"}

logger = logging.getLogger("assess_readiness")


class ExitCode(IntEnum):
    OK = 0
    INVALID_INPUT = 2
    SOURCE_UNREADABLE = 3


class JsonLogFormatter(logging.Formatter):
    def __init__(self, run_id: str) -> None:
        super().__init__()
        self._run_id = run_id

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "at": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
            "run_id": self._run_id,
        }
        entry |= {
            key: value
            for key, value in vars(record).items()
            if key not in STANDARD_LOG_RECORD_FIELDS
        }
        return json.dumps(entry, default=str)


def parse_arguments(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--repo", type=Path, default=Path(), help="git repository to assess")
    parser.add_argument(
        "--ref", default="HEAD", help="revision to assess, e.g. origin/main (default: HEAD)"
    )
    github = parser.add_mutually_exclusive_group()
    github.add_argument(
        "--github-repo", help="owner/name; default: read from the origin remote if on github.com"
    )
    github.add_argument("--no-github", action="store_true", help="skip GitHub settings")
    parser.add_argument(
        "--app",
        action="append",
        default=[],
        help="app directory for per-app criteria; repeat for a monorepo (default: the root)",
    )
    parser.add_argument("--criteria", type=Path, default=BUNDLED_CRITERIA, help="rubric TOML")
    parser.add_argument("--judgements", type=Path, help="JSON verdicts for criteria needing review")
    parser.add_argument("--previous", type=Path, help="earlier JSON report to compare against")
    parser.add_argument("--json-out", type=Path, help="write the JSON report here")
    parser.add_argument("--markdown-out", type=Path, help="write Markdown here instead of stdout")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING"])
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> ExitCode:
    arguments = parse_arguments(argv)
    run_id = uuid.uuid4().hex[:12]
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonLogFormatter(run_id))
    logging.basicConfig(level=arguments.log_level, handlers=[handler])

    try:
        return run(arguments)
    except (RubricError, InputError) as error:
        logger.error("invalid input", extra={"error": str(error)})
        return ExitCode.INVALID_INPUT
    except SourceError as error:
        logger.error("source unreadable", extra={"error": str(error)})
        return ExitCode.SOURCE_UNREADABLE


def run(arguments: argparse.Namespace) -> ExitCode:
    repo_dir: Path = arguments.repo.resolve()
    runner = SubprocessRunner()
    rubric = load_rubric(_read(arguments.criteria, "criteria"))
    judgements = (
        parse_judgements(_read(arguments.judgements, "judgements"), rubric)
        if arguments.judgements
        else NO_JUDGEMENTS
    )
    previous = (
        parse_previous_assessment(_read(arguments.previous, "previous report"))
        if arguments.previous
        else None
    )

    files = GitRepoFiles(repo_dir, arguments.ref, runner)
    commit = files.commit()
    apps = tuple(AppPath(app.strip("/") or ".") for app in arguments.app) or (ROOT_APP,)
    if unknown := missing_apps(files.paths(), apps):
        raise InputError(f"no tracked files under app path(s) {unknown} at {arguments.ref}")

    repository = _github_repository(arguments, repo_dir, runner)
    facts = _github_facts(repository, runner)
    logger.info(
        "assessing",
        extra={
            "repo": str(repo_dir),
            "ref": arguments.ref,
            "commit": commit,
            "apps": list(apps),
            "github": repository,
            "rubric_version": rubric.version,
            "judgements": len(judgements.for_all_apps) + len(judgements.for_one_app),
        },
    )

    assessment = build_assessment(
        rubric=rubric,
        files=files,
        apps=apps,
        facts=facts,
        judgements=judgements,
        assessed_at=datetime.now(UTC),
        repository=repository or repo_dir.name,
        ref=arguments.ref,
        commit=commit,
    )
    markdown = render_markdown(assessment, previous)
    if arguments.markdown_out:
        arguments.markdown_out.write_text(markdown, encoding="utf-8")
    else:
        sys.stdout.write(markdown)
    if arguments.json_out:
        arguments.json_out.write_text(assessment_to_json(assessment), encoding="utf-8")
    logger.info(
        "assessed",
        extra={"level": int(assessment.achieved_level), "commit": commit},
    )
    return ExitCode.OK


def _github_repository(
    arguments: argparse.Namespace, repo_dir: Path, runner: CommandRunner
) -> str | None:
    if arguments.no_github:
        return None
    if arguments.github_repo:
        if not REPOSITORY_NAME.match(arguments.github_repo):
            raise InputError(f"--github-repo must be owner/name, got {arguments.github_repo!r}")
        return arguments.github_repo
    remote = runner.run(["git", "-C", str(repo_dir), "remote", "get-url", "origin"])
    repository = github_repository_from_remote(remote.stdout) if remote.returncode == 0 else None
    if repository is None:
        logger.warning("no github.com origin remote; GitHub criteria will be unknown")
    return repository


def _github_facts(repository: str | None, runner: CommandRunner) -> GitHubFacts:
    if repository is None:
        return UNAVAILABLE_GITHUB_FACTS
    try:
        return GhCliGitHubFactsSource(repository, runner).fetch()
    except SourceError as error:
        logger.warning("GitHub settings unreadable", extra={"error": str(error)})
        return GitHubFacts(None, None, None, None, None, notes=(str(error),))


def _read(path: Path, what: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as error:
        raise InputError(f"cannot read {what} file {path}: {error}") from error


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
