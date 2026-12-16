"""Loads and validates a rubric of readiness criteria from TOML."""

import re
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import replace
from enum import StrEnum

from readiness.model import (
    BASE_ORIGIN,
    HOSTING_CHECK_PARAMETERS,
    Criterion,
    CriterionId,
    FileMatch,
    FixerName,
    FixMode,
    HostingCheck,
    Level,
    Pillar,
    Rubric,
    Scope,
)

type TomlTable = Mapping[str, object]

FIXER_NAME = re.compile(r"^fix-[a-z0-9]+(-[a-z0-9]+)*$")
# A consumer's own skills need not follow the fix-* naming of the bundled fixers.
# A repository's own extension, read at the assessed ref like every other file.
REPOSITORY_EXTENSION_PATH = ".readiness/criteria.toml"
SKILL_NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
# Fields an [[override]] may change; matching, scope and identity stay as the criterion defines.
OVERRIDABLE = frozenset(
    {"title", "level", "remediation", "fixers", "fix_mode", "hosting_params", "informational"}
)


class RubricError(ValueError):
    """The rubric file is malformed; the message names the criterion and field."""


def load_rubric(text: str) -> Rubric:
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise RubricError(f"rubric is not valid TOML: {error}") from error

    version = document.get("version")
    if not isinstance(version, str) or not version:
        raise RubricError(f"rubric needs a string 'version', got {version!r}")
    raw_criteria = document.get("criteria")
    if not isinstance(raw_criteria, list) or not raw_criteria:
        raise RubricError("rubric needs at least one [[criteria]] table")

    criteria: list[Criterion] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_criteria):
        if not isinstance(raw, dict):
            raise RubricError(f"criteria[{index}] must be a table, got {raw!r}")
        criterion = _criterion(raw, index)
        if criterion.id in seen:
            raise RubricError(f"duplicate criterion id {criterion.id!r}")
        seen.add(criterion.id)
        criteria.append(criterion)
    return Rubric(version=version, criteria=tuple(criteria))


def extend_rubric(base: Rubric, text: str) -> Rubric:
    """Applies a consumer's extension: [[criteria]] to add, [[override]] and [[disable]]."""
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise RubricError(f"extension is not valid TOML: {error}") from error
    version = document.get("version")
    if not isinstance(version, str) or not version.strip():
        raise RubricError(f"extension needs a string 'version', got {version!r}")
    where = f"extension {version!r}"
    by_id: dict[str, Criterion] = {criterion.id: criterion for criterion in base.criteria}

    for index, raw in enumerate(_tables(document, "criteria", where)):
        criterion = _criterion(raw, index, origin=version, base_rubric=False)
        if criterion.id in by_id:
            raise RubricError(
                f"{where}: criterion {criterion.id!r} exists; change it with [[override]]"
            )
        by_id[criterion.id] = criterion

    for raw in _tables(document, "override", where):
        criterion_id = _text(raw, "id", f"{where} [[override]]")
        current = by_id.get(criterion_id)
        if current is None:
            raise RubricError(f"{where}: [[override]] names unknown criterion {criterion_id!r}")
        by_id[criterion_id] = _override(current, raw, version)

    for raw in _tables(document, "disable", where):
        criterion_id = _text(raw, "id", f"{where} [[disable]]")
        _text(raw, "reason", f"{where} [[disable]] {criterion_id!r}")
        if by_id.pop(criterion_id, None) is None:
            raise RubricError(f"{where}: [[disable]] names unknown criterion {criterion_id!r}")

    return Rubric(version=f"{base.version}+{version}", criteria=tuple(by_id.values()))


def rubric_with_extensions(base: Rubric, extension_texts: Sequence[str]) -> Rubric:
    """The base rubric with each extension applied in turn."""
    rubric = base
    for text in extension_texts:
        rubric = extend_rubric(rubric, text)
    return rubric


def _override(current: Criterion, raw: TomlTable, version: str) -> Criterion:
    where = f"[[override]] {current.id!r} in {version!r}"
    unknown = sorted(set(raw) - OVERRIDABLE - {"id"})
    if unknown:
        raise RubricError(f"{where}: cannot change {unknown}; allowed: {sorted(OVERRIDABLE)}")
    changed = current
    if "title" in raw:
        changed = replace(changed, title=_text(raw, "title", where))
    if "remediation" in raw:
        changed = replace(changed, remediation=_text(raw, "remediation", where))
    if "level" in raw:
        changed = replace(changed, level=_level(raw, where))
    if "fixers" in raw:
        changed = replace(changed, fixers=_fixers(raw, where, base_rubric=False))
    if "fix_mode" in raw:
        changed = replace(changed, fix_mode=_enum(FixMode, raw.get("fix_mode"), where, "fix_mode"))
    if "informational" in raw:
        changed = replace(changed, informational=_flag(raw, "informational", where))
    if "hosting_params" in raw:
        params = _hosting_params(raw, current.hosting_check, where)
        changed = replace(changed, hosting_params={**current.hosting_params, **params})
    return replace(changed, origin=f"{current.origin}, overridden by {version}")


def _level(raw: TomlTable, where: str) -> Level:
    level_number = raw.get("level")
    if not isinstance(level_number, int) or level_number not in {level.value for level in Level}:
        raise RubricError(f"{where}: level must be 1-5, got {level_number!r}")
    return Level(level_number)


