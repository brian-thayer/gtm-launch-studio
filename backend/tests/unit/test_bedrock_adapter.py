"""``BedrockLLM`` against a fake SDK: no network, no credentials (invariant 8). The fake's ``messages.stream``
records the arguments it gets, and returns real SDK ``Message`` objects, so a renamed field in a later SDK
shows up here."""

import inspect
from typing import Any, Self

import anthropic
import httpx2
import pytest
from anthropic.lib.aws import _auth as aws_auth  # pyright: ignore[reportPrivateUsage]
from botocore.exceptions import (
    CredentialRetrievalError,
    NoAuthTokenError,
    NoCredentialsError,
    PartialCredentialsError,
    SSOTokenLoadError,
    TokenRetrievalError,
    UnauthorizedSSOTokenError,
)
from pydantic import BaseModel

from gtm_studio.adapters.llm import BEDROCK_DISABLED
from gtm_studio.adapters.llm import bedrock as bedrock_module
from gtm_studio.adapters.llm.bedrock import SDK_NO_CREDENTIALS, SIGN_IN_MESSAGE, BedrockLLM
from gtm_studio.adapters.llm.routes import ModelRoute, ModelRoutes
from gtm_studio.domain.llm import (
    GenerationRequest,
    LLMProviderError,
    LLMRefusalError,
    LLMTruncatedError,
    PromptBlock,
)
from gtm_studio.settings import Settings

PROMPT_MARKER = "SECRET-PROMPT-TEXT-91c3"
ANSWER = '{"title": "A title", "points": ["one", "two"]}'


class Draft(BaseModel):
    title: str
    points: list[str]


def _message(
    *,
    text: str = ANSWER,
    stop_reason: str = "end_turn",
    stop_details: dict[str, Any] | None = None,
    usage: anthropic.types.Usage | None = None,
    model: str = "anthropic.claude-test",
) -> anthropic.types.Message:
    return anthropic.types.Message(
        id="msg_1",
        type="message",
        role="assistant",
        model=model,
        content=[anthropic.types.TextBlock(type="text", text=text, citations=None)],
        stop_reason=stop_reason,  # pyright: ignore[reportArgumentType]
        stop_sequence=None,
        stop_details=stop_details,  # pyright: ignore[reportArgumentType]
        usage=usage or anthropic.types.Usage(input_tokens=10, output_tokens=5),
    )


def _status_error(
    cls: type[anthropic.APIStatusError], status: int, message: str = "provider reason"
) -> anthropic.APIStatusError:
    request = httpx2.Request("POST", "https://bedrock.example.test/v1/messages")
    body = {"error": {"type": "some_error", "message": message}}
    response = httpx2.Response(status, request=request, headers={"request-id": "req_failed"}, json=body)
    return cls(f"Error code: {status}", response=response, body=body)


class FakeStream:
    def __init__(self, outcome: anthropic.types.Message | Exception, request_id: str | None) -> None:
        self._outcome = outcome
        self.request_id = request_id

    def __enter__(self) -> Self:
        if isinstance(self._outcome, anthropic.APIStatusError | anthropic.APIConnectionError):
            raise self._outcome  # the real SDK sends the request here
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def get_final_message(self) -> anthropic.types.Message:
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome


class FakeMessages:
    def __init__(self, outcome: anthropic.types.Message | Exception, request_id: str | None) -> None:
        self.outcome = outcome
        self.request_id = request_id
        self.calls: list[dict[str, Any]] = []

    def stream(self, **params: Any) -> FakeStream:
        self.calls.append(params)
        return FakeStream(self.outcome, self.request_id)


class FakeSdk:
    def __init__(self, outcome: anthropic.types.Message | Exception | None = None, request_id: str = "req_1"):
        self.messages = FakeMessages(outcome or _message(), request_id)


ROUTES = ModelRoutes(
    client="mantle",
    region="us-east-1",
    routes={"writer": ModelRoute(model="anthropic.claude-sonnet-test", max_tokens=2000)},
)


