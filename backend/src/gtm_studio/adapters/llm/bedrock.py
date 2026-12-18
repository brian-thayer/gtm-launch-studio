"""``BedrockLLM``: the ``LLMClient`` port over Claude on AWS Bedrock (S29, ADR-0007).

One call is one streamed request with a structured-output schema. Everything that can go wrong comes back as
one of the typed ``LLMError`` subclasses (never an SDK or AWS exception), and none of their messages holds
the prompt or the answer: they carry a status, a class name and the provider's request ID.

Why the schema goes in ``output_config.format`` and not the SDK's ``output_format=`` helper: the helper
parses the text as soon as its block ends, which is *before* the ``stop_reason`` arrives. A truncated or
refused answer would then surface as a validation error and hide that reason. Here the stream is read to
the end, ``stop_reason`` is checked first, and only then is the text validated.
"""

import threading
import time
from typing import Any

import anthropic
from anthropic.lib.bedrock import AnthropicBedrock, AnthropicBedrockMantle
from botocore.exceptions import (
    BotoCoreError,
    CredentialRetrievalError,
    NoAuthTokenError,
    NoCredentialsError,
    PartialCredentialsError,
    SSOTokenLoadError,
    TokenRetrievalError,
    UnauthorizedSSOTokenError,
)
from pydantic import BaseModel, ValidationError

from gtm_studio.adapters.llm import BEDROCK_DISABLED
from gtm_studio.adapters.llm.routes import ModelRoute, ModelRoutes
from gtm_studio.domain.llm import (
    GenerationRequest,
    LLMProviderError,
    LLMRefusalError,
    LLMResult,
    LLMTruncatedError,
    Usage,
)
from gtm_studio.settings import Settings

_TIMEOUT_SECONDS = 600.0
_MAX_RETRIES = 2
# A request-shape error (400, 422) explains itself in the provider's own words, which is how a wrong model ID
# or an unsupported parameter gets diagnosed. It is cut short; no other status gets its text repeated.
_REASON_STATUSES = frozenset({400, 422})
_REASON_LIMIT = 300
_MAX_SCHEMA_PROBLEMS = 3
_CUT_OFF = frozenset({"max_tokens", "model_context_window_exceeded"})

# What a person sees when AWS will not sign the request (S46e). No request data and no secret in it.
SIGN_IN_MESSAGE = "AWS sign-in is missing or has expired: run `aws sso login`, then try again"
# botocore's own typed errors for "no credentials" and "the SSO or role token can't be refreshed".
SIGN_IN_ERRORS = (
    NoCredentialsError,
    PartialCredentialsError,
    CredentialRetrievalError,
    TokenRetrievalError,
    SSOTokenLoadError,
    UnauthorizedSSOTokenError,
    NoAuthTokenError,
)
# The Anthropic SDK raises a bare ``RuntimeError`` with this start when ``boto3`` finds no credentials at all.
# It has no typed error for it, so this is the one place the adapter reads an SDK message, and
# ``test_bedrock_adapter.py`` runs the SDK's own signing code to prove the text is still what it is.
SDK_NO_CREDENTIALS = "Could not resolve AWS credentials"


