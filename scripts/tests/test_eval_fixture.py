import json
import subprocess
from pathlib import Path

import pytest
from eval_fixture import FixtureError, load_fixture, materialize

FIXTURES = Path(__file__).resolve().parents[2] / "evals" / "fixtures"


def test_materializes_a_committed_repository(tmp_path: Path) -> None:
    fixture = load_fixture(json.dumps({"description": "x", "files": {"a/b.txt": "hi\n"}}))
    materialize(fixture, tmp_path / "repo")
    assert (tmp_path / "repo" / "a" / "b.txt").read_text() == "hi\n"
    status = subprocess.run(
        ["git", "-C", str(tmp_path / "repo"), "status", "--porcelain"],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert status.stdout == ""
    branch = subprocess.run(
        ["git", "-C", str(tmp_path / "repo"), "branch", "--show-current"],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert branch.stdout.strip() == "main"


def test_refuses_an_existing_target(tmp_path: Path) -> None:
    fixture = load_fixture(json.dumps({"description": "x", "files": {"a.txt": ""}}))
    (tmp_path / "repo").mkdir()
    with pytest.raises(FixtureError, match="exists"):
        materialize(fixture, tmp_path / "repo")


@pytest.mark.parametrize(
    "document",
    [
        {"files": {"a": "x"}},
        {"description": "x", "files": {}},
        {"description": "x", "files": {"../a": "x"}},
        {"description": "x", "files": {"/abs": "x"}},
        {"description": "x", "files": {"a": 1}},
    ],
)
def test_rejects_malformed_fixtures(document: dict) -> None:
    with pytest.raises(FixtureError):
        load_fixture(json.dumps(document))


def test_every_bundled_fixture_loads() -> None:
    paths = sorted(FIXTURES.glob("*.json"))
    assert paths
    for path in paths:
        load_fixture(path.read_text(encoding="utf-8"))
