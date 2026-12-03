from typing import Any

import pytest
from pydantic import BaseModel
from sqlalchemy import Engine, inspect, select
from sqlalchemy.orm import Session

from gtm_studio.adapters.llm.mock import MockLLM
from gtm_studio.db.models.llm import LlmCall
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.jobs import GENERATE_ASSET, NewJob
from gtm_studio.domain.llm import (
    GenerationRequest,
    LLMError,
    LLMProviderError,
    LLMRefusalError,
    LLMResult,
    LLMTruncatedError,
    PromptBlock,
    Usage,
    prompt_hash,
)
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.llm import LlmService
from gtm_studio.services.ports import UnitOfWorkFactory

PMM_ID = "00000000-0000-4000-8000-000000000003"
# Marker strings: if either ever reaches an llm_calls column, the "no text is stored" test finds it.
PROMPT_TEXT = "UNIQUE-PROMPT-TEXT-7f3a: the launch date is confidential"
ANSWER_TEXT = "UNIQUE-ANSWER-TEXT-91bc"


class Answer(BaseModel):
    text: str


def _request(user: str = PROMPT_TEXT) -> GenerationRequest:
    return GenerationRequest(
        purpose="positioning_brief",
        route="writer",
        effort="high",
        system_blocks=[PromptBlock(text="You write drafts.", cache=True)],
        user=user,
        output_model=Answer,
        max_tokens=500,
    )


def _rows(engine: Engine) -> list[LlmCall]:
    with Session(engine) as session:
        return list(session.scalars(select(LlmCall).order_by(LlmCall.created_at, LlmCall.id)))


def _pmm(uow_factory: UnitOfWorkFactory) -> Actor:
    actor = IdentityService(uow_factory).get_actor(PMM_ID)
    assert actor is not None
    return actor


class _ReportingClient:
    """A client whose result carries real-looking usage, a model, a latency and a request ID (the mock's own
    are estimates), to prove the service stores what the client reports."""

    def generate(self, request: GenerationRequest) -> LLMResult:
        return LLMResult(
            parsed=Answer(text=ANSWER_TEXT),
            usage=Usage(input_tokens=1200, output_tokens=340, cache_read_tokens=900, cache_write_tokens=50),
            model="anthropic.claude-test",
            stop_reason="end_turn",
            latency_ms=2100,
            request_id="req-abc",
        )


def test_a_successful_call_writes_one_row_with_the_token_counts(
    uow_factory: UnitOfWorkFactory, migrated_engine: Engine, seeded: SeedSummary
) -> None:
    request = _request()
    service = LlmService(MockLLM([Answer(text=ANSWER_TEXT)]), uow_factory)
    actor = _pmm(uow_factory)
    with uow_factory() as uow:  # llm_calls.job_id is a foreign key to jobs (S32)
        job = uow.jobs.add(NewJob(GENERATE_ASSET, {}, "llm-test-job", actor.id), at=utcnow())

    result = service.generate(actor, request, job_id=job.id, catalog_version="abc123def456")

    assert isinstance(result.parsed, Answer) and result.parsed.text == ANSWER_TEXT
    [row] = _rows(migrated_engine)
    assert (row.user_id, row.job_id, row.catalog_version) == (PMM_ID, job.id, "abc123def456")
    assert (row.purpose, row.route, row.model, row.status) == ("positioning_brief", "writer", "mock", "ok")
    assert (row.input_tokens, row.output_tokens) == (result.usage.input_tokens, result.usage.output_tokens)
    assert (row.cache_read_tokens, row.cache_write_tokens) == (0, 0)
    assert row.provider_request_id == "mock-1"
    assert row.prompt_hash == prompt_hash(request)
    assert row.created_at is not None and row.latency_ms == 0


