"""``config/launch_naming.yaml``: the launch-name pattern, its example, the values that are not launches and
the near-match ratio (S16b, ADR-0010).

The file is app configuration, so the names in it are examples to confirm, not catalog taxonomy, and nothing
in code depends on them. A name that breaks the pattern only earns a warning.
"""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from gtm_studio.domain.errors import InvalidInputError
from gtm_studio.domain.launch_naming import NamingRules


class LaunchNamingError(InvalidInputError):
    """``launch_naming.yaml`` can't be used: missing, not valid YAML or the wrong shape. ``detail`` names the
    file and the field, and never holds more of the file than that."""


class _NamingFile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    pattern: str = Field(min_length=1)
    example: str = Field(min_length=1)
    non_launch_values: list[str] = []
    near_match_ratio: float = Field(default=0.85, ge=0, le=1)


def load_launch_naming(path: Path) -> NamingRules:
    """Read and validate ``path``. Raises ``LaunchNamingError`` for every way it can be wrong."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise LaunchNamingError(f"{path.name} not found at {path}") from None
    except OSError as exc:
        raise LaunchNamingError(f"{path.name} can't be read ({type(exc).__name__})") from exc
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise LaunchNamingError(f"{path.name} is not valid YAML") from exc
    try:
        parsed = _NamingFile.model_validate(raw if raw is not None else {})
        return NamingRules(
            pattern=parsed.pattern,
            example=parsed.example,
            non_launch_values=tuple(parsed.non_launch_values),
            near_match_ratio=parsed.near_match_ratio,
        )
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in error['loc']) or 'file'}: {error['msg']}"
            for error in exc.errors(include_input=False)[:5]
        )
        raise LaunchNamingError(f"{path.name} is invalid: {problems}") from None
    except ValueError as exc:  # NamingRules refused the pattern
        raise LaunchNamingError(f"{path.name} is invalid: {exc}") from None
