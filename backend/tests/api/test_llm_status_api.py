"""``GET /api/llm/status`` and ``written_by`` on drafts (S46e). The status is the **worker's** word, read
from its heartbeat rows, so it must say "real" when a worker was started for real calls even though this API
process was started with the defaults. No test makes a real call: a fake client with a model name stands in
(invariant 8)."""

from collections.abc import Callable
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from gtm_studio.adapters.llm import MockLLM
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.llm import GenerationRequest, LLMResult
from gtm_studio.domain.workers import WorkerProvider
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.settings import Settings
from gtm_studio.worker.runner import run_worker

LoginAs = Callable[..., TestClient]
ARN = "arn:aws:bedrock:us-east-1:123456789012:application-inference-profile/abc"


class NamedModel:
    """Writes the mock's placeholder drafts but reports a model name, as a real client would. It says it is
    ``bedrock``, so the worker reports itself as real."""

    provider = "bedrock"

    def __init__(self, model: str) -> None:
        self._inner = MockLLM()
        self._model = model

    def generate(self, request: GenerationRequest) -> LLMResult:
        return self._inner.generate(request).model_copy(update={"model": self._model})


def _beat(
    uow_factory: UnitOfWorkFactory,
    worker_id: str,
    provider: WorkerProvider,
    label: str | None = None,
    *,
    seconds_ago: float = 1,
) -> None:
    now = utcnow()
    with uow_factory() as uow:
        uow.workers.beat(
            worker_id,
            provider,
            label,
            started_at=now - timedelta(minutes=5),
            at=now - timedelta(seconds=seconds_ago),
        )


def _solution(client: TestClient) -> str:
    created = client.post("/api/solutions", json={"name": "Recording pause"})
    assert created.status_code == 201, created.text
    solution_id: str = created.json()["id"]
    assert (
        client.post(f"/api/solutions/{solution_id}/notes", json={"text": "Agents can pause."}).status_code
        == 201
    )
    assert client.put(f"/api/solutions/{solution_id}/tier", json={"tier_key": "tier_big"}).status_code == 200
    return solution_id


# ----------------------------------------------------------------------------------- the status
def test_the_status_needs_a_session(client: TestClient) -> None:
    assert client.get("/api/llm/status").status_code == 401


def test_with_no_worker_the_status_says_none_and_never_seen(login_as: LoginAs) -> None:
    response = login_as("viewer").get("/api/llm/status")  # any signed-in person may ask

    assert response.status_code == 200
    assert response.json() == {"mode": "none", "model_label": None, "last_seen_at": None}


def test_a_mock_worker_is_mock(login_as: LoginAs, uow_factory: UnitOfWorkFactory) -> None:
    _beat(uow_factory, "w1", "mock")

    body = login_as("pmm").get("/api/llm/status").json()

    assert (body["mode"], body["model_label"]) == ("mock", None)
    assert body["last_seen_at"] is not None


def test_a_real_worker_is_bedrock_and_names_its_model_even_though_this_api_runs_the_defaults(
    login_as: LoginAs, uow_factory: UnitOfWorkFactory, settings: Settings
) -> None:
    assert settings.llm_provider == "mock" and not settings.allow_bedrock  # the API process's own settings
    _beat(
        uow_factory,
        "w1",
        "bedrock",
        "arn:aws:bedrock:us-east-1:************:application-inference-profile/abc",
    )

    body = login_as("pmm").get("/api/llm/status").json()

    assert body["mode"] == "bedrock"
    assert body["model_label"] == "arn:aws:bedrock:us-east-1:************:application-inference-profile/abc"
    assert "123456789012" not in str(body)


def test_a_worker_not_seen_for_thirty_seconds_is_no_worker(
    login_as: LoginAs, uow_factory: UnitOfWorkFactory
) -> None:
    _beat(uow_factory, "w1", "bedrock", "m", seconds_ago=45)

    body = login_as("pmm").get("/api/llm/status").json()

    assert (body["mode"], body["model_label"]) == ("none", None)
    assert body["last_seen_at"] is not None


