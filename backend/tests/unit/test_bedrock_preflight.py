"""``gtm bedrock check`` (``run_preflight``) with a fake STS client and a ``MockLLM``: no network and no
credentials (invariant 8). It proves what the check says for each way the real path can be set up wrongly,
that it never prints an account ID or a session name, and that it makes no model call unless asked."""

from pathlib import Path
from typing import Any

import pytest
from botocore.exceptions import ClientError, NoCredentialsError, SSOTokenLoadError

from gtm_studio.adapters.llm import BEDROCK_DISABLED, MockLLM
from gtm_studio.adapters.llm.bedrock import SIGN_IN_MESSAGE
from gtm_studio.adapters.llm.preflight import Check, identity_name, run_preflight
from gtm_studio.domain.llm import LLMProviderError
from gtm_studio.settings import Settings

ACCOUNT = "123456789012"
ARN_PROFILE = f"arn:aws:bedrock:us-east-1:{ACCOUNT}:application-inference-profile/abc"
ROLE_ARN = f"arn:aws:sts::{ACCOUNT}:assumed-role/AWSReservedSSO_Writer_ab12cd/someone@example.test"
ROUTES = f"""\
client: legacy
region: us-east-1
routes:
  writer:
    model: {ARN_PROFILE}
    max_tokens: 4000
  smoke:
    model: anthropic.claude-haiku-5-5
    max_tokens: 1024
"""


class FakeSts:
    def __init__(self, outcome: dict[str, str] | Exception) -> None:
        self._outcome = outcome
        self.calls = 0

    def get_caller_identity(self) -> dict[str, str]:
        self.calls += 1
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome


@pytest.fixture
def routes_file(tmp_path: Path) -> Path:
    path = tmp_path / "models.local.yaml"
    path.write_text(ROUTES, encoding="utf-8")
    return path


def _settings(routes_file: Path, **changes: Any) -> Settings:
    fields: dict[str, Any] = {
        "env": "test",
        "llm_provider": "bedrock",
        "allow_bedrock": True,
        "models_path": routes_file,
    }
    return Settings(**{**fields, **changes})


def _by_name(checks: list[Check]) -> dict[str, Check]:
    return {check.name: check for check in checks}


def _everything(report_checks: list[Check]) -> str:
    return " ".join(f"{check.name} {check.detail}" for check in report_checks)


def test_a_working_setup_passes_every_check_shows_the_models_and_makes_no_call(routes_file: Path) -> None:
    sts = FakeSts({"Arn": ROLE_ARN, "Account": ACCOUNT})
    client = MockLLM()

    report = run_preflight(_settings(routes_file), client=client, sts_client=sts)

    assert report.ok and not report.called
    assert client.calls == []  # nothing was asked of a model
    checks = _by_name(report.checks)
    assert "bedrock" in checks["provider"].detail
    assert "writer = arn:aws:bedrock:us-east-1:************:application-inference-profile/abc" in (
        checks["routes"].detail
    )
    assert "smoke = anthropic.claude-haiku-5-5" in checks["routes"].detail
    assert "AnthropicBedrock " in checks["client"].detail and "legacy" in checks["client"].detail
    assert checks["region"].detail == "us-east-1"
    assert checks["credentials"].detail == "signed in as AWSReservedSSO_Writer_ab12cd"
    assert sts.calls == 1


def test_it_never_prints_an_account_id_or_the_session_name(routes_file: Path) -> None:
    report = run_preflight(
        _settings(routes_file), client=MockLLM(), sts_client=FakeSts({"Arn": ROLE_ARN, "Account": ACCOUNT})
    )

    text = _everything(report.checks)
    assert ACCOUNT not in text
    assert "someone@example.test" not in text


@pytest.mark.parametrize(
    ("arn", "name"),
    [
        (ROLE_ARN, "AWSReservedSSO_Writer_ab12cd"),
        (f"arn:aws:iam::{ACCOUNT}:user/team/avery", "avery"),
        (f"arn:aws:iam::{ACCOUNT}:role/BedrockUser", "BedrockUser"),
        (f"arn:aws:iam::{ACCOUNT}:root", "unknown"),
        ("not an arn", "unknown"),
    ],
)
def test_the_identity_is_the_role_or_user_name_and_nothing_more(arn: str, name: str) -> None:
    assert identity_name(arn) == name


def test_the_default_provider_is_mock_and_the_check_says_which_setting_to_change(routes_file: Path) -> None:
    report = run_preflight(_settings(routes_file, llm_provider="mock"), sts_client=FakeSts({"Arn": ROLE_ARN}))

    assert not report.ok
    provider = _by_name(report.checks)["provider"]
    assert not provider.ok
    assert "GTM_LLM_PROVIDER=bedrock" in provider.detail


def test_bedrock_without_the_allow_switch_names_the_switch(routes_file: Path) -> None:
    report = run_preflight(_settings(routes_file, allow_bedrock=False), sts_client=FakeSts({"Arn": ROLE_ARN}))

    provider = _by_name(report.checks)["provider"]
    assert not provider.ok
    assert BEDROCK_DISABLED in provider.detail


