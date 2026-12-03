import json
import logging
from pathlib import Path

import pytest
import structlog
from fastapi import FastAPI
from sqlalchemy import Engine
from typer.testing import CliRunner

from gtm_studio import __version__, cli
from gtm_studio.cli import app
from gtm_studio.settings import Settings

runner_cli = CliRunner()


def test_version() -> None:
    result = runner_cli.invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == __version__ == "0.1.0"


def test_no_arguments_prints_help() -> None:
    result = runner_cli.invoke(app, [])
    assert "openapi" in result.output
    assert "worker" in result.output


def test_openapi_is_valid_json_with_health_route() -> None:
    result = runner_cli.invoke(app, ["openapi"])
    assert result.exit_code == 0
    schema = json.loads(result.stdout)
    assert "/api/health" in schema["paths"]
    assert schema["info"]["version"] == __version__


def test_openapi_output_is_canonical() -> None:
    """Sorted keys, LF endings and one trailing newline, so the committed file never churns."""
    raw = runner_cli.invoke(app, ["openapi"]).stdout_bytes
    assert raw.endswith(b"}\n")
    assert not raw.endswith(b"\n\n")
    assert b"\r" not in raw
    parsed = json.loads(raw)
    assert raw.decode("ascii") == json.dumps(parsed, indent=2, sort_keys=True) + "\n"


def test_openapi_ignores_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    baseline = runner_cli.invoke(app, ["openapi"]).stdout
    monkeypatch.setenv("GTM_ENV", "production")
    monkeypatch.setenv("GTM_LOG_LEVEL", "nonsense")
    assert runner_cli.invoke(app, ["openapi"]).stdout == baseline


def test_openapi_stdout_stays_json_with_logging_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    """structlog's default writes to stdout, where `gtm openapi > frontend/openapi.json` puts the schema.
    Even a log line emitted while the command runs must go to stderr."""
    real_create_app = cli.create_app

    def noisy_create_app(settings: Settings) -> FastAPI:
        structlog.get_logger().warning("stray log line")
        logging.getLogger("some.library").warning("stray stdlib line")
        return real_create_app(settings)

    monkeypatch.setattr(cli, "create_app", noisy_create_app)
    assert not structlog.is_configured()
    result = runner_cli.invoke(app, ["openapi"])
    assert result.exit_code == 0
    assert json.loads(result.stdout)["info"]["title"] == "GTM Launch Studio"  # not corrupted
    assert "stray log line" in result.stderr
    assert "stray stdlib line" in result.stderr
    assert structlog.is_configured()  # the Typer callback did it


@pytest.mark.usefixtures("hosted_env")
def test_commands_configure_logging_from_the_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GTM_ENV", "production")
    monkeypatch.setattr(cli, "_require_migrated", lambda _settings: None)

    def logs_once(_settings: Settings, *, once: bool) -> None:
        structlog.get_logger().info("worker test line")

    monkeypatch.setattr(cli, "run_worker", logs_once)
    result = runner_cli.invoke(app, ["worker", "--once"])
    assert result.exit_code == 0
    [line] = [json.loads(entry) for entry in result.stderr.splitlines()]  # JSON outside dev
    assert line["event"] == "worker test line"


def test_operation_ids_are_tag_and_function_name() -> None:
    schema = json.loads(runner_cli.invoke(app, ["openapi"]).stdout)
    assert schema["paths"]["/api/health"]["get"]["operationId"] == "health_health"


def test_worker_once_with_an_empty_queue_exits_zero(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, migrated_engine: Engine
) -> None:
    monkeypatch.setenv("GTM_ENV", "test")
    monkeypatch.setenv("GTM_DB_URL", settings.db_url)
    monkeypatch.setenv("GTM_CATALOG_DIR", str(settings.catalog_dir))
    result = runner_cli.invoke(app, ["worker", "--once"])
    assert result.exit_code == 0, result.output
    assert result.stdout == ""  # stdout is for command output


def test_worker_refuses_a_database_that_is_not_migrated(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    monkeypatch.setenv("GTM_DB_URL", settings.db_url)
    result = runner_cli.invoke(app, ["worker", "--once"])
    assert result.exit_code == 1
    assert "gtm db upgrade" in result.stderr


def test_ctrl_c_stops_the_worker_cleanly_and_says_so_on_stderr(monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupted(_settings: Settings, *, once: bool) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_require_migrated", lambda _settings: None)
    monkeypatch.setattr(cli, "run_worker", interrupted)
    result = runner_cli.invoke(app, ["worker"])
    assert result.exit_code == 0
    assert result.stdout == ""
    assert "worker stopped" in result.stderr


def test_worker_reports_a_catalog_with_errors_and_a_refused_provider(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, migrated_engine: Engine, catalog_min_copy: Path
) -> None:
    monkeypatch.setenv("GTM_DB_URL", settings.db_url)
    (catalog_min_copy / "tiers.yaml").write_text("tiers: []\nnot_a_key: 1\n", encoding="utf-8")
    monkeypatch.setenv("GTM_CATALOG_DIR", str(catalog_min_copy))
    broken = runner_cli.invoke(app, ["worker", "--once"])
    assert broken.exit_code == 1 and "gtm catalog validate" in broken.stderr

    monkeypatch.setenv("GTM_CATALOG_DIR", str(settings.catalog_dir))
    monkeypatch.setenv("GTM_LLM_PROVIDER", "bedrock")  # without GTM_ALLOW_BEDROCK
    refused = runner_cli.invoke(app, ["worker", "--once"])
    assert refused.exit_code == 1 and "GTM_ALLOW_BEDROCK" in refused.stderr
