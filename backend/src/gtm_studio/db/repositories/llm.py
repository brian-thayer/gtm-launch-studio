"""SQLAlchemy implementation of the ``LlmCallRepository`` port (``services/ports.py``)."""

from sqlalchemy.orm import Session

from gtm_studio.db.models.llm import LlmCall
from gtm_studio.domain.llm import LlmCallRecord


class SqlLlmCallRepository:
    """Adds rows through the ``Session`` it is given. It flushes but never commits: the unit of work does."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def record(self, call: LlmCallRecord) -> None:
        self._session.add(
            LlmCall(
                user_id=call.user_id,
                job_id=call.job_id,
                purpose=call.purpose,
                route=call.route,
                model=call.model,
                status=call.status,
                input_tokens=call.usage.input_tokens,
                output_tokens=call.usage.output_tokens,
                cache_read_tokens=call.usage.cache_read_tokens,
                cache_write_tokens=call.usage.cache_write_tokens,
                latency_ms=call.latency_ms,
                provider_request_id=call.provider_request_id,
                prompt_hash=call.prompt_hash,
                catalog_version=call.catalog_version,
            )
        )
        self._session.flush()  # a bad row (an unknown user) fails here, not at commit
