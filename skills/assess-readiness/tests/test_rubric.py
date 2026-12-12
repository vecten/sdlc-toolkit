import re
from collections import Counter
from pathlib import Path

import pytest
from readiness.model import GitHubCheck, Level, Pillar, Scope
from readiness.rubric import RubricError, load_rubric

BUNDLED_CRITERIA = Path(__file__).resolve().parents[1] / "criteria.toml"

MINIMAL = """
version = "1"

[[criteria]]
id = "readme"
title = "README exists"
pillar = "documentation"
level = 1
scope = "repository"
remediation = "Add a README."
[[criteria.files]]
globs = ["README*"]
"""


def test_loads_a_minimal_rubric() -> None:
    rubric = load_rubric(MINIMAL)
    [readme] = rubric.criteria
    assert (readme.id, readme.pillar, readme.level, readme.scope) == (
        "readme",
        Pillar.DOCUMENTATION,
        Level.FUNCTIONAL,
        Scope.REPOSITORY,
    )
    assert readme.file_matches[0].globs == ("README*",)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (("level = 1", "level = 6"), "level"),
        (('pillar = "documentation"', 'pillar = "vibes"'), "pillar"),
        (('scope = "repository"', 'scope = "everywhere"'), "scope"),
        (('globs = ["README*"]', "globs = []"), "globs"),
        (('remediation = "Add a README."\n', ""), "remediation"),
    ],
)
def test_rejects_invalid_fields_naming_the_criterion(change: tuple[str, str], message: str) -> None:
    with pytest.raises(RubricError, match=rf"readme.*{message}"):
        load_rubric(MINIMAL.replace(*change))


def test_rejects_a_criterion_with_no_way_to_be_checked() -> None:
    text = MINIMAL.split("[[criteria.files]]", maxsplit=1)[0]
    with pytest.raises(RubricError, match="readme"):
        load_rubric(text)


def test_rejects_duplicate_ids() -> None:
    body = MINIMAL.split('version = "1"')[1]
    with pytest.raises(RubricError, match=r"duplicate.*readme"):
        load_rubric(MINIMAL + body)


def test_rejects_invalid_toml() -> None:
    with pytest.raises(RubricError, match="TOML"):
        load_rubric("version = ")


def test_judgement_only_criteria_are_allowed() -> None:
    text = MINIMAL.split("[[criteria.files]]", maxsplit=1)[0] + "needs_judgement = true\n"
    assert load_rubric(text).criteria[0].needs_judgement


def test_bundled_rubric_loads() -> None:
    rubric = load_rubric(BUNDLED_CRITERIA.read_text(encoding="utf-8"))
    assert len(rubric.criteria) >= 40


def test_bundled_rubric_covers_every_level_and_pillar() -> None:
    rubric = load_rubric(BUNDLED_CRITERIA.read_text(encoding="utf-8"))
    assert {criterion.level for criterion in rubric.criteria} == set(Level)
    assert {criterion.pillar for criterion in rubric.criteria} == set(Pillar)


def test_bundled_rubric_uses_every_github_check() -> None:
    rubric = load_rubric(BUNDLED_CRITERIA.read_text(encoding="utf-8"))
    used = Counter(criterion.github_check for criterion in rubric.criteria)
    assert set(GitHubCheck) <= set(used)


# git grep reads ERE and the in-memory fake reads Python regex: only their common subset is safe.
NON_PORTABLE_REGEX = re.compile(r"\\[dDsSwWbB]|\[\[:|\(\?|\\[<>]")


def test_bundled_patterns_compile_and_use_only_portable_syntax() -> None:
    rubric = load_rubric(BUNDLED_CRITERIA.read_text(encoding="utf-8"))
    for criterion in rubric.criteria:
        for file_match in criterion.file_matches:
            if file_match.contains is None:
                continue
            re.compile(file_match.contains)
            assert not NON_PORTABLE_REGEX.search(file_match.contains), (
                criterion.id,
                file_match.contains,
            )


def test_loads_exclude_globs() -> None:
    text = MINIMAL.replace('globs = ["README*"]', 'globs = ["README*"]\nexclude = ["docs/**"]')
    assert load_rubric(text).criteria[0].file_matches[0].exclude == ("docs/**",)


def test_rejects_an_empty_exclude_glob() -> None:
    text = MINIMAL.replace('globs = ["README*"]', 'globs = ["README*"]\nexclude = [""]')
    with pytest.raises(RubricError, match="exclude"):
        load_rubric(text)
