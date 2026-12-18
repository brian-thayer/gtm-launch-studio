"""``GET /api/llm/status``: the one place a screen learns whether drafting would be mock or real (S46e).

It reads the workers' own heartbeats, so it says what the **worker** will do, whatever the API was started
with. It writes nothing, audits nothing and calls no model.
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from gtm_studio.api.deps import WorkerStatusDep
from gtm_studio.api.schemas.llm import LlmStatusResponse
from gtm_studio.auth.deps import current_actor
from gtm_studio.domain.identity import Actor

router = APIRouter(prefix="/llm", tags=["llm"])


@router.get("/status", response_model=LlmStatusResponse)
def get_llm_status(
    _actor: Annotated[Actor, Depends(current_actor)], workers: WorkerStatusDep
) -> LlmStatusResponse:
    """Which model drafting will use: `mock`, `bedrock` (a real call that costs money), `none` (no worker is
    running, so drafts wait in the queue) or `mixed`. Any signed-in person may ask."""
    return LlmStatusResponse.from_status(workers.current())