def test_a_clients_usage_and_latency_are_stored_as_reported(
    uow_factory: UnitOfWorkFactory, migrated_engine: Engine
) -> None:
    LlmService(_ReportingClient(), uow_factory).generate(None, _request())

    [row] = _rows(migrated_engine)
    assert (row.input_tokens, row.output_tokens, row.cache_read_tokens, row.cache_write_tokens) == (
        1200,
        340,
        900,
        50,
    )
    assert (row.model, row.latency_ms, row.provider_request_id) == ("anthropic.claude-test", 2100, "req-abc")
    assert row.user_id is None and row.job_id is None and row.catalog_version is None


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (LLMRefusalError("declined"), "refusal"),
        (LLMTruncatedError("cut off"), "truncated"),
        (LLMProviderError("throttled"), "error"),
    ],
)
def test_a_failed_call_is_recorded_with_its_status_and_the_error_is_reraised(
    uow_factory: UnitOfWorkFactory, migrated_engine: Engine, error: LLMError, status: str
) -> None:
    service = LlmService(MockLLM([error]), uow_factory)

    with pytest.raises(type(error)) as raised:
        service.generate(None, _request())

    assert raised.value is error
    [row] = _rows(migrated_engine)
    assert row.status == status
    assert (row.input_tokens, row.output_tokens) == (0, 0)  # the client reported no usage
    assert row.model == "unknown" and row.provider_request_id is None
    assert row.latency_ms >= 0


def test_what_a_failed_call_cost_is_kept(uow_factory: UnitOfWorkFactory, migrated_engine: Engine) -> None:
    error = LLMTruncatedError(
        "cut off",
        usage=Usage(input_tokens=800, output_tokens=500),
        model="anthropic.claude-test",
        request_id="req-9",
    )

    with pytest.raises(LLMTruncatedError):
        LlmService(MockLLM([error]), uow_factory).generate(None, _request())

    [row] = _rows(migrated_engine)
    assert (row.status, row.input_tokens, row.output_tokens) == ("truncated", 800, 500)
    assert (row.model, row.provider_request_id) == ("anthropic.claude-test", "req-9")


def test_no_row_holds_prompt_or_answer_text(
    uow_factory: UnitOfWorkFactory, migrated_engine: Engine, seeded: SeedSummary
) -> None:
    service = LlmService(MockLLM([Answer(text=ANSWER_TEXT), LLMRefusalError(PROMPT_TEXT)]), uow_factory)
    service.generate(_pmm(uow_factory), _request())
    with pytest.raises(LLMRefusalError):
        service.generate(_pmm(uow_factory), _request())

    rows = _rows(migrated_engine)
    assert len(rows) == 2
    for row in rows:
        stored = [str(getattr(row, column.key)) for column in inspect(LlmCall).columns]
        assert not any("UNIQUE-" in value for value in stored), stored
        assert row.prompt_hash == prompt_hash(_request())


def test_the_client_runs_before_any_transaction_opens(uow_factory: UnitOfWorkFactory) -> None:
    """A call takes seconds: it must not hold a database transaction open meanwhile."""
    opened: list[str] = []

    def factory() -> Any:
        opened.append("uow")
        return uow_factory()

    seen_when_called: list[int] = []

    def responder(request: GenerationRequest) -> BaseModel:
        seen_when_called.append(len(opened))
        return Answer(text="x")

    LlmService(MockLLM(responder), factory).generate(None, _request())

    assert seen_when_called == [0]
    assert opened == ["uow"]  # one unit of work, for the record, afterwards


def test_a_failing_record_does_not_hide_the_original_error(uow_factory: UnitOfWorkFactory) -> None:
    def broken() -> Any:
        raise OSError("database is down")

    service = LlmService(MockLLM([LLMRefusalError("declined")]), broken)

    with pytest.raises(LLMRefusalError, match="declined"):
        service.generate(None, _request())


def test_a_failing_record_does_not_throw_away_a_paid_answer(uow_factory: UnitOfWorkFactory) -> None:
    def broken() -> Any:
        raise OSError("database is down")

    result = LlmService(MockLLM([Answer(text=ANSWER_TEXT)]), broken).generate(None, _request())

    assert isinstance(result.parsed, Answer) and result.parsed.text == ANSWER_TEXT


def test_an_unknown_user_is_not_recorded_and_not_fatal(
    uow_factory: UnitOfWorkFactory, migrated_engine: Engine
) -> None:
    """``llm_calls.user_id`` is a foreign key: a bad actor fails the insert, which is logged and swallowed."""
    ghost = Actor(id="no-such-user", email="x@example.test", display_name="Ghost", roles=frozenset())

    result = LlmService(MockLLM(), uow_factory).generate(ghost, _request())

    assert result.parsed is not None
    assert _rows(migrated_engine) == []
