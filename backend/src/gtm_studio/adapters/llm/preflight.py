"""``gtm bedrock check``: is the real Claude path set up, before anything is drafted (S46e).

Free by default. It builds the client the way the worker does (so ``GTM_LLM_PROVIDER``, ``GTM_ALLOW_BEDROCK``
and the routes file are checked), shows each route's model, the client type and the region, and asks AWS who
the credentials belong to with ``sts get-caller-identity``, which costs nothing and needs no permission. It
prints the **role's name only**: never the account, and never the session name (an SSO session is named for
a person's email). With ``call=True`` it makes **one** tiny model call on the writer route, the only way to
prove the account may use that route; that is the one thing here that costs money (a fraction of a cent), so
the command asks for it with ``--call`` and the caller has the user's say-so (invariant 8).

Every failure says which setting to change. Nothing here prints a secret, a request or an account ID.
"""

import re
from dataclasses import dataclass
from typing import Any

import anthropic
import boto3
from botocore.exceptions import BotoCoreError, ClientError
from pydantic import BaseModel, Field

from gtm_studio.adapters.llm import BEDROCK_DISABLED, WRITER_ROUTE, build_llm_client
from gtm_studio.adapters.llm.bedrock import SIGN_IN_ERRORS, SIGN_IN_MESSAGE
from gtm_studio.adapters.llm.routes import ModelRoutes, ModelRoutesError, load_model_routes
from gtm_studio.domain.llm import (
    GenerationRequest,
    LLMError,
    LLMProviderError,
    PromptBlock,
    public_model_label,
)
from gtm_studio.services.ports import LLMClient
from gtm_studio.settings import Settings

CLIENT_CLASSES = {"mantle": "AnthropicBedrockMantle", "legacy": "AnthropicBedrock"}
CALL_MAX_TOKENS = 1024  # the one call asks for no more than this (and never more than its route allows)
_ACCOUNT_ID = re.compile(r"\b\d{12}\b")
_SESSION_NAME = re.compile(r"(assumed-role/[^/\s\"']+/)[^\s\"',;)\]]+")
# What each typed SDK error most likely means (the adapter keeps the SDK's error as ``__cause__``).
_HINTS: tuple[tuple[tuple[type[BaseException], ...], str], ...] = (
    (
        (anthropic.PermissionDeniedError,),
        "the credentials work but the role may not call this action on this resource (the provider's text "
        "names both); for a role limited to one inference profile, use `client: legacy` and its ARN as the "
        "route's `model` in a git-ignored routes file selected with GTM_MODELS_PATH",
    ),
    (
        (anthropic.AuthenticationError,),
        "AWS rejected the credentials: run `aws sso login` or check AWS_PROFILE",
    ),
    (
        (anthropic.NotFoundError,),
        "wrong model ID, region or ARN form; for an ARN, try `client: legacy` in the routes file",
    ),
    ((anthropic.BadRequestError,), "a request parameter is not supported on this endpoint"),
    ((anthropic.APIConnectionError,), "Bedrock could not be reached: check the network, proxy and region"),
    ((anthropic.RateLimitError,), "throttled: wait a minute and run it once more"),
)


class _Ping(BaseModel):
    reply: str = Field(description="One short word.")


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str


@dataclass(frozen=True)
class PreflightReport:
    checks: list[Check]
    called: bool  # a real model call was made

    @property
    def ok(self) -> bool:
        return all(check.ok for check in self.checks)


def _hide(text: str) -> str:
    """Twelve-digit account IDs and an assumed role's session name hidden: an ARN and AWS's denial text both
    carry the account, and an SSO session is named for a person (often their email)."""
    return _SESSION_NAME.sub(r"\1<session>", _ACCOUNT_ID.sub("<account>", text))


def _make_sts_client(region: str | None) -> Any:
    """The one place a real STS client is made (a test replaces it)."""
    return boto3.client("sts", region_name=region)


def identity_name(arn: str) -> str:
    """The role or user a caller identity's ARN names, and nothing else: not the account and not the session
    (``assumed-role/<role>/<session>``: an SSO session is named for a person). ``unknown`` when the shape is
    not one we know, because printing the whole ARN could print the account."""
    resource = arn.split(":", 5)[-1]
    parts = resource.split("/")
    if parts[0] == "assumed-role" and len(parts) >= 3:
        return parts[1]
    if parts[0] in {"user", "role"} and len(parts) >= 2:
        return parts[-1]
    return "unknown"


