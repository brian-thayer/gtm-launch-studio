"""``config/demo_launch.yaml``: who plays which part in the seeded team launch, and which tier each solution
gets (S46a). App configuration, so the names in it are demo values and nothing in code depends on them."""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from gtm_studio.domain.demo import DemoStory
from gtm_studio.domain.errors import InvalidInputError


class DemoStoryError(InvalidInputError):
    """``demo_launch.yaml`` can't be used: missing, not valid YAML or the wrong shape. ``detail`` names the
    file and the field, and never holds more of the file than that."""


class _StoryFile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    importer: str = Field(min_length=1)
    members: list[str] = []
    tiers: dict[str, int] = {}


def load_demo_story(path: Path) -> DemoStory:
    """Read and validate ``path``. Raises ``DemoStoryError`` for every way it can be wrong."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise DemoStoryError(f"{path.name} not found at {path}") from None
    except OSError as exc:
        raise DemoStoryError(f"{path.name} can't be read ({type(exc).__name__})") from exc
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise DemoStoryError(f"{path.name} is not valid YAML") from exc
    try:
        parsed = _StoryFile.model_validate(raw if raw is not None else {})
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in error['loc']) or 'file'}: {error['msg']}"
            for error in exc.errors(include_input=False)[:5]
        )
        raise DemoStoryError(f"{path.name} is invalid: {problems}") from None
    if any(rank < 1 for rank in parsed.tiers.values()):
        raise DemoStoryError(f"{path.name} is invalid: tiers: a rank starts at 1")
    return DemoStory(
        importer_email=parsed.importer,
        member_emails=tuple(parsed.members),
        tier_ranks=dict(parsed.tiers),
    )
