"""Loads and validates a rubric of readiness criteria from TOML."""

import re
import tomllib
from collections.abc import Mapping
from enum import StrEnum

from readiness.model import (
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


def _criterion(raw: TomlTable, index: int) -> Criterion:
    criterion_id = _text(raw, "id", f"criteria[{index}]")
    where = f"criterion {criterion_id!r}"
    level_number = raw.get("level")
    if not isinstance(level_number, int) or level_number not in {level.value for level in Level}:
        raise RubricError(f"{where}: level must be 1-5, got {level_number!r}")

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
        level=Level(level_number),
        scope=_enum(Scope, raw.get("scope"), where, "scope"),
        remediation=_text(raw, "remediation", where),
        fixers=_fixers(raw, where),
        fix_mode=_enum(FixMode, raw.get("fix_mode"), where, "fix_mode"),
        file_matches=file_matches,
        forbidden=forbidden,
        hosting_check=hosting_check,
        needs_judgement=needs_judgement,
        inherit_from_root=_flag(raw, "inherit_from_root", where),
    )


def _fixers(raw: TomlTable, where: str) -> tuple[FixerName, ...]:
    fixers = raw.get("fixers")
    if (
        not isinstance(fixers, list)
        or not fixers
        or not all(isinstance(name, str) and FIXER_NAME.match(name) for name in fixers)
    ):
        raise RubricError(
            f"{where}: fixers must be a non-empty list of fixer skill names (fix-...), "
            f"got {fixers!r}"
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
