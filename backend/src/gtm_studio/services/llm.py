"""Asking the model, and keeping a token-count row for every call (ADR-0007).

The client runs **outside** any open transaction (a call takes seconds, and a held SQLite write lock would
stall everyone), then the outcome is recorded in a unit of work of its own. ``llm_calls`` is a cost log, not
an audit trail: a state change that follows a draft is audited by the service that makes it. Only the
prompt's hash is stored, never its text (backend/CLAUDE.md).
"""

import time
from dataclasses import dataclass

import structlog

from gtm_studio.domain.identity import Actor
from gtm_studio.domain.llm import (
    GenerationRequest,
    LlmCallRecord,
    LlmCallStatus,
    LLMError,
    LLMRefusalError,
    LLMResult,
    LLMTruncatedError,
    Usage,
    prompt_hash,
)
from gtm_studio.services.ports import LLMClient, UnitOfWorkFactory

log = structlog.get_logger()

UNKNOWN_MODEL = "unknown"  # a failed call may never have learned which model it reached


@dataclass(frozen=True)
class RecordedResult:
    """A finished call and the ID of its ``llm_calls`` row (None when the row could not be written)."""

    result: LLMResult
    call_id: str | None


class LlmService:
    def __init__(self, client: LLMClient, uow_factory: UnitOfWorkFactory) -> None:
        self._client = client
        self._uow_factory = uow_factory

    def generate(
        self,
        actor: Actor | None,
        request: GenerationRequest,
        *,
        job_id: str | None = None,
        catalog_version: str | None = None,
    ) -> LLMResult:
        """``generate_recorded`` without the row's ID."""
        return self.generate_recorded(actor, request, job_id=job_id, catalog_version=catalog_version).result

    def generate_recorded(
        self,
        actor: Actor | None,
        request: GenerationRequest,
        *,
        job_id: str | None = None,
        catalog_version: str | None = None,
    ) -> RecordedResult:
        """Run ``request`` and record the call, whatever its outcome. A refusal, a truncation or a provider
        failure is recorded and then **re-raised** as the typed error the client raised. ``actor`` is None
        for a call no signed-in person made (a background job without a user)."""
        digest = prompt_hash(request)
        started = time.perf_counter()
        try:
            result = self._client.generate(request)
        except LLMError as error:
            elapsed_ms = round((time.perf_counter() - started) * 1000)
            self._record(
                LlmCallRecord(
                    user_id=actor.id if actor else None,
                    job_id=job_id,
                    purpose=request.purpose,
                    route=request.route,
                    model=error.model or UNKNOWN_MODEL,
                    status=_status_of(error),
                    usage=error.usage or Usage(input_tokens=0, output_tokens=0),
                    latency_ms=elapsed_ms,
                    provider_request_id=error.request_id,
                    prompt_hash=digest,
                    catalog_version=catalog_version,
                )
            )
            raise
        call_id = self._record(
            LlmCallRecord(
                user_id=actor.id if actor else None,
                job_id=job_id,
                purpose=request.purpose,
                route=request.route,
                model=result.model,
                status="ok",
                usage=result.usage,
                latency_ms=result.latency_ms,
                provider_request_id=result.request_id,
                prompt_hash=digest,
                catalog_version=catalog_version,
            )
        )
        return RecordedResult(result, call_id)

    def _record(self, call: LlmCallRecord) -> str | None:
        """Write the row. A failure here is logged and swallowed: on the error path it must not hide the
        model's own error, and on the success path it must not throw away an answer that has been paid for."""
        try:
            with self._uow_factory() as uow:
                return uow.llm_calls.record(call)
        except Exception:
            log.exception("llm call not recorded", purpose=call.purpose, route=call.route, status=call.status)
            return None


def _status_of(error: LLMError) -> LlmCallStatus:
    if isinstance(error, LLMRefusalError):
        return "refusal"
    if isinstance(error, LLMTruncatedError):
        return "truncated"
    return "error"