def _request(**changes: Any) -> GenerationRequest:
    fields: dict[str, Any] = {
        "purpose": "test",
        "route": "writer",
        "effort": "medium",
        "system_blocks": [PromptBlock(text="policy and brand", cache=True), PromptBlock(text="the asset")],
        "user": f"Write it. {PROMPT_MARKER}",
        "output_model": Draft,
        "max_tokens": 1500,
    }
    return GenerationRequest(**{**fields, **changes})


def _llm(sdk: FakeSdk, routes: ModelRoutes = ROUTES) -> BedrockLLM:
    return BedrockLLM(routes, Settings(env="test", allow_bedrock=True), sdk_client=sdk)


# ------------------------------------------------------------------ the request that is sent
def test_the_call_carries_the_schema_effort_and_cache_breakpoints_and_nothing_forbidden() -> None:
    sdk = FakeSdk()

    _llm(sdk).generate(_request(effort="high"))

    (params,) = sdk.messages.calls
    assert set(params) == {"model", "max_tokens", "messages", "system", "output_config"}
    assert params["model"] == "anthropic.claude-sonnet-test"
    assert params["max_tokens"] == 1500
    assert params["messages"] == [{"role": "user", "content": f"Write it. {PROMPT_MARKER}"}]
    assert params["system"] == [
        {"type": "text", "text": "policy and brand", "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": "the asset"},
    ]
    config = params["output_config"]
    assert config["effort"] == "high"
    assert config["format"]["type"] == "json_schema"
    assert set(config["format"]["schema"]["properties"]) == {"title", "points"}
    for forbidden in ("temperature", "top_p", "top_k", "thinking"):
        assert forbidden not in params
    assert params["messages"][-1]["role"] == "user"  # no assistant prefill


@pytest.mark.parametrize("client_name", ["mantle", "legacy"])
def test_the_arguments_fit_the_real_sdks_stream_signature(client_name: str) -> None:
    """The fake accepts any keyword, so check the names against the real clients (built with dummy keys:
    constructing one sends nothing)."""
    sdk = FakeSdk()
    _llm(sdk).generate(_request())
    client_class = (
        bedrock_module.AnthropicBedrockMantle if client_name == "mantle" else bedrock_module.AnthropicBedrock
    )
    real: Any = client_class(aws_region="us-east-1", api_key="dummy")

    inspect.signature(real.messages.stream).bind(**sdk.messages.calls[0])


def test_a_blank_block_is_dropped_and_its_breakpoint_moves_back_to_the_block_before() -> None:
    sdk = FakeSdk()
    blocks = [PromptBlock(text="policy"), PromptBlock(text="brand"), PromptBlock(text="  ", cache=True)]

    _llm(sdk).generate(_request(system_blocks=blocks))

    assert sdk.messages.calls[0]["system"] == [
        {"type": "text", "text": "policy"},
        {"type": "text", "text": "brand", "cache_control": {"type": "ephemeral"}},
    ]


def test_with_no_system_text_the_request_has_no_system_field() -> None:
    sdk = FakeSdk()

    _llm(sdk).generate(_request(system_blocks=[PromptBlock(text="", cache=True)]))

    assert "system" not in sdk.messages.calls[0]


# ------------------------------------------------------------------- the answer that comes back
def test_the_answer_is_parsed_and_usage_model_and_request_id_are_mapped() -> None:
    usage = anthropic.types.Usage(
        input_tokens=120, output_tokens=40, cache_read_input_tokens=900, cache_creation_input_tokens=300
    )
    sdk = FakeSdk(_message(usage=usage, model="anthropic.claude-answering"), request_id="req_abc")

    result = _llm(sdk).generate(_request())

    assert result.parsed == Draft(title="A title", points=["one", "two"])
    assert (result.usage.input_tokens, result.usage.output_tokens) == (120, 40)
    assert (result.usage.cache_read_tokens, result.usage.cache_write_tokens) == (900, 300)
    assert result.model == "anthropic.claude-answering"
    assert result.stop_reason == "end_turn"
    assert result.request_id == "req_abc"
    assert result.latency_ms >= 0


