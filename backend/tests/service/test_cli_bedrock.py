"""``gtm bedrock check`` through the real Typer app, with a fake STS client and no model: free by default, one
tiny call only with ``--call``, a non-zero exit that names the setting to change, and no account ID in what it
prints (invariant 8: nothing here reaches AWS)."""

from pathlib import Path
from typing import Any

import pytest
from botocore.exceptions import NoCredentialsError
from typer.testing import CliRunner

from gtm_studio.adapters.llm import MockLLM
from gtm_studio.adapters.llm import preflight as preflight_module
from gtm_studio.cli import app

runner = CliRunner()
ACCOUNT = "123456789012"
ROLE_ARN = f"arn:aws:sts::{ACCOUNT}:assumed-role/BedrockWriter/someone@example.test"


class FakeSts:
    def __init__(self, outcome: dict[str, str] | Exception) -> None:
        self._outcome = outcome

    def get_caller_identity(self) -> dict[str, str]:
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome


@pytest.fixture
def real_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MockLLM:
    """The settings of ``dev.ps1 -Llm bedrock``, over a private routes file and a ``MockLLM`` in place of the
    real client (the preflight builds a ``BedrockLLM`` otherwise, which is harmless until its first call)."""
    routes = tmp_path / "models.local.yaml"
    routes.write_text(
        "client: legacy\nregion: us-east-1\nroutes:\n  writer:\n"
        f"    model: arn:aws:bedrock:us-east-1:{ACCOUNT}:application-inference-profile/abc\n"
        "    max_tokens: 4000\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GTM_ENV", "test")
    monkeypatch.setenv("GTM_LLM_PROVIDER", "bedrock")
    monkeypatch.setenv("GTM_ALLOW_BEDROCK", "1")
    monkeypatch.setenv("GTM_MODELS_PATH", str(routes))
    client = MockLLM()
    monkeypatch.setattr(preflight_module, "build_llm_client", lambda _settings: client)
    monkeypatch.setattr(preflight_module, "_make_sts_client", lambda _region: FakeSts({"Arn": ROLE_ARN}))
    return client


def _run(*args: str) -> Any:
    return runner.invoke(app, ["bedrock", "check", *args])


def test_the_default_provider_is_mock_so_the_check_fails_and_says_what_to_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GTM_ENV", "test")
    monkeypatch.setattr(preflight_module, "_make_sts_client", lambda _region: FakeSts({"Arn": ROLE_ARN}))

    result = _run()

    assert result.exit_code == 1
    assert "FAIL  provider" in result.output
    assert "GTM_LLM_PROVIDER=bedrock" in result.output


def test_a_working_setup_passes_and_says_that_no_call_was_made(real_mode: MockLLM) -> None:
    result = _run()

    assert result.exit_code == 0, result.output
    assert "PASS  provider" in result.output
    assert "PASS  credentials: signed in as BedrockWriter" in result.output
    assert (
        "writer = arn:aws:bedrock:us-east-1:************:application-inference-profile/abc" in result.output
    )
    assert "No model call was made" in result.output
    assert real_mode.calls == []


def test_it_prints_neither_the_account_nor_the_session_name(real_mode: MockLLM) -> None:
    result = _run("--call")

    assert result.exit_code == 0, result.output
    assert ACCOUNT not in result.output
    assert "someone@example.test" not in result.output


def test_call_makes_one_tiny_call_and_says_so(real_mode: MockLLM) -> None:
    result = _run("--call")

    assert result.exit_code == 0, result.output
    assert len(real_mode.calls) == 1
    assert "PASS  model call" in result.output
    assert "one real call was made" in result.output


def test_a_missing_or_expired_sign_in_exits_1_and_says_to_run_aws_sso_login(
    real_mode: MockLLM, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(preflight_module, "_make_sts_client", lambda _region: FakeSts(NoCredentialsError()))

    result = _run("--call")

    assert result.exit_code == 1
    assert "FAIL  credentials" in result.output and "aws sso login" in result.output
    assert real_mode.calls == []  # a failed check never goes on to spend money


def test_bedrock_without_the_allow_switch_exits_1_and_names_it(
    real_mode: MockLLM, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GTM_ALLOW_BEDROCK")

    result = _run()

    assert result.exit_code == 1
    assert "GTM_ALLOW_BEDROCK" in result.output


def test_a_routes_file_that_is_not_there_exits_1_and_names_the_setting(
    real_mode: MockLLM, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("GTM_MODELS_PATH", str(tmp_path / "missing.yaml"))

    result = _run()

    assert result.exit_code == 1
    assert "missing.yaml" in result.output and "GTM_MODELS_PATH" in result.output
