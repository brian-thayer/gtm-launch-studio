"""The values that cross the LLM port (``services/ports.py`` ``LLMClient``). Pure: no SDK, no IO.

A service builds a ``GenerationRequest``, a client (``adapters/llm``) answers with an ``LLMResult`` or raises
one of the typed errors below, and ``LlmService`` records what the call cost in ``llm_calls``. Nothing here
knows which provider answered (ADR-0007, invariant 1: code decides, the model only drafts).
"""

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from gtm_studio.domain.audit import canonical_hash

# A reference to a fact inside prompt text: ``F:`` and the keypath (``F:note.3``, ``F:aha.target_ga_date``,
# ``F:doc.2.pricing_overview``). Segments are joined by dots, so a full stop that ends a sentence is not
# part of the ID. S31 renders facts with this shape and ``MockLLM`` reads it back; the writer's ``fact_ids``
# are the same strings (invariant 5).
FACT_ID_PATTERN = re.compile(r"(?<![\w:])F:[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*")

Effort = Literal["low", "medium", "high"]
LlmCallStatus = Literal["ok", "refusal", "truncated", "error"]

# The model name ``MockLLM`` reports. It is what ``llm_calls.model`` holds for a placeholder draft, so a
# reader can tell a mock draft from a real one (``written_by``).
MOCK_MODEL = "mock"
_ACCOUNT_ID = re.compile(r"(?<=:)\d{12}(?=:)")  # the account part of an ARN


def public_model_label(model: str | None) -> str | None:
    """A model as a screen, a manifest or a status line may show it. A route that names an inference-profile
    ARN holds the AWS account ID, and what we show is passed around, so the account part is masked."""
    return _ACCOUNT_ID.sub("************", model) if model else model


@dataclass(frozen=True)
class WrittenBy:
    """Who wrote a draft: the placeholder ``MockLLM`` (``mock``) or a real model (``model``, by name)."""

    kind: Literal["mock", "model"]
    label: str


def written_by(model: str | None) -> WrittenBy | None:
    """The author of a draft from the model its ``llm_calls`` row names. None when there is no row (the
    log write may fail without losing a paid-for draft), because then nobody can say."""
    if not model:
        return None
    if model == MOCK_MODEL:
        return WrittenBy(kind="mock", label=MOCK_MODEL)
    return WrittenBy(kind="model", label=public_model_label(model) or model)


class PromptBlock(BaseModel):
    """One piece of the system prompt. ``cache=True`` ends a cache breakpoint after this block: everything up
    to and including it is the stable prefix a provider may cache (so keep timestamps and IDs out of it)."""

    model_config = ConfigDict(frozen=True)

    text: str
    cache: bool = False


class GenerationRequest(BaseModel):
    """One structured generation call. ``route`` names a model route in ``config/models.yaml`` (S29);
    ``purpose`` says why the call is made (an asset type key, ``smoke`` or ``tier``) and is only logged."""

    model_config = ConfigDict(frozen=True)

    # The bounds match the ``llm_calls`` columns, so a value too long fails here and not as a lost log row.
    purpose: str = Field(min_length=1, max_length=100)
    route: str = Field(min_length=1, max_length=50)
    effort: Effort
    system_blocks: list[PromptBlock]
    user: str
    output_model: type[BaseModel]
    max_tokens: int = Field(gt=0)


class Usage(BaseModel):
    """Token counts as the provider reported them. Cache reads and writes are counted apart from
    ``input_tokens`` (the uncached remainder), as Bedrock reports them."""

    model_config = ConfigDict(frozen=True)

    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cache_read_tokens: int = Field(default=0, ge=0)
    cache_write_tokens: int = Field(default=0, ge=0)


class LLMResult(BaseModel):
    """A finished call. ``parsed`` is an instance of the request's ``output_model``."""

    parsed: BaseModel
    usage: Usage
    model: str
    stop_reason: str
    latency_ms: int = Field(ge=0)
    request_id: str | None = None


class LLMError(Exception):
    """Base of what a client raises. Never a bare ``Exception`` or an SDK error: an adapter translates its
    SDK's typed exceptions into one of these. A call that reached the provider says what it cost (``usage``),
    and which model and request answered it, so ``llm_calls`` can still record it."""

    def __init__(
        self,
        message: str,
        *,
        usage: Usage | None = None,
        model: str | None = None,
        request_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.usage = usage
        self.model = model
        self.request_id = request_id


class LLMRefusalError(LLMError):
    """The model declined to answer (``stop_reason == "refusal"``)."""


class LLMTruncatedError(LLMError):
    """The answer hit ``max_tokens`` before it was complete, so it can't be trusted or parsed."""


class LLMProviderError(LLMError):
    """The provider failed: a request error, throttling, a network fault, or an answer that didn't parse."""


@dataclass(frozen=True)
class LlmCallRecord:
    """What ``llm_calls`` keeps of one call. Never the prompt or the answer: only the prompt's hash."""

    user_id: str | None
    job_id: str | None
    purpose: str
    route: str
    model: str
    status: LlmCallStatus
    usage: Usage
    latency_ms: int
    provider_request_id: str | None
    prompt_hash: str
    catalog_version: str | None


@dataclass(frozen=True)
class LlmCallInfo:
    """What a stored draft can say about the call that made it (the asset pack's manifest, S43): the model
    the provider says answered and the hash of the prompt it was sent. Never the prompt itself."""

    model: str
    prompt_hash: str


def prompt_hash(request: GenerationRequest) -> str:
    """sha256 (hex) over the system blocks (text and cache flag, in order) and the user text, so the same
    prompt always gives the same hash and the table never holds the text itself."""
    return canonical_hash(
        {
            "system": [{"text": block.text, "cache": block.cache} for block in request.system_blocks],
            "user": request.user,
        }
    )