def test_an_answer_that_misses_a_cache_count_reads_it_as_zero() -> None:
    result = _llm(FakeSdk()).generate(_request())

    assert (result.usage.cache_read_tokens, result.usage.cache_write_tokens) == (0, 0)


# ------------------------------------------------------------------------ stop reasons come first
def test_a_refusal_raises_the_typed_error_with_what_it_cost() -> None:
    usage = anthropic.types.Usage(input_tokens=50, output_tokens=2)
    details = {"type": "refusal", "category": "cyber", "explanation": None}
    sdk = FakeSdk(_message(text="not json", stop_reason="refusal", stop_details=details, usage=usage))

    with pytest.raises(LLMRefusalError) as caught:
        _llm(sdk).generate(_request())

    assert "cyber" in caught.value.message
    assert caught.value.usage is not None
    assert caught.value.usage.input_tokens == 50
    assert caught.value.model == "anthropic.claude-test"
    assert caught.value.request_id == "req_1"


@pytest.mark.parametrize("stop_reason", ["max_tokens", "model_context_window_exceeded"])
def test_a_cut_off_answer_raises_truncated_before_its_broken_json_is_read(stop_reason: str) -> None:
    sdk = FakeSdk(_message(text='{"title": "A tit', stop_reason=stop_reason))

    with pytest.raises(LLMTruncatedError) as caught:
        _llm(sdk).generate(_request())

    assert stop_reason in caught.value.message
    assert caught.value.usage is not None


def test_an_answer_that_does_not_fit_the_schema_names_the_field_and_not_the_text() -> None:
    sdk = FakeSdk(_message(text='{"title": "CONFIDENTIAL-ANSWER-TEXT", "points": "not a list"}'))

    with pytest.raises(LLMProviderError) as caught:
        _llm(sdk).generate(_request())

    assert "Draft" in caught.value.message
    assert "points" in caught.value.message
    assert "CONFIDENTIAL-ANSWER-TEXT" not in caught.value.message
    assert caught.value.usage is not None  # the call was paid for, so it can still be logged


# ------------------------------------------------------------------------ failures are typed
@pytest.mark.parametrize(
    ("error_class", "status"),
    [
        (anthropic.BadRequestError, 400),
        (anthropic.AuthenticationError, 401),
        (anthropic.PermissionDeniedError, 403),
        (anthropic.NotFoundError, 404),
        (anthropic.RateLimitError, 429),
        (anthropic.InternalServerError, 500),
    ],
)
def test_an_sdk_status_error_becomes_a_provider_error_naming_class_status_and_request(
    error_class: type[anthropic.APIStatusError], status: int
) -> None:
    # The provider's reason carries the marker, to show which statuses repeat it: only a 400 does.
    sdk = FakeSdk(_status_error(error_class, status, f"provider reason {PROMPT_MARKER}"))

    with pytest.raises(LLMProviderError) as caught:
        _llm(sdk).generate(_request())

    assert error_class.__name__ in caught.value.message
    assert str(status) in caught.value.message
    assert (PROMPT_MARKER in caught.value.message) == (status == 400)
    assert caught.value.request_id == "req_failed"
    assert caught.value.model == "anthropic.claude-sonnet-test"  # the call is still logged against its model
    assert isinstance(caught.value.__cause__, anthropic.APIStatusError)


def test_only_a_request_shape_error_repeats_the_providers_reason_and_cuts_it_short() -> None:
    long_reason = "effort is not supported " + "x" * 1000

    bad_request = _status_error(anthropic.BadRequestError, 400, long_reason)
    with pytest.raises(LLMProviderError) as caught:
        _llm(FakeSdk(bad_request)).generate(_request())
    assert "effort is not supported" in caught.value.message
    assert len(caught.value.message) < 400

    throttled = _status_error(anthropic.RateLimitError, 429, "provider says: slow down")
    with pytest.raises(LLMProviderError) as caught:
        _llm(FakeSdk(throttled)).generate(_request())
    assert "slow down" not in caught.value.message


