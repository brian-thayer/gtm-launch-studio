"""``config/models.yaml``: which model answers each route (S29).

A route is a name a service asks for (``GenerationRequest.route``) mapped to a Bedrock model ID or an
inference-profile ARN and a hard ``max_tokens`` ceiling. The file is app configuration, so it holds no GTM
taxonomy, and no credentials either (those come from the AWS chain).
"""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from gtm_studio.domain.errors import InvalidInputError


class ModelRoutesError(InvalidInputError):
    """``models.yaml`` can't be used: missing, not valid YAML, wrong shape, or it lacks a route that was asked
    for. ``detail`` names the file and the field, and never holds more of the file than that."""


class ModelRoute(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # A model ID ("anthropic.claude-...") or an inference-profile ARN: kept as one opaque string.
    model: str = Field(min_length=1)
    max_tokens: int = Field(gt=0)

    @field_validator("model")
    @classmethod
    def _no_blank_model(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("model must not be blank")
        return value


class ModelRoutes(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    client: Literal["mantle", "legacy"] = "mantle"
    region: str | None = None
    routes: dict[str, ModelRoute]

    def require(self, name: str) -> ModelRoute:
        """The route called ``name``. A service that needs one (the writer) calls this when it is built, so a
        missing route stops start-up instead of the first request."""
        route = self.routes.get(name)
        if route is None:
            known = ", ".join(sorted(self.routes)) or "none"
            raise ModelRoutesError(f"models.yaml has no route {name!r} (it has: {known})")
        return route


def load_model_routes(path: Path) -> ModelRoutes:
    """Read and validate ``path``. Raises ``ModelRoutesError`` for every way it can be wrong."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ModelRoutesError(f"{path.name} not found at {path}") from None
    except OSError as exc:
        raise ModelRoutesError(f"{path.name} can't be read ({type(exc).__name__})") from exc
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ModelRoutesError(f"{path.name} is not valid YAML") from exc
    try:
        return ModelRoutes.model_validate(raw)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in error['loc']) or 'file'}: {error['msg']}"
            for error in exc.errors(include_input=False)[:5]
        )
        raise ModelRoutesError(f"{path.name} is invalid: {problems}") from None