def _hosting_params(raw: TomlTable, check: HostingCheck | None, where: str) -> dict[str, float]:
    params = raw.get("hosting_params", {})
    if not isinstance(params, dict):
        raise RubricError(f"{where}: hosting_params must be a table, got {params!r}")
    if params and check is None:
        raise RubricError(f"{where}: hosting_params needs a hosting check")
    if check is None:
        return {}
    allowed = HOSTING_CHECK_PARAMETERS[check]
    parsed: dict[str, float] = {}
    for key, value in params.items():
        if key not in allowed:
            raise RubricError(
                f"{where}: hosting_params {key!r} is not a parameter of {check.value}; "
                f"allowed: {sorted(allowed)}"
            )
        if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
            raise RubricError(f"{where}: hosting_params {key!r} must be a positive number")
        parsed[key] = float(value)
    return parsed


def _criterion(
    raw: TomlTable, index: int, *, origin: str = BASE_ORIGIN, base_rubric: bool = True
) -> Criterion:
    criterion_id = _text(raw, "id", f"criteria[{index}]")
    where = f"criterion {criterion_id!r}"
    level = _level(raw, where)

    file_matches = tuple(_file_match(entry, where) for entry in _tables(raw, "files", where))
    forbidden = tuple(_file_match(entry, where) for entry in _tables(raw, "forbid", where))
    if any(match.contains is None for match in forbidden):
        raise RubricError(f"{where}: every [[criteria.forbid]] needs a contains pattern")
    hosting_name = raw.get("hosting")
    hosting_check = (
        None if hosting_name is None else _enum(HostingCheck, hosting_name, where, "hosting")
    )
    needs_judgement = _flag(raw, "needs_judgement", where)
    if not file_matches and hosting_check is None and not needs_judgement:
        raise RubricError(f"{where}: needs [[criteria.files]], hosting or needs_judgement = true")

    return Criterion(
        id=CriterionId(criterion_id),
        title=_text(raw, "title", where),
        pillar=_enum(Pillar, raw.get("pillar"), where, "pillar"),
        level=level,
        scope=_enum(Scope, raw.get("scope"), where, "scope"),
        remediation=_text(raw, "remediation", where),
        fixers=_fixers(raw, where, base_rubric=base_rubric),
        fix_mode=_enum(FixMode, raw.get("fix_mode"), where, "fix_mode"),
        file_matches=file_matches,
        forbidden=forbidden,
        hosting_check=hosting_check,
        hosting_params=_hosting_params(raw, hosting_check, where),
        needs_judgement=needs_judgement,
        inherit_from_root=_flag(raw, "inherit_from_root", where),
        informational=_flag(raw, "informational", where),
        origin=origin,
    )


def _fixers(raw: TomlTable, where: str, *, base_rubric: bool = True) -> tuple[FixerName, ...]:
    """Bundled criteria name at least one fix-* skill; an extension may name any skill or none."""
    fixers = raw.get("fixers", None if base_rubric else [])
    pattern = FIXER_NAME if base_rubric else SKILL_NAME
    if (
        not isinstance(fixers, list)
        or (base_rubric and not fixers)
        or not all(isinstance(name, str) and pattern.match(name) for name in fixers)
    ):
        raise RubricError(
            f"{where}: fixers must be a list of skill names"
            + (" (non-empty, fix-...)" if base_rubric else "")
            + f", got {fixers!r}"
        )
    return tuple(FixerName(name) for name in fixers)


def _file_match(raw: TomlTable, where: str) -> FileMatch:
    globs = raw.get("globs")
    if (
        not isinstance(globs, list)
        or not globs
        or not all(isinstance(glob, str) and glob for glob in globs)
    ):
        raise RubricError(
            f"{where}: files.globs must be a non-empty list of strings, got {globs!r}"
        )
    contains = raw.get("contains")
    if contains is not None and (not isinstance(contains, str) or not contains):
        raise RubricError(f"{where}: files.contains must be a non-empty string, got {contains!r}")
    exclude = raw.get("exclude", [])
    if not isinstance(exclude, list) or not all(isinstance(glob, str) and glob for glob in exclude):
        raise RubricError(
            f"{where}: files.exclude must be a list of non-empty strings, got {exclude!r}"
        )
    return FileMatch(
        globs=tuple(globs),
        contains=contains,
        ignore_case=_flag(raw, "ignore_case", where),
        exclude=tuple(exclude),
    )


def _tables(raw: TomlTable, key: str, where: str) -> list[TomlTable]:
    value = raw.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise RubricError(f"{where}: {key} must be an array of tables, got {value!r}")
    return value


def _text(raw: TomlTable, key: str, where: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise RubricError(f"{where}: {key} must be a non-empty string, got {value!r}")
    return value


def _flag(raw: TomlTable, key: str, where: str) -> bool:
    value = raw.get(key, False)
    if not isinstance(value, bool):
        raise RubricError(f"{where}: {key} must be true or false, got {value!r}")
    return value


def _enum[EnumType: StrEnum](
    enum_type: type[EnumType], value: object, where: str, field: str
) -> EnumType:
    allowed = [member.value for member in enum_type]
    if not isinstance(value, str) or value not in allowed:
        raise RubricError(f"{where}: {field} must be one of {allowed}, got {value!r}")
    return enum_type(value)