def test_connection_problems_and_timeouts_become_provider_errors() -> None:
    request = httpx2.Request("POST", "https://bedrock.example.test/v1/messages")
    for error in (anthropic.APIConnectionError(request=request), anthropic.APITimeoutError(request=request)):
        with pytest.raises(LLMProviderError) as caught:
            _llm(FakeSdk(error)).generate(_request())
        assert "Could not reach Bedrock" in caught.value.message
        assert type(error).__name__ in caught.value.message
        assert caught.value.model == "anthropic.claude-sonnet-test"


def test_an_aws_credentials_problem_becomes_a_provider_error() -> None:
    with pytest.raises(LLMProviderError) as caught:
        _llm(FakeSdk(NoCredentialsError())).generate(_request())

    assert caught.value.message == SIGN_IN_MESSAGE
    assert "Unable to locate credentials" not in caught.value.message


# ------------------------------------------------------------- a missing or expired AWS sign-in (S46e)
@pytest.mark.parametrize(
    "error",
    [
        NoCredentialsError(),
        PartialCredentialsError(provider="env", cred_var="AWS_SECRET_ACCESS_KEY"),
        CredentialRetrievalError(provider="sso", error_msg="the SSO session has expired"),
        TokenRetrievalError(provider="sso", error_msg="the SSO token has expired"),
        SSOTokenLoadError(error_msg="the SSO token file is missing"),
        UnauthorizedSSOTokenError(),
        NoAuthTokenError(),
    ],
    ids=lambda error: type(error).__name__,
)
def test_a_missing_or_expired_sign_in_gets_one_plain_message_with_no_secret_in_it(
    error: Exception,
) -> None:
    with pytest.raises(LLMProviderError) as caught:
        _llm(FakeSdk(error)).generate(_request())

    assert caught.value.message == SIGN_IN_MESSAGE
    assert "aws sso login" in caught.value.message
    assert PROMPT_MARKER not in caught.value.message
    assert caught.value.model == "anthropic.claude-sonnet-test"
    assert isinstance(caught.value.__cause__, type(error))


def test_an_http_status_answer_is_not_a_sign_in_problem_even_a_403() -> None:
    with pytest.raises(LLMProviderError) as caught:
        _llm(FakeSdk(_status_error(anthropic.PermissionDeniedError, 403, "not allowed"))).generate(_request())

    assert caught.value.message != SIGN_IN_MESSAGE
    assert "403" in caught.value.message


def test_the_sdks_no_credentials_error_is_a_sign_in_problem_and_any_other_runtime_error_is_not() -> None:
    no_credentials = RuntimeError(f"{SDK_NO_CREDENTIALS} from session")
    with pytest.raises(LLMProviderError) as caught:
        _llm(FakeSdk(no_credentials)).generate(_request())
    assert caught.value.message == SIGN_IN_MESSAGE

    with pytest.raises(RuntimeError, match="something else"):  # a bug is not dressed up as a sign-in problem
        _llm(FakeSdk(RuntimeError("something else"))).generate(_request())


def test_the_anthropic_sdk_still_says_what_the_adapter_listens_for(monkeypatch: pytest.MonkeyPatch) -> None:
    """The SDK has no typed error for "no credentials": it raises a bare ``RuntimeError``. Run its own signing
    code with a session that finds none, so a new SDK that rewords it fails here, not in front of a user."""

    class NoCredentialsSession:
        region_name = "us-east-1"

        def get_credentials(self) -> None:
            return None

    monkeypatch.setattr(aws_auth, "_get_session", lambda **_kwargs: NoCredentialsSession())

    with pytest.raises(RuntimeError) as caught:
        aws_auth.get_auth_headers(
            method="POST",
            url="https://bedrock-mantle.us-east-1.api.aws/anthropic/v1/messages",
            headers=httpx2.Headers({}),
            aws_access_key=None,
            aws_secret_key=None,
            aws_session_token=None,
            region="us-east-1",
            profile=None,
            data=b"{}",
            service_name="bedrock-mantle",
        )

    assert str(caught.value).startswith(SDK_NO_CREDENTIALS)


