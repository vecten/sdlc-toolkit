"""Facts read from a repository's sources: environment variables it reads, commands it defines."""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Protocol

from readiness.stack import Ecosystem, detect_stack

NAME = r"([A-Z][A-Z0-9_]*)"
QUOTED = rf"""["']{NAME}["']"""
SOURCE_ENV_READS = tuple(
    re.compile(pattern)
    for pattern in (
        rf"os\.environ\[\s*{QUOTED}",
        rf"os\.environ\.get\(\s*{QUOTED}",
        rf"os\.getenv\(\s*{QUOTED}",
        rf"process\.env\.{NAME}",
        rf"process\.env\[\s*{QUOTED}",
        rf"import\.meta\.env\.{NAME}",
        rf'os\.(?:Getenv|LookupEnv)\(\s*"{NAME}"',
        rf'env::var(?:_os)?\(\s*"{NAME}"',
        rf'env!\(\s*"{NAME}"',
        rf"ENV(?:\[|\.fetch\()\s*{QUOTED}",
        rf'System\.getenv\(\s*"{NAME}"',
        rf'Environment\.GetEnvironmentVariable\(\s*"{NAME}"',
        rf"(?<![\w.])getenv\(\s*{QUOTED}",
        rf"\$_ENV\[\s*{QUOTED}",
    )
)
COMPOSE_ENV_READ = re.compile(rf"\$\{{{NAME}(?::?[-?+][^}}]*)?\}}")
# Portable ERE prefilter so only candidate files are read.
ENV_READ_HINT = (
    r"environ|getenv|process\.env|import\.meta\.env|Getenv|LookupEnv|env::var|env!|ENV"
    r"|GetEnvironmentVariable|\$\{"
)

SOURCE_GLOBS = tuple(
    f"**/*.{extension}"
    for extension in (
        "py",
        "ts",
        "tsx",
        "js",
        "jsx",
        "mjs",
        "cjs",
        "go",
        "rs",
        "rb",
        "java",
        "kt",
        "cs",
        "php",
    )
)
COMPOSE_GLOBS = (
    "**/docker-compose*.yml",
    "**/docker-compose*.yaml",
    "**/compose*.yml",
    "**/compose*.yaml",
)
NON_RUNTIME_GLOBS = (
    "**/tests/**",
    "**/test/**",
    "**/__tests__/**",
    "**/test_*.py",
    "**/*_test.py",
    "**/*_test.go",
    "**/*.test.*",
    "**/*.spec.*",
    "**/fixtures/**",
    "**/testdata/**",
    "**/node_modules/**",
    "**/vendor/**",
)
# Set by the shell, the OS or the CI runner; never part of an app's configuration.
PLATFORM_VARIABLES = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "PWD",
        "SHELL",
        "LANG",
        "TERM",
        "TMPDIR",
        "TZ",
        "CI",
        "HOSTNAME",
        "MAKE",
        "MAKEFLAGS",
    }
)
PLATFORM_PREFIXES = ("GITHUB_", "RUNNER_", "ACTIONS_", "GITLAB_", "CI_")

