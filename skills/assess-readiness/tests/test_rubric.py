import re
from collections import Counter
from pathlib import Path

import pytest
from readiness.model import FixMode, HostingCheck, Level, Pillar, Scope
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
fixers = ["fix-agent-docs"]
fix_mode = "interactive"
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
        (('fixers = ["fix-agent-docs"]\n', ""), "fixers"),
        (('fixers = ["fix-agent-docs"]', 'fixers = ["Docs"]'), "fixers"),
        (('fix_mode = "interactive"', 'fix_mode = "magic"'), "fix_mode"),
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


def test_bundled_rubric_uses_every_hosting_check() -> None:
    rubric = load_rubric(BUNDLED_CRITERIA.read_text(encoding="utf-8"))
    used = Counter(criterion.hosting_check for criterion in rubric.criteria)
    assert set(HostingCheck) <= set(used)


# git grep reads ERE and the in-memory fake reads Python regex: only their common subset is safe.
NON_PORTABLE_REGEX = re.compile(r"\\[dDsSwWbB]|\[\[:|\(\?|\\[<>]")


def test_bundled_patterns_compile_and_use_only_portable_syntax() -> None:
    rubric = load_rubric(BUNDLED_CRITERIA.read_text(encoding="utf-8"))
    for criterion in rubric.criteria:
        for file_match in (*criterion.file_matches, *criterion.forbidden):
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


SKILLS_DIR = BUNDLED_CRITERIA.parents[1]
ROUTER_SKILL = "fix-readiness"


def test_minimal_rubric_reads_fixers_and_mode() -> None:
    [readme] = load_rubric(MINIMAL).criteria
    assert readme.fixers == ("fix-agent-docs",)
    assert readme.fix_mode is FixMode.INTERACTIVE


def test_every_bundled_criterion_names_fixers_that_exist_as_skills() -> None:
    rubric = load_rubric(BUNDLED_CRITERIA.read_text(encoding="utf-8"))
    for criterion in rubric.criteria:
        assert criterion.fixers, criterion.id
        for fixer in criterion.fixers:
            assert (SKILLS_DIR / fixer / "SKILL.md").is_file(), (criterion.id, fixer)


def test_every_fixer_skill_fixes_at_least_one_criterion() -> None:
    rubric = load_rubric(BUNDLED_CRITERIA.read_text(encoding="utf-8"))
    referenced = {fixer for criterion in rubric.criteria for fixer in criterion.fixers}
    fixer_skills = {
        path.parent.name
        for path in SKILLS_DIR.glob("fix-*/SKILL.md")
        if path.parent.name != ROUTER_SKILL
    }
    assert fixer_skills == referenced


def test_every_fixer_skill_lists_each_criterion_it_fixes() -> None:
    rubric = load_rubric(BUNDLED_CRITERIA.read_text(encoding="utf-8"))
    for criterion in rubric.criteria:
        for fixer in criterion.fixers:
            skill_text = (SKILLS_DIR / fixer / "SKILL.md").read_text(encoding="utf-8")
            assert f"`{criterion.id}`" in skill_text, (fixer, criterion.id)


def test_fixer_skill_tables_state_the_rubric_fix_mode() -> None:
    rubric = load_rubric(BUNDLED_CRITERIA.read_text(encoding="utf-8"))
    for criterion in rubric.criteria:
        for fixer in criterion.fixers:
            skill_text = (SKILLS_DIR / fixer / "SKILL.md").read_text(encoding="utf-8")
            row = f"| `{criterion.id}` | {criterion.fix_mode.value} |"
            assert row in skill_text, (fixer, row)


def test_loads_forbidden_matches() -> None:
    text = MINIMAL + '[[criteria.forbid]]\nglobs = ["README*"]\ncontains = "TODO"\n'
    [forbidden] = load_rubric(text).criteria[0].forbidden
    assert (forbidden.globs, forbidden.contains) == (("README*",), "TODO")


def test_a_forbidden_match_needs_a_pattern() -> None:
    text = MINIMAL + '[[criteria.forbid]]\nglobs = ["README*"]\n'
    with pytest.raises(RubricError, match="forbid"):
        load_rubric(text)


CI_CONFIGURATION_GLOBS = {
    ".github/workflows/*.yml",
    ".gitlab-ci.yml",
    ".gitea/workflows/*.yml",
    ".forgejo/workflows/*.yml",
    "bitbucket-pipelines.yml",
    "azure-pipelines.yml",
    ".woodpecker.yml",
    ".circleci/config.yml",
    "Jenkinsfile",
}


def test_criteria_reading_ci_configuration_read_every_ci_system() -> None:
    rubric = load_rubric(BUNDLED_CRITERIA.read_text(encoding="utf-8"))
    for criterion in rubric.criteria:
        for file_match in (*criterion.file_matches, *criterion.forbidden):
            if any(glob.startswith(".github/workflows") for glob in file_match.globs):
                assert set(file_match.globs) >= CI_CONFIGURATION_GLOBS, (
                    criterion.id,
                    sorted(CI_CONFIGURATION_GLOBS - set(file_match.globs)),
                )


def test_fixer_skills_name_more_than_one_hosting_platform() -> None:
    for skill in sorted(SKILLS_DIR.glob("fix-*/SKILL.md")):
        text = skill.read_text(encoding="utf-8")
        if "GitHub" in text or "`gh " in text:
            assert "GitLab" in text, skill.parent.name