# ------------------------------------------------------------------------------- the guards
def test_a_request_over_its_routes_max_tokens_is_refused_before_anything_is_sent() -> None:
    sdk = FakeSdk()

    with pytest.raises(LLMProviderError, match="2000"):
        _llm(sdk).generate(_request(max_tokens=2001))

    assert sdk.messages.calls == []
    _llm(sdk).generate(_request(max_tokens=2000))  # exactly the ceiling is fine
    assert len(sdk.messages.calls) == 1


def test_an_unknown_route_is_refused_before_anything_is_sent() -> None:
    sdk = FakeSdk()

    with pytest.raises(LLMProviderError, match="judge"):
        _llm(sdk).generate(_request(route="judge"))

    assert sdk.messages.calls == []


# ----------------------------------------------- the real client is built late, and only when allowed
class _RecordingClient:
    """Stands in for ``AnthropicBedrockMantle`` / ``AnthropicBedrock``: records how it was built."""

    built: list[dict[str, Any]]

    def __init__(self, **kwargs: Any) -> None:
        type(self).built.append(kwargs)
        self.messages = FakeMessages(_message(), "req_1")


def _recording_class(monkeypatch: pytest.MonkeyPatch, attribute: str) -> type[_RecordingClient]:
    recorder = type(attribute, (_RecordingClient,), {"built": []})
    monkeypatch.setattr(bedrock_module, attribute, recorder)
    return recorder


def test_constructing_the_adapter_builds_no_sdk_client(monkeypatch: pytest.MonkeyPatch) -> None:
    mantle = _recording_class(monkeypatch, "AnthropicBedrockMantle")

    BedrockLLM(ROUTES, Settings(env="test", allow_bedrock=True))

    assert mantle.built == []


def test_no_sdk_client_is_built_while_bedrock_is_not_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    mantle = _recording_class(monkeypatch, "AnthropicBedrockMantle")

    with pytest.raises(LLMProviderError, match=BEDROCK_DISABLED):
        BedrockLLM(ROUTES, Settings(env="test")).generate(_request())

    assert mantle.built == []


def test_the_mantle_client_is_built_once_for_the_route_files_region(monkeypatch: pytest.MonkeyPatch) -> None:
    mantle = _recording_class(monkeypatch, "AnthropicBedrockMantle")
    legacy = _recording_class(monkeypatch, "AnthropicBedrock")
    llm = BedrockLLM(ROUTES, Settings(env="test", allow_bedrock=True, aws_region="eu-west-1"))

    llm.generate(_request())
    llm.generate(_request())

    assert len(mantle.built) == 1
    assert mantle.built[0]["aws_region"] == "us-east-1"  # models.yaml wins over GTM_AWS_REGION
    assert legacy.built == []


def test_the_legacy_client_and_the_settings_region_are_used_when_the_file_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mantle = _recording_class(monkeypatch, "AnthropicBedrockMantle")
    legacy = _recording_class(monkeypatch, "AnthropicBedrock")
    routes = ROUTES.model_copy(update={"client": "legacy", "region": None})

    BedrockLLM(routes, Settings(env="test", allow_bedrock=True, aws_region="eu-west-1")).generate(_request())

    assert legacy.built[0]["aws_region"] == "eu-west-1"
    assert mantle.built == []


def test_a_missing_region_is_a_provider_error_not_a_guess(monkeypatch: pytest.MonkeyPatch) -> None:
    mantle = _recording_class(monkeypatch, "AnthropicBedrockMantle")
    routes = ROUTES.model_copy(update={"region": None})

    with pytest.raises(LLMProviderError, match="region"):
        BedrockLLM(routes, Settings(env="test", allow_bedrock=True)).generate(_request())

    assert mantle.built == []
