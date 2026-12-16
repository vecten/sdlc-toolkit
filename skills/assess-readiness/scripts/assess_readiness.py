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
import logging
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from enum import IntEnum
from pathlib import Path

from readiness.assessment import build_assessment
from readiness.evaluate import missing_apps
from readiness.logsetup import configure_logging
from readiness.model import (
    NO_JUDGEMENTS,
    ROOT_APP,
    UNAVAILABLE_HOSTING_FACTS,
    AppPath,
    HostingFacts,
)
from readiness.report import render_markdown
from readiness.rubric import (
    REPOSITORY_EXTENSION_PATH,
    RubricError,
    load_rubric,
    rubric_with_extensions,
)
from readiness.serialization import (
    InputError,
    assessment_to_json,
    parse_judgements,
    parse_previous_assessment,
)
from readiness.sources import (
    CommandRunner,
    GitRepoFiles,
    HostedRepository,
    SourceError,
    SubprocessRunner,
    hosted_repository_from_remote,
    hosting_facts_source,
)

BUNDLED_CRITERIA = Path(__file__).resolve().parent.parent / "criteria.toml"

logger = logging.getLogger("assess_readiness")


class ExitCode(IntEnum):
    OK = 0
    INVALID_INPUT = 2
    SOURCE_UNREADABLE = 3


def parse_arguments(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--repo", type=Path, default=Path(), help="git repository to assess")
    parser.add_argument(
        "--ref", default="HEAD", help="revision to assess, e.g. origin/main (default: HEAD)"
    )
    hosting = parser.add_mutually_exclusive_group()
    hosting.add_argument(
        "--remote",
        help="hosting URL of the repository (any platform); default: the origin remote",
    )
    hosting.add_argument(
        "--no-hosting", action="store_true", help="skip hosting settings (branch rules, labels...)"
    )
    parser.add_argument(
        "--app",
        action="append",
        default=[],
        help="app directory for per-app criteria; repeat for a monorepo (default: the root)",
    )
    parser.add_argument("--criteria", type=Path, default=BUNDLED_CRITERIA, help="base rubric TOML")
    parser.add_argument(
        "--criteria-extension",
        type=Path,
        action="append",
        default=[],
        help="extension TOML adding, overriding or disabling criteria; repeatable, applied after "
        "the repository's own .readiness/criteria.toml",
    )
    parser.add_argument("--judgements", type=Path, help="JSON verdicts for criteria needing review")
    parser.add_argument("--previous", type=Path, help="earlier JSON report to compare against")
    parser.add_argument("--json-out", type=Path, help="write the JSON report here")
    parser.add_argument("--markdown-out", type=Path, help="write Markdown here instead of stdout")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING"])
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> ExitCode:
    arguments = parse_arguments(argv)
    configure_logging(arguments.log_level)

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
    base_rubric = load_rubric(_read(arguments.criteria, "criteria"))
    previous = (
        parse_previous_assessment(_read(arguments.previous, "previous report"))
        if arguments.previous
        else None
    )

    files = GitRepoFiles(repo_dir, arguments.ref, runner)
    commit = files.commit()
    extension_texts: list[str] = []
    if REPOSITORY_EXTENSION_PATH in files.paths():
        extension_texts.append(files.read_text(REPOSITORY_EXTENSION_PATH))
    extension_texts += [_read(path, "criteria extension") for path in arguments.criteria_extension]
    rubric = rubric_with_extensions(base_rubric, extension_texts)
    logger.info("rubric", extra={"version": rubric.version, "criteria": len(rubric.criteria)})
    judgements = (
        parse_judgements(_read(arguments.judgements, "judgements"), rubric)
        if arguments.judgements
        else NO_JUDGEMENTS
    )
    apps = tuple(AppPath(app.strip("/") or ".") for app in arguments.app) or (ROOT_APP,)
    if unknown := missing_apps(files.paths(), apps):
        raise InputError(f"no tracked files under app path(s) {unknown} at {arguments.ref}")

    hosted = _hosted_repository(arguments, repo_dir, runner)
    facts = _hosting_facts(hosted, runner)
    repository = None if hosted is None else hosted.path
    logger.info(
        "assessing",
        extra={
            "repo": str(repo_dir),
            "ref": arguments.ref,
            "commit": commit,
            "apps": list(apps),
            "hosting": None if hosted is None else hosted.platform.value,
            "repository": repository,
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


def _hosted_repository(
    arguments: argparse.Namespace, repo_dir: Path, runner: CommandRunner
) -> HostedRepository | None:
    if arguments.no_hosting:
        return None
    url = arguments.remote
    if url is None:
        remote = runner.run(["git", "-C", str(repo_dir), "remote", "get-url", "origin"])
        url = remote.stdout if remote.returncode == 0 else ""
    hosted = hosted_repository_from_remote(url)
    if hosted is None and arguments.remote:
        raise InputError(f"--remote is not a recognised hosting URL: {arguments.remote!r}")
    if hosted is None:
        logger.warning("origin remote is not on a known platform; hosting facts will be unknown")
    return hosted


def _hosting_facts(hosted: HostedRepository | None, runner: CommandRunner) -> HostingFacts:
    if hosted is None:
        return UNAVAILABLE_HOSTING_FACTS
    try:
        source = hosting_facts_source(hosted, runner)
        if source is None:
            note = f"no facts adapter for {hosted.platform.value}; judge hosting criteria by hand"
            return HostingFacts(None, None, None, None, None, notes=(note,))
        return source.fetch()
    except SourceError as error:
        logger.warning("hosting settings unreadable", extra={"error": str(error)})
        return HostingFacts(None, None, None, None, None, notes=(str(error),))


def _read(path: Path, what: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as error:
        raise InputError(f"cannot read {what} file {path}: {error}") from error


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