def _check_credentials(region: str | None, sts_client: Any | None) -> Check:
    try:
        client = sts_client if sts_client is not None else _make_sts_client(region)
        arn = str(client.get_caller_identity()["Arn"])
    except SIGN_IN_ERRORS:
        return Check("credentials", False, SIGN_IN_MESSAGE)
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", "")) if hasattr(exc, "response") else ""
        if code in {"ExpiredToken", "ExpiredTokenException", "InvalidClientTokenId"}:
            return Check("credentials", False, SIGN_IN_MESSAGE)
        return Check("credentials", False, f"AWS refused the identity check ({code or type(exc).__name__})")
    except BotoCoreError as exc:
        return Check("credentials", False, f"the identity check failed ({type(exc).__name__})")
    return Check("credentials", True, f"signed in as {identity_name(arn)}")


def _explain(error: LLMError) -> str:
    """The adapter's message, the likely cause and, for a status error, what the provider said (AWS names the
    denied action there, which is what fixes a 403)."""
    cause = error.__cause__
    for types, reason in _HINTS:
        if isinstance(cause, types):
            said = ""
            if isinstance(cause, anthropic.APIStatusError):
                said = " Provider said: " + " ".join(cause.message.split())[:800]
            return _hide(f"{error.message} -> {reason}.{said}")
    return _hide(error.message)


def _call_check(client: LLMClient, routes: ModelRoutes) -> Check:
    route = routes.routes[WRITER_ROUTE]
    request = GenerationRequest(
        purpose="bedrock_check",
        route=WRITER_ROUTE,
        effort="low",
        system_blocks=[PromptBlock(text="You answer with one short word.")],
        user="Reply with the word ok.",
        output_model=_Ping,
        max_tokens=min(route.max_tokens, CALL_MAX_TOKENS),
    )
    try:
        result = client.generate(request)
    except LLMError as error:
        return Check("model call", False, _explain(error))
    usage = result.usage
    return Check(
        "model call",
        True,
        f"{WRITER_ROUTE} route answered ({result.stop_reason}): input {usage.input_tokens}, "
        f"output {usage.output_tokens} tokens, {result.latency_ms} ms",
    )


def run_preflight(
    settings: Settings,
    *,
    call: bool = False,
    client: LLMClient | None = None,
    sts_client: Any | None = None,
) -> PreflightReport:
    """Run the checks in order and report every one that can run. ``client`` and ``sts_client`` are what a
    test replaces."""
    checks: list[Check] = []

    # The provider and the switch, the way the worker is built.
    built: LLMClient | None = client
    if settings.llm_provider != "bedrock":
        checks.append(
            Check(
                "provider", False, "the provider is `mock`: set GTM_LLM_PROVIDER=bedrock to use real Claude"
            )
        )
    elif not settings.allow_bedrock:
        checks.append(Check("provider", False, f"{BEDROCK_DISABLED}: it is the switch for real calls"))
    else:
        try:
            built = build_llm_client(settings) if client is None else client
            checks.append(Check("provider", True, "bedrock, and GTM_ALLOW_BEDROCK is set"))
        except LLMProviderError as error:
            checks.append(Check("provider", False, error.message))

    # The routes file, with each route's model (an account ID in an ARN masked).
    routes: ModelRoutes | None = None
    try:
        routes = load_model_routes(settings.models_file)
    except ModelRoutesError as error:
        checks.append(
            Check("routes", False, f"{error.detail}. Fix the file, or point GTM_MODELS_PATH at the right one")
        )
    if routes is not None:
        shown = ", ".join(
            f"{name} = {public_model_label(route.model)}" for name, route in sorted(routes.routes.items())
        )
        if WRITER_ROUTE not in routes.routes:
            checks.append(
                Check("routes", False, f"{settings.models_file.name} has no `{WRITER_ROUTE}` route")
            )
        else:
            checks.append(Check("routes", True, f"{settings.models_file.name}: {shown}"))
        region = routes.region or settings.aws_region
        client_name = CLIENT_CLASSES[routes.client]
        checks.append(Check("client", True, f"{client_name} (`client: {routes.client}`)"))
        if region:
            checks.append(Check("region", True, region))
        else:
            checks.append(
                Check("region", False, "no region: set `region` in the routes file or GTM_AWS_REGION")
            )
    else:
        region = settings.aws_region

    checks.append(_check_credentials(region, sts_client))

    called = False
    if call:
        if (
            built is None
            or routes is None
            or WRITER_ROUTE not in routes.routes
            or not all(c.ok for c in checks)
        ):
            checks.append(Check("model call", False, "not made: fix the failed checks above first"))
        else:
            called = True
            checks.append(_call_check(built, routes))
    return PreflightReport(checks, called)