MAKEFILES = ("Makefile", "makefile", "GNUmakefile")
JUSTFILES = ("justfile", "Justfile", ".justfile")
MAKE_TARGET = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)\s*:(?![:=])[^#\n]*(?:##\s*(.*))?$")
JUST_RECIPE = re.compile(r"^@?([A-Za-z_][A-Za-z0-9_-]*)(?:\s[^:=]*)?:(?!=)")
SCRIPT_RUNNERS = {
    "npm": "npm --prefix {dir} run {name}",
    "pnpm": "pnpm --dir {dir} run {name}",
    "yarn": "yarn --cwd {dir} run {name}",
    "bun": "bun --cwd {dir} run {name}",
}
ROOT_SCRIPT_RUNNERS = {
    "npm": "npm run {name}",
    "pnpm": "pnpm run {name}",
    "yarn": "yarn run {name}",
    "bun": "bun run {name}",
}


class ProjectFactsError(ValueError):
    """A source file could not be interpreted; the message names it."""


class SourceFiles(Protocol):
    def paths(self) -> Sequence[str]: ...

    def grep(self, pattern: str, paths: Sequence[str], ignore_case: bool) -> frozenset[str]: ...

    def read_text(self, path: str) -> str: ...


@dataclass(frozen=True, slots=True)
class EnvVarUse:
    name: str
    path: str


@dataclass(frozen=True, slots=True)
class TaskCommand:
    command: str
    description: str


def find_env_vars(files: SourceFiles) -> tuple[EnvVarUse, ...]:
    """Application environment variables read in runtime code, each with its first reader."""
    candidates = [
        path
        for path in files.paths()
        if _matches(path, SOURCE_GLOBS + COMPOSE_GLOBS) and not _matches(path, NON_RUNTIME_GLOBS)
    ]
    first_reader: dict[str, str] = {}
    for path in sorted(files.grep(ENV_READ_HINT, candidates, False)):
        text = files.read_text(path)
        patterns = (COMPOSE_ENV_READ,) if _matches(path, COMPOSE_GLOBS) else SOURCE_ENV_READS
        for pattern in patterns:
            for name in pattern.findall(text):
                if not _platform_variable(name):
                    first_reader.setdefault(name, path)
    return tuple(EnvVarUse(name, path) for name, path in sorted(first_reader.items()))


def find_task_commands(files: SourceFiles) -> tuple[TaskCommand, ...]:
    """Commands a contributor runs: make targets, just recipes and package scripts."""
    paths = files.paths()
    commands: list[TaskCommand] = []
    for makefile in (name for name in MAKEFILES if name in paths):
        commands.extend(_make_targets(files.read_text(makefile)))
    for justfile in (name for name in JUSTFILES if name in paths):
        commands.extend(_just_recipes(files.read_text(justfile)))
    for component in detect_stack(paths):
        if component.ecosystem is Ecosystem.NODE:
            commands.extend(
                _package_scripts(
                    component.manifest,
                    files.read_text(component.manifest),
                    component.directory,
                    component.package_manager or "npm",
                )
            )
    return tuple(commands)


def _make_targets(text: str) -> list[TaskCommand]:
    targets: list[tuple[str, str | None]] = []
    for line in text.splitlines():
        match = MAKE_TARGET.match(line)
        if match and "%" not in match[1] and match[1] not in {name for name, _ in targets}:
            targets.append((match[1], match[2]))
    documented = [(name, help_text) for name, help_text in targets if help_text]
    chosen = documented or targets
    return [TaskCommand(f"make {name}", (help_text or "").strip()) for name, help_text in chosen]


def _just_recipes(text: str) -> list[TaskCommand]:
    recipes: list[TaskCommand] = []
    comment = ""
    for line in text.splitlines():
        if line.startswith("#"):
            comment = line.lstrip("# ").strip()
            continue
        match = JUST_RECIPE.match(line)
        if match and ":=" not in line:
            recipes.append(TaskCommand(f"just {match[1]}", comment))
        comment = ""
    return recipes


def _package_scripts(manifest: str, text: str, directory: str, manager: str) -> list[TaskCommand]:
    try:
        document = json.loads(text)
    except json.JSONDecodeError as error:
        raise ProjectFactsError(f"{manifest} is not valid JSON: {error}") from error
    scripts = document.get("scripts", {}) if isinstance(document, dict) else None
    if not isinstance(scripts, dict):
        raise ProjectFactsError(f"{manifest}: 'scripts' must be an object, got {scripts!r}")
    template = ROOT_SCRIPT_RUNNERS[manager] if directory == "." else SCRIPT_RUNNERS[manager]
    return [TaskCommand(template.format(dir=directory, name=name), "") for name in sorted(scripts)]


def _matches(path: str, globs: Sequence[str]) -> bool:
    posix = PurePosixPath(path)
    return any(posix.full_match(glob) for glob in globs)


def _platform_variable(name: str) -> bool:
    return name in PLATFORM_VARIABLES or name.startswith(PLATFORM_PREFIXES)
