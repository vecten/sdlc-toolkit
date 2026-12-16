# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Materialise a skill-eval fixture (JSON map of path to content) as a committed git repo.

Usage: eval_fixture.py <fixture.json> <target-dir>
Exit codes: 0 created, 2 invalid fixture or target exists, 3 git failed.
"""

import json
import logging
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

GIT_TIMEOUT_SECONDS = 30
logger = logging.getLogger("eval_fixture")

FIXTURE_AUTHOR = ("-c", "user.name=eval-fixture", "-c", "user.email=eval-fixture@example.invalid")


class FixtureError(ValueError):
    """The fixture or its target is unusable; the message names what and why."""


@dataclass(frozen=True, slots=True)
class Fixture:
    description: str
    files: Mapping[str, str]


def load_fixture(text: str) -> Fixture:
    try:
        document = json.loads(text)
    except json.JSONDecodeError as error:
        raise FixtureError(f"fixture is not valid JSON: {error}") from error
    if not isinstance(document, dict) or not isinstance(document.get("description"), str):
        raise FixtureError("fixture needs a string 'description'")
    files = document.get("files")
    if not isinstance(files, dict) or not files:
        raise FixtureError("fixture needs a non-empty 'files' object")
    for path, content in files.items():
        posix = PurePosixPath(path)
        if posix.is_absolute() or ".." in posix.parts:
            raise FixtureError(f"fixture path must stay inside the repo, got {path!r}")
        if not isinstance(content, str):
            raise FixtureError(f"fixture content for {path!r} must be a string")
    return Fixture(description=document["description"], files=files)


def materialize(fixture: Fixture, target: Path) -> None:
    """Writes the files into a new directory and commits them on `main`."""
    if target.exists():
        raise FixtureError(f"target {target} exists; choose a new directory")
    for path, content in fixture.files.items():
        destination = target / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")
    _git(target, "init", "-q", "-b", "main")
    _git(target, "add", "-A")
    _git(target, *FIXTURE_AUTHOR, "commit", "-q", "-m", f"fixture: {fixture.description}")


def _git(repo: Path, *args: str) -> None:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        timeout=GIT_TIMEOUT_SECONDS,
        check=False,
    )
    if result.returncode != 0:
        raise subprocess.CalledProcessError(result.returncode, args, result.stdout, result.stderr)


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if len(argv) != 2:
        logger.error("usage: eval_fixture.py <fixture.json> <target-dir>")
        return 2
    try:
        materialize(load_fixture(Path(argv[0]).read_text(encoding="utf-8")), Path(argv[1]))
    except (FixtureError, OSError) as error:
        logger.error("invalid fixture or target: %s", error)
        return 2
    except subprocess.CalledProcessError as error:
        logger.error("git %s failed: %s", " ".join(error.cmd), error.stderr.strip())
        return 3
    logger.info("created fixture repository at %s", argv[1])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