def test_a_missing_routes_file_names_the_file_and_the_setting(tmp_path: Path) -> None:
    missing = tmp_path / "nope.yaml"

    report = run_preflight(_settings(missing), client=MockLLM(), sts_client=FakeSts({"Arn": ROLE_ARN}))

    routes = _by_name(report.checks)["routes"]
    assert not routes.ok
    assert "nope.yaml" in routes.detail and "GTM_MODELS_PATH" in routes.detail


def test_a_routes_file_with_no_writer_route_fails(tmp_path: Path) -> None:
    path = tmp_path / "models.yaml"
    path.write_text(
        "routes:\n  smoke:\n    model: m\n    max_tokens: 10\nregion: us-east-1\n", encoding="utf-8"
    )

    report = run_preflight(_settings(path), client=MockLLM(), sts_client=FakeSts({"Arn": ROLE_ARN}))

    routes = _by_name(report.checks)["routes"]
    assert not routes.ok and "writer" in routes.detail


def test_no_region_anywhere_says_where_to_set_one(tmp_path: Path) -> None:
    path = tmp_path / "models.yaml"
    path.write_text("routes:\n  writer:\n    model: m\n    max_tokens: 10\n", encoding="utf-8")

    report = run_preflight(_settings(path), client=MockLLM(), sts_client=FakeSts({"Arn": ROLE_ARN}))

    region = _by_name(report.checks)["region"]
    assert not region.ok
    assert "GTM_AWS_REGION" in region.detail


@pytest.mark.parametrize(
    "error",
    [
        NoCredentialsError(),
        SSOTokenLoadError(error_msg="the token file is gone"),
        ClientError({"Error": {"Code": "ExpiredToken", "Message": "token has expired"}}, "GetCallerIdentity"),
    ],
    ids=["no credentials", "expired SSO token", "expired role token"],
)
def test_a_missing_or_expired_sign_in_says_to_run_aws_sso_login(routes_file: Path, error: Exception) -> None:
    report = run_preflight(_settings(routes_file), client=MockLLM(), sts_client=FakeSts(error))

    credentials = _by_name(report.checks)["credentials"]
    assert not report.ok and not credentials.ok
    assert credentials.detail == SIGN_IN_MESSAGE


def test_another_aws_refusal_is_named_by_its_code_without_its_text(routes_file: Path) -> None:
    error = ClientError({"Error": {"Code": "AccessDenied", "Message": f"account {ACCOUNT} says no"}}, "Op")

    report = run_preflight(_settings(routes_file), client=MockLLM(), sts_client=FakeSts(error))

    detail = _by_name(report.checks)["credentials"].detail
    assert "AccessDenied" in detail and ACCOUNT not in detail


def test_call_makes_exactly_one_tiny_call_on_the_writer_route(routes_file: Path) -> None:
    client = MockLLM()

    report = run_preflight(
        _settings(routes_file), call=True, client=client, sts_client=FakeSts({"Arn": ROLE_ARN})
    )

    assert report.ok and report.called
    (request,) = client.calls
    assert request.route == "writer"
    assert request.max_tokens == 1024  # the route allows 4000, the check asks for little
    assert request.effort == "low"
    assert "model call" in _by_name(report.checks)
    assert "answered" in _by_name(report.checks)["model call"].detail


def test_the_call_never_asks_for_more_than_the_route_allows(tmp_path: Path) -> None:
    path = tmp_path / "models.yaml"
    path.write_text(
        "region: us-east-1\nroutes:\n  writer:\n    model: m\n    max_tokens: 200\n", encoding="utf-8"
    )
    client = MockLLM()

    run_preflight(_settings(path), call=True, client=client, sts_client=FakeSts({"Arn": ROLE_ARN}))

    assert client.calls[0].max_tokens == 200


def test_a_failed_check_stops_the_call(routes_file: Path) -> None:
    client = MockLLM()

    report = run_preflight(
        _settings(routes_file), call=True, client=client, sts_client=FakeSts(NoCredentialsError())
    )

    assert not report.ok and not report.called
    assert client.calls == []
    assert "not made" in _by_name(report.checks)["model call"].detail


def test_a_failed_call_explains_itself_without_an_account_id(routes_file: Path) -> None:
    client = MockLLM.raising(LLMProviderError(f"Bedrock answered 403 (PermissionDeniedError) for {ACCOUNT}"))

    report = run_preflight(
        _settings(routes_file), call=True, client=client, sts_client=FakeSts({"Arn": ROLE_ARN})
    )

    call = _by_name(report.checks)["model call"]
    assert not report.ok and report.called and not call.ok
    assert ACCOUNT not in call.detail
    assert "<account>" in call.detail


def test_a_failed_call_hides_the_session_name_that_an_sso_denial_carries(routes_file: Path) -> None:
    """AWS names the caller as ``assumed-role/<role>/<session>``; an SSO session is often an email."""
    denial = f"arn:aws:sts::{ACCOUNT}:assumed-role/ReaderRole/person@example.com is not authorized"
    client = MockLLM.raising(LLMProviderError(f"Bedrock answered 403 (PermissionDeniedError): {denial}"))

    report = run_preflight(
        _settings(routes_file), call=True, client=client, sts_client=FakeSts({"Arn": ROLE_ARN})
    )

    call = _by_name(report.checks)["model call"]
    assert "person@example.com" not in call.detail and ACCOUNT not in call.detail
    assert (
        "assumed-role/ReaderRole/<session> is not authorized" in call.detail
    )  # the role stays: it is the fix
