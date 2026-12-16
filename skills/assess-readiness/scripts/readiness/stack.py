"""Detects a repository's ecosystems and package managers from the manifests it tracks."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from fnmatch import fnmatch
from pathlib import PurePosixPath


class Ecosystem(StrEnum):
    PYTHON = "python"
    NODE = "node"
    GO = "go"
    RUST = "rust"
    JVM = "jvm"
    RUBY = "ruby"
    DOTNET = "dotnet"
    PHP = "php"
    TERRAFORM = "terraform"
    DOCKER = "docker"
    GITHUB_ACTIONS = "github_actions"


# (file-name glob, ecosystem, package manager when no lockfile says otherwise)
MANIFEST_RULES: tuple[tuple[str, Ecosystem, str | None], ...] = (
    ("pyproject.toml", Ecosystem.PYTHON, "pip"),
    ("setup.py", Ecosystem.PYTHON, "pip"),
    ("requirements*.txt", Ecosystem.PYTHON, "pip"),
    ("Pipfile", Ecosystem.PYTHON, "pipenv"),
    ("package.json", Ecosystem.NODE, "npm"),
    ("go.mod", Ecosystem.GO, "go"),
    ("Cargo.toml", Ecosystem.RUST, "cargo"),
    ("pom.xml", Ecosystem.JVM, "maven"),
    ("build.gradle", Ecosystem.JVM, "gradle"),
    ("build.gradle.kts", Ecosystem.JVM, "gradle"),
    ("Gemfile", Ecosystem.RUBY, "bundler"),
    ("*.csproj", Ecosystem.DOTNET, "nuget"),
    ("*.fsproj", Ecosystem.DOTNET, "nuget"),
    ("*.sln", Ecosystem.DOTNET, "nuget"),
    ("composer.json", Ecosystem.PHP, "composer"),
    ("*.tf", Ecosystem.TERRAFORM, None),
    ("Dockerfile", Ecosystem.DOCKER, None),
    ("*.Dockerfile", Ecosystem.DOCKER, None),
    ("compose.y*ml", Ecosystem.DOCKER, "compose"),
    ("compose.*.y*ml", Ecosystem.DOCKER, "compose"),
    ("docker-compose*.y*ml", Ecosystem.DOCKER, "compose"),
)

# A lockfile beside a manifest names the package manager actually in use.
LOCKFILE_PACKAGE_MANAGERS: tuple[tuple[Ecosystem, str, str], ...] = (
    (Ecosystem.PYTHON, "uv.lock", "uv"),
    (Ecosystem.PYTHON, "poetry.lock", "poetry"),
    (Ecosystem.PYTHON, "pdm.lock", "pdm"),
    (Ecosystem.PYTHON, "Pipfile.lock", "pipenv"),
    (Ecosystem.NODE, "pnpm-lock.yaml", "pnpm"),
    (Ecosystem.NODE, "yarn.lock", "yarn"),
    (Ecosystem.NODE, "bun.lock", "bun"),
    (Ecosystem.NODE, "bun.lockb", "bun"),
    (Ecosystem.NODE, "package-lock.json", "npm"),
    (Ecosystem.NODE, "npm-shrinkwrap.json", "npm"),
)

GITHUB_WORKFLOW_GLOBS = (".github/workflows/*.yml", ".github/workflows/*.yaml")

# Directories whose manifests describe something other than the repository's own components.
IGNORED_SEGMENT_GLOBS = (
    "node_modules",
    "vendor",
    "third_party",
    ".venv",
    "venv",
    "*fixture*",
    "testdata",
    "tests",
    "test",
    "__tests__",
    "*template*",
    "*skeleton*",
    "example",
    "examples",
)


@dataclass(frozen=True, slots=True)
class StackComponent:
    ecosystem: Ecosystem
    directory: str
    manifest: str
    package_manager: str | None
    # Directory of the ancestor lockfile this component shares (a workspace member); None
    # when the component has its own lockfile or none at all.
    workspace_root: str | None = None


def detect_stack(paths: Sequence[str]) -> tuple[StackComponent, ...]:
    """One component per (ecosystem, directory), sorted by directory then ecosystem."""
    found: dict[tuple[Ecosystem, str], StackComponent] = {}
    path_set = frozenset(paths)
    for path in sorted(paths):
        if _ignored(path):
            continue
        posix = PurePosixPath(path)
        directory = str(posix.parent) if str(posix.parent) else "."
        for pattern, ecosystem, default_manager in MANIFEST_RULES:
            if not fnmatch(posix.name, pattern) or (ecosystem, directory) in found:
                continue
            manager, lock_directory = _package_manager(
                ecosystem, directory, default_manager, path_set
            )
            found[(ecosystem, directory)] = StackComponent(
                ecosystem=ecosystem,
                directory=directory,
                manifest=path,
                package_manager=manager,
                workspace_root=lock_directory if lock_directory not in {None, directory} else None,
            )
    if any(
        PurePosixPath(path).full_match(glob) for path in paths for glob in GITHUB_WORKFLOW_GLOBS
    ):
        workflow = next(
            path
            for path in sorted(paths)
            if any(PurePosixPath(path).full_match(glob) for glob in GITHUB_WORKFLOW_GLOBS)
        )
        found[(Ecosystem.GITHUB_ACTIONS, ".")] = StackComponent(
            Ecosystem.GITHUB_ACTIONS, ".", workflow, None
        )
    return tuple(sorted(found.values(), key=lambda item: (item.directory, item.ecosystem.value)))


def _package_manager(
    ecosystem: Ecosystem, directory: str, default: str | None, paths: frozenset[str]
) -> tuple[str | None, str | None]:
    """The package manager and its lockfile's directory: the component's own, then ancestors'."""
    for candidate in _self_and_ancestors(directory):
        for lock_ecosystem, lockfile, manager in LOCKFILE_PACKAGE_MANAGERS:
            lock_path = lockfile if candidate == "." else f"{candidate}/{lockfile}"
            if lock_ecosystem is ecosystem and lock_path in paths:
                return manager, candidate
    return default, None


def _self_and_ancestors(directory: str) -> list[str]:
    if directory == ".":
        return ["."]
    parts = PurePosixPath(directory).parts
    return ["/".join(parts[:length]) for length in range(len(parts), 0, -1)] + ["."]


def _ignored(path: str) -> bool:
    return any(
        fnmatch(segment, glob)
        for segment in PurePosixPath(path).parts[:-1]
        for glob in IGNORED_SEGMENT_GLOBS
    )