def test_workers_that_disagree_are_mixed(login_as: LoginAs, uow_factory: UnitOfWorkFactory) -> None:
    _beat(uow_factory, "w1", "mock")
    _beat(uow_factory, "w2", "bedrock", "m")

    body = login_as("pmm").get("/api/llm/status").json()

    assert (body["mode"], body["model_label"]) == ("mixed", None)


def test_asking_for_the_status_writes_nothing_and_audits_nothing(
    login_as: LoginAs, migrated_engine: Engine, uow_factory: UnitOfWorkFactory
) -> None:
    _beat(uow_factory, "w1", "mock")
    pmm = login_as("pmm")
    with migrated_engine.connect() as conn:
        events = conn.execute(text("SELECT count(*) FROM audit_events")).scalar_one()

    for _ in range(3):
        assert pmm.get("/api/llm/status").status_code == 200

    with migrated_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM audit_events")).scalar_one() == events
        assert conn.execute(text("SELECT count(*) FROM jobs")).scalar_one() == 0


# ---------------------------------------------------------------------------------- written_by
def test_a_mock_draft_says_it_is_placeholder_text(login_as: LoginAs, settings: Settings) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm)
    assert pmm.post(f"/api/solutions/{solution_id}/generate", json={}).status_code == 202
    run_worker(settings, llm_client=MockLLM(), once=True)

    (asset,) = [
        a for a in pmm.get(f"/api/solutions/{solution_id}/assets").json() if a["asset_key"] == "brief"
    ]
    detail = pmm.get(f"/api/solutions/{solution_id}/assets/brief").json()

    assert asset["written_by"] == {"kind": "mock", "label": "mock"}
    assert asset["latest"]["written_by"] == {"kind": "mock", "label": "mock"}
    assert detail["asset"]["written_by"] == {"kind": "mock", "label": "mock"}


def test_a_draft_a_model_wrote_names_the_model_with_an_account_id_masked(
    login_as: LoginAs, settings: Settings
) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm)
    assert pmm.post(f"/api/solutions/{solution_id}/generate", json={}).status_code == 202
    run_worker(settings, llm_client=NamedModel(ARN), once=True)

    detail = pmm.get(f"/api/solutions/{solution_id}/assets/brief").json()

    written_by = detail["asset"]["written_by"]
    assert written_by == {
        "kind": "model",
        "label": "arn:aws:bedrock:us-east-1:************:application-inference-profile/abc",
    }
    assert "123456789012" not in str(detail)


def test_each_version_says_who_wrote_it_so_a_mock_draft_and_a_real_one_can_be_told_apart(
    login_as: LoginAs, settings: Settings
) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm)
    assert pmm.post(f"/api/solutions/{solution_id}/generate", json={}).status_code == 202
    for _ in range(3):  # the queue is oldest first: run every queued job, the extra runs find nothing
        run_worker(settings, llm_client=MockLLM(), once=True)
    assert (
        pmm.post(
            f"/api/solutions/{solution_id}/generate", json={"asset_keys": ["brief"], "regenerate": True}
        ).status_code
        == 202
    )
    run_worker(settings, llm_client=NamedModel("anthropic.claude-test"), once=True)

    detail = pmm.get(f"/api/solutions/{solution_id}/assets/brief").json()

    assert detail["asset"]["written_by"] == {"kind": "model", "label": "anthropic.claude-test"}
    assert [v["written_by"]["kind"] for v in detail["older_versions"]] == ["mock"]


def test_a_draft_with_no_logged_call_has_no_author(
    login_as: LoginAs, settings: Settings, migrated_engine: Engine
) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm)
    assert pmm.post(f"/api/solutions/{solution_id}/generate", json={}).status_code == 202
    run_worker(settings, llm_client=MockLLM(), once=True)
    with migrated_engine.begin() as conn:  # the log write is allowed to fail: simulate a draft without a row
        conn.execute(text("UPDATE asset_versions SET llm_call_id = NULL"))

    detail = pmm.get(f"/api/solutions/{solution_id}/assets/brief").json()

    assert detail["asset"]["written_by"] is None
