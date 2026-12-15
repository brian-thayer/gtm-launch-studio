"""``config/freshness.yaml``: when a stale draft is minor, moderate or major (S37, ADR-0010).

The file is app configuration (invariant 7): the thresholds are the team's to tune, and nothing in code
depends on their values. A bad file stops the request that needed it with a message naming the file and the
field.
"""

from pathlib import Path

import yaml
from pydantic import ValidationError

from gtm_studio.domain.errors import InvalidInputError
from gtm_studio.domain.freshness import FreshnessRules


class FreshnessConfigError(InvalidInputError):
    """``freshness.yaml`` can't be used: missing, not valid YAML or the wrong shape. ``detail`` names the file
    and the field, and never holds more of the file than that."""


def load_freshness_rules(path: Path) -> FreshnessRules:
    """Read and validate ``path``. Raises ``FreshnessConfigError`` for every way it can be wrong (an unknown
    key and an unknown ``major_if`` cause included)."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise FreshnessConfigError(f"{path.name} not found at {path}") from None
    except OSError as exc:
        raise FreshnessConfigError(f"{path.name} can't be read ({type(exc).__name__})") from exc
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise FreshnessConfigError(f"{path.name} is not valid YAML") from exc
    try:
        return FreshnessRules.model_validate(raw if raw is not None else {})
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in error['loc']) or 'file'}: {error['msg']}"
            for error in exc.errors(include_input=False)[:5]
        )
        raise FreshnessConfigError(f"{path.name} is invalid: {problems}") from None
