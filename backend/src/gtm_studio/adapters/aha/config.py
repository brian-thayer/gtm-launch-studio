"""``config/aha_columns.yaml``: which Aha! export headers an alias tags with a catalog context key (S17).

The file is app configuration, so it holds no company or product names, and an alias only *tags* a fact: the
fact is kept whatever the file says. Whether each ``context_key`` exists in the loaded catalog is checked
later, by ``AhaImportService`` (the catalog can change without this file changing).
"""

import re
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from gtm_studio.domain.aha import AhaColumnsConfig, Concept
from gtm_studio.domain.errors import InvalidInputError


class AhaColumnsError(InvalidInputError):
    """``aha_columns.yaml`` can't be used: missing, not valid YAML or the wrong shape. ``detail`` names the
    file and the field, and never holds more of the file than that."""


class _ConceptFile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    context_key: str = Field(min_length=1)
    aliases: list[str] = Field(min_length=1)


class _ColumnsFile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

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
    )
