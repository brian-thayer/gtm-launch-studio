"""``gtm seed demo-launch`` (S46a): the command around ``DemoLaunchSeeder``. It refuses production, needs a
migrated database and the dev users, is idempotent, and with ``--draft`` only queues jobs."""

from pathlib import Path

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from gtm_studio.cli import app
from gtm_studio.db.models.job import Job
from gtm_studio.settings import REPO_ROOT, Settings

runner = CliRunner()


@pytest.fixture(autouse=True)
def _point_the_cli_at_the_test_database(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GTM_ENV", "test")
    monkeypatch.setenv("GTM_DB_URL", settings.db_url)
    monkeypatch.setenv("GTM_STORAGE_DIR", str(settings.storage_dir))
    monkeypatch.setenv("GTM_CATALOG_DIR", str(REPO_ROOT / "fixtures" / "demo" / "catalog"))


def _jobs(db_session: Session) -> int:
    db_session.expire_all()
    return db_session.scalar(select(func.count()).select_from(Job)) or 0


def test_seed_demo_launch_is_idempotent(migrated_engine: Engine, db_session: Session) -> None:
    assert runner.invoke(app, ["seed", "dev-users"]).exit_code == 0

    first = runner.invoke(app, ["seed", "demo-launch"])
    assert first.exit_code == 0, first.output
    assert (
        "demo launch: 3 launches created, 6 solutions in 3 launches (Demo pilot 2099, R1.2099, R2.2099), "
        "2 rows skipped, 9 team members added, 3 tiers set"
    ) in first.output
    assert "queued" not in first.output
    assert _jobs(db_session) == 0  # it drafts nothing by default

    second = runner.invoke(app, ["seed", "demo-launch"])
    assert second.exit_code == 0, second.output
    assert (
        "demo launch: 0 launches created, 6 solutions in 3 launches (Demo pilot 2099, R1.2099, R2.2099), "
        "2 rows skipped, 0 team members added, 0 tiers set"
    ) in second.output


def test_seed_demo_launch_draft_only_queues_and_a_second_run_queues_nothing(
    migrated_engine: Engine, db_session: Session
) -> None:
    assert runner.invoke(app, ["seed", "dev-users"]).exit_code == 0

    first = runner.invoke(app, ["seed", "demo-launch", "--draft"])
    assert first.exit_code == 0, first.output
    queued = _jobs(db_session)
    assert queued > 20
    assert f"queued {queued} drafts: run `gtm worker` to write them" in first.output

    second = runner.invoke(app, ["seed", "demo-launch", "--draft"])
    assert second.exit_code == 0, second.output
    assert "queued 0 drafts" in second.output
    assert _jobs(db_session) == queued


@pytest.mark.usefixtures("hosted_env")
def test_seed_demo_launch_refuses_production(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GTM_ENV", "production")
    result = runner.invoke(app, ["seed", "demo-launch"])
    assert result.exit_code == 1
    assert "production" in result.output


def test_seed_demo_launch_needs_a_migrated_database() -> None:
    result = runner.invoke(app, ["seed", "demo-launch"])
    assert result.exit_code == 1
    assert "gtm db upgrade" in result.output


def test_seed_demo_launch_without_the_dev_users_says_what_to_run(migrated_engine: Engine) -> None:
    result = runner.invoke(app, ["seed", "demo-launch"])
    assert result.exit_code == 1
    assert "no active user has the email priya.pmm@example.test" in result.output
    assert "gtm seed dev-users" in result.output
    assert "Traceback" not in result.output


def test_seed_demo_launch_reports_a_missing_file_without_a_traceback(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    result = runner.invoke(app, ["seed", "demo-launch", "--file", str(tmp_path / "missing.xlsx")])
    assert result.exit_code == 1
    assert "can't read" in result.output
    assert "Traceback" not in result.output