class BedrockLLM:
    """Builds the SDK client on the first call, so importing or constructing this needs no credentials and no
    region. ``sdk_client`` replaces the real one (a test passes a fake with a ``messages`` attribute)."""

    provider = "bedrock"  # what a worker's heartbeat reports (``describe_client``)

    def __init__(self, routes: ModelRoutes, settings: Settings, *, sdk_client: Any | None = None) -> None:
        self._routes = routes
        self._settings = settings
        self._sdk = sdk_client
        self._lock = threading.Lock()

    def generate(self, request: GenerationRequest) -> LLMResult:
        route = self._route_for(request)
        params = _stream_params(request, route)
        sdk = self._sdk_client()
        started = time.perf_counter()
        request_id: str | None = None
        try:
            with sdk.messages.stream(**params) as stream:
                message = stream.get_final_message()
                request_id = stream.request_id
        except anthropic.APIStatusError as exc:
            raise LLMProviderError(
                _describe_status_error(exc), model=route.model, request_id=exc.request_id
            ) from exc
        except anthropic.APIConnectionError as exc:  # includes APITimeoutError
            raise LLMProviderError(
                f"Could not reach Bedrock ({type(exc).__name__})", model=route.model
            ) from exc
        except SIGN_IN_ERRORS as exc:
            raise LLMProviderError(SIGN_IN_MESSAGE, model=route.model) from exc
        except RuntimeError as exc:
            if not str(exc).startswith(SDK_NO_CREDENTIALS):
                raise
            raise LLMProviderError(SIGN_IN_MESSAGE, model=route.model) from exc
        except (anthropic.AnthropicError, BotoCoreError) as exc:
            raise LLMProviderError(f"Bedrock call failed ({type(exc).__name__})", model=route.model) from exc
        latency_ms = round((time.perf_counter() - started) * 1000)

        usage = _usage(message.usage)
        model = message.model or route.model
        known = {"usage": usage, "model": model, "request_id": request_id}
        if message.stop_reason == "refusal":
            category = getattr(message.stop_details, "category", None)
            suffix = f" (category: {category})" if category else ""
            raise LLMRefusalError(f"The model declined the request{suffix}", **known)
        if message.stop_reason in _CUT_OFF:
            raise LLMTruncatedError(
                f"The answer was cut off ({message.stop_reason}) before it was complete", **known
            )
        text = "".join(block.text for block in message.content if block.type == "text")
        try:
            parsed: BaseModel = request.output_model.model_validate_json(text)
        except ValidationError as exc:
            raise LLMProviderError(
                f"The answer does not match {request.output_model.__name__}: {_schema_problems(exc)}", **known
            ) from None
        return LLMResult(
            parsed=parsed,
            usage=usage,
            model=model,
            stop_reason=str(message.stop_reason),
            latency_ms=latency_ms,
            request_id=request_id,
        )

    def _route_for(self, request: GenerationRequest) -> ModelRoute:
        """The route, and the hard ``max_tokens`` guard: a request may ask for less than its route allows,
        never more. Both fail before anything is sent."""
        route = self._routes.routes.get(request.route)
        if route is None:
            raise LLMProviderError(f"models.yaml has no route {request.route!r}")
        if request.max_tokens > route.max_tokens:
            raise LLMProviderError(
                f"max_tokens {request.max_tokens} is over the {route.max_tokens} that route "
                f"{request.route!r} allows"
            )
        return route

    def _sdk_client(self) -> Any:
        with self._lock:
            if self._sdk is None:
                self._sdk = self._build_sdk_client()
            return self._sdk

    def _build_sdk_client(self) -> Any:
        """The only place a real client is made, so the invariant-8 check lives here as well as in
        ``build_llm_client``: nothing reaches AWS unless the settings allow it."""
        if not self._settings.allow_bedrock:
            raise LLMProviderError(BEDROCK_DISABLED)
        region = self._routes.region or self._settings.aws_region
        if not region:
            raise LLMProviderError("No AWS region: set `region` in models.yaml or GTM_AWS_REGION")
        client_class = AnthropicBedrockMantle if self._routes.client == "mantle" else AnthropicBedrock
        try:
            return client_class(aws_region=region, timeout=_TIMEOUT_SECONDS, max_retries=_MAX_RETRIES)
        except (anthropic.AnthropicError, BotoCoreError, ValueError) as exc:
            raise LLMProviderError(f"Could not set up the Bedrock client ({type(exc).__name__})") from exc


def _stream_params(request: GenerationRequest, route: ModelRoute) -> dict[str, Any]:
    """The arguments of ``messages.stream``. Never ``temperature``, ``top_p``, an assistant prefill or
    ``thinking`` (current models answer 400 to them): thinking stays at the model's default and ``effort``
    is the only depth control."""
    params: dict[str, Any] = {
        "model": route.model,
        "max_tokens": request.max_tokens,
        "messages": [{"role": "user", "content": request.user}],
        "output_config": {
            "effort": request.effort,
            "format": {"type": "json_schema", "schema": anthropic.transform_schema(request.output_model)},
        },
    }
    system = _system_blocks(request)
    if system:
        params["system"] = system
    return params


def _system_blocks(request: GenerationRequest) -> list[dict[str, Any]]:
    """Text blocks, with ``cache_control`` where the request ends a cache breakpoint. The API refuses an empty
    text block, and a layer can be empty (the examples slot is, for now), so a blank block is dropped and its
    breakpoint moves back to the block before it."""
    blocks: list[dict[str, Any]] = []
    for block in request.system_blocks:
        if block.text.strip():
            blocks.append({"type": "text", "text": block.text})
        if block.cache and blocks:
            blocks[-1]["cache_control"] = {"type": "ephemeral"}
    return blocks


def _usage(raw: Any) -> Usage:
    return Usage(
        input_tokens=raw.input_tokens or 0,
        output_tokens=raw.output_tokens or 0,
        cache_read_tokens=getattr(raw, "cache_read_input_tokens", None) or 0,
        cache_write_tokens=getattr(raw, "cache_creation_input_tokens", None) or 0,
    )


def _describe_status_error(exc: anthropic.APIStatusError) -> str:
    """Class and status, never the request. A 400 or 422 adds the provider's own reason (cut short)."""
    text = f"Bedrock answered {exc.status_code} ({type(exc).__name__})"
    reason = " ".join((exc.api_message or "").split())
    if exc.status_code in _REASON_STATUSES and reason:
        text += f": {reason[:_REASON_LIMIT]}"
    return text


def _schema_problems(exc: ValidationError) -> str:
    """Where the answer went wrong, as field paths and error types: never the answer's own text."""
    errors = exc.errors(include_input=False)
    shown = ", ".join(
        f"{'.'.join(str(part) for part in error['loc']) or 'root'} ({error['type']})"
        for error in errors[:_MAX_SCHEMA_PROBLEMS]
    )
    more = len(errors) - _MAX_SCHEMA_PROBLEMS
    return f"{shown} and {more} more" if more > 0 else shown
