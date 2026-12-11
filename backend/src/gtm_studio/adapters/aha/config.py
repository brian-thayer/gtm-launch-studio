"""``config/aha_columns.yaml``: which Aha! export headers an alias tags with a catalog context key (S17).

The file is app configuration, so it holds no company or product names, and an alias only *tags* a fact: the
fact is kept whatever the file says. Whether each ``context_key`` exists in the loaded catalog is checked
later, by ``AhaImportService`` (the catalog can change without this file changing).
"""

import re
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from gtm_studio.domain.aha import AhaColumnsConfig, Concept, RowField, normalise_header
from gtm_studio.domain.errors import InvalidInputError


class AhaColumnsError(InvalidInputError):
    """``aha_columns.yaml`` can't be used: missing, not valid YAML or the wrong shape. ``detail`` names the
    file and the field, and never holds more of the file than that."""


class _ConceptFile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    context_key: str = Field(min_length=1)
    aliases: list[str] = Field(min_length=1)


class _RowFieldFile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    aliases: list[str] = Field(min_length=1)
    required: bool = False

    @field_validator("aliases")
    @classmethod
    def _clean_aliases(cls, aliases: list[str]) -> list[str]:
        """Blank aliases are a mistake. A header written twice (``Solution ID`` and ``Solution id``: matching
        ignores case and punctuation) keeps its first place, because the order is the precedence."""
        kept: list[str] = []
        seen: set[str] = set()
        for alias in aliases:
            key = normalise_header(alias)
            if not key:
                raise ValueError("an alias is empty")
            if key not in seen:
                seen.add(key)
                kept.append(alias.strip())
        return kept


class _RowFields(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    solution_id: _RowFieldFile | None = None
    solution_reference: _RowFieldFile | None = None
    launch_name: _RowFieldFile | None = None

    @model_validator(mode="after")
    def _one_field_per_header(self) -> "_RowFields":
        """One header can't be two fields: the same column would be an ID and a launch name."""
        owner: dict[str, str] = {}
        for name in ("solution_id", "solution_reference", "launch_name"):
            field: _RowFieldFile | None = getattr(self, name)
            for alias in field.aliases if field else ():
                key = normalise_header(alias)
                if owner.setdefault(key, name) != name:
                    raise ValueError(f"{alias!r} is listed under both {owner[key]} and {name}")
        if (self.solution_id is None) != (self.solution_reference is None):
            raise ValueError("solution_id and solution_reference go together: name both or neither")
        return self


class _ColumnsFile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    row_fields: _RowFields = _RowFields()
    row_name: list[str] = []
    record_prefixes: list[str] = []
    tier_context_key: str | None = None
    concepts: list[_ConceptFile] = []
    ignore_columns: list[str] = []

    @field_validator("ignore_columns")
    @classmethod
    def _valid_regexes(cls, patterns: list[str]) -> list[str]:
        for pattern in patterns:
            try:
                re.compile(pattern)
            except re.error:
                raise ValueError(f"{pattern!r} is not a valid regular expression") from None
        return patterns


def load_aha_columns(path: Path) -> AhaColumnsConfig:
    """Read and validate ``path``. Raises ``AhaColumnsError`` for every way it can be wrong."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise AhaColumnsError(f"{path.name} not found at {path}") from None
    except OSError as exc:
        raise AhaColumnsError(f"{path.name} can't be read ({type(exc).__name__})") from exc
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise AhaColumnsError(f"{path.name} is not valid YAML") from exc
    try:
        parsed = _ColumnsFile.model_validate(raw if raw is not None else {})
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in error['loc']) or 'file'}: {error['msg']}"
            for error in exc.errors(include_input=False)[:5]
        )
        raise AhaColumnsError(f"{path.name} is invalid: {problems}") from None
    return AhaColumnsConfig(
        row_name_aliases=tuple(parsed.row_name),
        concepts=tuple(Concept(c.context_key, tuple(c.aliases)) for c in parsed.concepts),
        ignore_patterns=tuple(parsed.ignore_columns),
        record_prefixes=tuple(parsed.record_prefixes),
        tier_context_key=parsed.tier_context_key,
        solution_id=_row_field(parsed.row_fields.solution_id),
        solution_reference=_row_field(parsed.row_fields.solution_reference),
        launch_name=_row_field(parsed.row_fields.launch_name),
    )


def _row_field(field: _RowFieldFile | None) -> RowField | None:
    return None if field is None else RowField(tuple(field.aliases), field.required)
