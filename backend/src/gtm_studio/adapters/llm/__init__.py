"""Implementations of the ``LLMClient`` port (``services/ports.py``): ``mock`` now, ``bedrock`` in S29."""

from gtm_studio.adapters.llm.mock import MockLLM
from gtm_studio.services.ports import LLMClient
from gtm_studio.settings import Settings


def build_llm_client(settings: Settings) -> LLMClient:
    """The client ``settings.llm_provider`` names. ``bedrock`` arrives in S29, which also makes it require
    ``settings.allow_bedrock`` (invariant 8: no Bedrock call without the user's say-so)."""
    if settings.llm_provider == "mock":
        return MockLLM()
    raise NotImplementedError("S29: the Bedrock adapter does not exist yet")
