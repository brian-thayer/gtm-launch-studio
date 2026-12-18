"""Implementations of the ``LLMClient`` port (``services/ports.py``): ``MockLLM`` and ``BedrockLLM``."""

from gtm_studio.adapters.llm.mock import MockLLM
from gtm_studio.adapters.llm.routes import ModelRoutes
from gtm_studio.domain.llm import LLMProviderError, public_model_label
from gtm_studio.domain.workers import WorkerProvider
from gtm_studio.services.ports import LLMClient
from gtm_studio.settings import Settings

__all__ = ["BEDROCK_DISABLED", "WRITER_ROUTE", "MockLLM", "build_llm_client", "describe_client"]

BEDROCK_DISABLED = "Bedrock is disabled; set GTM_ALLOW_BEDROCK=1"
# The route that drafts every asset (``config/models.yaml``): the model a status line names.
WRITER_ROUTE = "writer"


def build_llm_client(settings: Settings) -> LLMClient:
    """The client ``settings.llm_provider`` names.

    ``bedrock`` needs ``settings.allow_bedrock`` (invariant 8: no Bedrock call without the user's say-so),
    and reads ``models.yaml`` now, so a bad route file fails here, but it makes no AWS client and needs no
    credentials until its first call. The Bedrock module is imported only on this path, so the default
    ``mock`` provider never loads the Anthropic or AWS SDKs.
    """
    if settings.llm_provider == "mock":
        return MockLLM()
    if not settings.allow_bedrock:
        raise LLMProviderError(BEDROCK_DISABLED)
    from gtm_studio.adapters.llm.bedrock import BedrockLLM
    from gtm_studio.adapters.llm.routes import load_model_routes

    return BedrockLLM(load_model_routes(settings.models_file), settings)


def describe_client(client: LLMClient, routes: ModelRoutes) -> tuple[WorkerProvider, str | None]:
    """What a worker built on ``client`` reports (S46e): ``mock``, or ``bedrock`` with the writer route's
    model (an account ID in an ARN masked; None when the routes file has no writer route). **Anything that
    does not say it is the mock counts as real**: a status line must never understate that a call costs
    money."""
    if getattr(client, "provider", None) == "mock":
        return "mock", None
    route = routes.routes.get(WRITER_ROUTE)
    return "bedrock", public_model_label(route.model) if route else None
