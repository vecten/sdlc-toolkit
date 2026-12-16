# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Tools for the fix-* readiness skills: plan fixes, read project facts, scaffold files.

  plan      ordered fixer-skill plan from an assess-readiness JSON report
  facts     JSON facts about a repo at a ref: stack, env vars, commands, top-level dirs
  scaffold  generate files that fix criteria; prints them (dry run) unless --write

Reads the repository at --ref through git; --write writes into the --repo working tree and
never overwrites a file.

Exit codes: 0 done, 2 invalid input, 3 a source could not be read, 4 writing refused
(a file exists or a path leaves the tree; nothing was written).
"""

import argparse
import json
import logging
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from enum import IntEnum, StrEnum
from pathlib import Path, PurePosixPath

from readiness.fixplan import parse_report_for_fixes, plan_fixes
from readiness.fixplan_render import render_fix_plan
from readiness.generators import (
    GeneratedFile,
    GeneratorError,
    UpdateTool,
    agents_md,
    codeowners,
    dependency_updates,
    devcontainer,
    env_template,
    issue_templates,
    labels,
    pr_template,
)
from readiness.logsetup import configure_logging
from readiness.model import Platform
from readiness.projectfacts import ProjectFactsError, find_env_vars, find_task_commands
from readiness.rubric import RubricError, load_rubric, rubric_with_extensions
from readiness.serialization import InputError
from readiness.sources import (
    GitRepoFiles,
    SourceError,
    SubprocessRunner,
    WorkingTreeWriter,
    WriteRefusedError,
    platform_from_remote,
)
from readiness.stack import StackComponent, detect_stack

BUNDLED_CRITERIA = Path(__file__).resolve().parent.parent / "criteria.toml"

logger = logging.getLogger("fix_readiness")


class ExitCode(IntEnum):
    OK = 0
    INVALID_INPUT = 2
    SOURCE_UNREADABLE = 3
    WRITE_REFUSED = 4


class Generator(StrEnum):
    DEPENDENCY_UPDATES = "dependency-updates"
    PR_TEMPLATE = "pr-template"
    ISSUE_TEMPLATES = "issue-templates"
    LABELS = "labels"
    ENV_TEMPLATE = "env-template"
    DEVCONTAINER = "devcontainer"
    CODEOWNERS = "codeowners"
    AGENTS_MD = "agents-md"


def parse_arguments(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING"])
    commands = parser.add_subparsers(dest="command", required=True)

    plan = commands.add_parser("plan", help="ordered fixer plan from a report")
    plan.add_argument("--report", type=Path, required=True, help="assess-readiness JSON report")
    plan.add_argument("--criteria", type=Path, default=BUNDLED_CRITERIA)
    plan.add_argument(
        "--criteria-extension",
        type=Path,
        action="append",
        default=[],
        help="the extensions the assessment used, in the same order (repeatable)",
    )
    plan.add_argument("--markdown-out", type=Path, help="write here instead of stdout")

    facts = commands.add_parser("facts", help="stack, env vars, commands and dirs as JSON")
    _add_repo_arguments(facts)

    scaffold = commands.add_parser("scaffold", help="generate files fixing a criterion")
    scaffold.add_argument("generator", choices=[generator.value for generator in Generator])
    _add_repo_arguments(scaffold)
    scaffold.add_argument(
        "--platform",
        choices=[platform.value for platform in Platform],
        help="default: read from the origin remote",
    )
    scaffold.add_argument(
        "--tool", choices=[tool.value for tool in UpdateTool], default=UpdateTool.DEPENDABOT.value
    )
    scaffold.add_argument("--automerge", action="store_true", help="auto-merge patch updates")
    scaffold.add_argument(
        "--default-owner",
        action="append",
        default=[],
        help="codeowners: owner of everything (@user or @org/team), repeatable",
    )
    scaffold.add_argument(
        "--owner",
        action="append",
        default=[],
        help="codeowners: PATH=@owner, repeatable; end PATH with / to match directories only",
    )
    scaffold.add_argument("--write", action="store_true", help="write files (default: dry run)")
    return parser.parse_args(argv)


def _add_repo_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--repo", type=Path, default=Path(), help="git repository")
    parser.add_argument("--ref", default="HEAD", help="revision facts are read from")


def main(argv: Sequence[str]) -> ExitCode:
    arguments = parse_arguments(argv)
    configure_logging(arguments.log_level)
    try:
        match arguments.command:
            case "plan":
                return run_plan(arguments)
            case "facts":
                return run_facts(arguments)
            case _:
                return run_scaffold(arguments)
    except (RubricError, InputError, GeneratorError, ProjectFactsError) as error:
        logger.error("invalid input", extra={"error": str(error)})
        return ExitCode.INVALID_INPUT
    except WriteRefusedError as error:
        logger.error("write refused", extra={"error": str(error)})
        return ExitCode.WRITE_REFUSED
    except SourceError as error:
        logger.error("source unreadable", extra={"error": str(error)})
        return ExitCode.SOURCE_UNREADABLE


def run_plan(arguments: argparse.Namespace) -> ExitCode:
    rubric = rubric_with_extensions(
        load_rubric(_read(arguments.criteria, "criteria")),
        [_read(path, "criteria extension") for path in arguments.criteria_extension],
    )
    plan = plan_fixes(rubric, parse_report_for_fixes(_read(arguments.report, "report")))
    markdown = render_fix_plan(plan)
    if arguments.markdown_out:
        arguments.markdown_out.write_text(markdown, encoding="utf-8")
    else:
        sys.stdout.write(markdown)
    logger.info("planned", extra={"fixers": len(plan.tasks), "to_judge": len(plan.to_judge)})
    return ExitCode.OK


def run_facts(arguments: argparse.Namespace) -> ExitCode:
    files = GitRepoFiles(arguments.repo.resolve(), arguments.ref, SubprocessRunner())
    paths = files.paths()
    document = {
        "ref": arguments.ref,
        "commit": files.commit(),
        "stack": [asdict(component) for component in detect_stack(paths)],
        "env_vars": [asdict(use) for use in find_env_vars(files)],
        "commands": [asdict(command) for command in find_task_commands(files)],
        "top_level_directories": _top_level_directories(paths),
    }
    sys.stdout.write(json.dumps(document, indent=2, default=str) + "\n")
    return ExitCode.OK


def run_scaffold(arguments: argparse.Namespace) -> ExitCode:
    repo_dir: Path = arguments.repo.resolve()
    runner = SubprocessRunner()
    files = GitRepoFiles(repo_dir, arguments.ref, runner)
    request = ScaffoldRequest(arguments, files, repo_dir, runner)
    generated = GENERATOR_STRATEGIES[Generator(arguments.generator)](request)
    if arguments.write:
        WorkingTreeWriter(repo_dir).write(generated)
        sys.stdout.write("".join(f"wrote {file.path}\n" for file in generated))
    else:
        sys.stdout.write(
            "".join(f"--- would write {file.path}\n{file.content}\n" for file in generated)
        )
    logger.info(
        "scaffolded",
        extra={
            "generator": arguments.generator,
            "written": arguments.write,
            "files": [file.path for file in generated],
        },
    )
    return ExitCode.OK


@dataclass(frozen=True, slots=True)
class ScaffoldRequest:
    """Everything a generator may need, read once from the arguments and the repository."""

    arguments: argparse.Namespace
    files: GitRepoFiles
    repo_dir: Path
    runner: SubprocessRunner

    def stack(self) -> tuple[StackComponent, ...]:
        return detect_stack(self.files.paths())

    def platform(self) -> Platform:
        return _platform(self.arguments, self.repo_dir, self.runner)


def _dependency_updates(request: ScaffoldRequest) -> tuple[GeneratedFile, ...]:
    return dependency_updates(
        request.stack(),
        UpdateTool(request.arguments.tool),
        automerge=request.arguments.automerge,
        platform=request.platform(),
    )


def _codeowners(request: ScaffoldRequest) -> tuple[GeneratedFile, ...]:
    if not request.arguments.default_owner:
        raise InputError("codeowners needs --default-owner (e.g. @org/team)")
    return codeowners(
        request.platform(), tuple(request.arguments.default_owner), _owners(request.arguments.owner)
    )


def _agents_md(request: ScaffoldRequest) -> tuple[GeneratedFile, ...]:
    paths = request.files.paths()
    return agents_md(
        detect_stack(paths), find_task_commands(request.files), _top_level_directories(paths)
    )


GENERATOR_STRATEGIES: Mapping[Generator, Callable[[ScaffoldRequest], tuple[GeneratedFile, ...]]] = {
    Generator.DEPENDENCY_UPDATES: _dependency_updates,
    Generator.PR_TEMPLATE: lambda request: pr_template(request.platform()),
    Generator.ISSUE_TEMPLATES: lambda request: issue_templates(request.platform()),
    Generator.LABELS: lambda request: labels(request.stack(), request.platform()),
    Generator.ENV_TEMPLATE: lambda request: env_template(find_env_vars(request.files)),
    Generator.DEVCONTAINER: lambda request: devcontainer(request.stack()),
    Generator.CODEOWNERS: _codeowners,
    Generator.AGENTS_MD: _agents_md,
}


def _platform(arguments: argparse.Namespace, repo_dir: Path, runner: SubprocessRunner) -> Platform:
    if arguments.platform:
        return Platform(arguments.platform)
    remote = runner.run(["git", "-C", str(repo_dir), "remote", "get-url", "origin"])
    platform = platform_from_remote(remote.stdout) if remote.returncode == 0 else None
    if platform is None:
        raise InputError("cannot tell the platform from the origin remote; pass --platform")
    return platform


def _owners(pairs: Sequence[str]) -> dict[str, str]:
    owners: dict[str, str] = {}
    for pair in pairs:
        path, separator, owner = pair.partition("=")
        if not separator or not path or not owner:
            raise InputError(f"--owner must be PATH=@owner, got {pair!r}")
        owners[path] = owner
    return owners


def _top_level_directories(paths: Sequence[str]) -> list[str]:
    return sorted(
        {
            PurePosixPath(path).parts[0]
            for path in paths
            if len(PurePosixPath(path).parts) > 1 and not path.startswith(".")
        }
    )


def _read(path: Path, what: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as error:
        raise InputError(f"cannot read {what} file {path}: {error}") from error


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
