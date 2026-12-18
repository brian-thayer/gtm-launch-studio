"""``GET /api/llm/status``: whether drafting is mock or real, and whether a worker is running (S46e)."""

from datetime import datetime

from pydantic import BaseModel, Field

from gtm_studio.domain.workers import LlmMode, LlmStatus


class LlmStatusResponse(BaseModel):
    mode: LlmMode = Field(
        description="What a draft queued now would use, as the running worker reports it. `mock`: "
        "placeholder text, free. `bedrock`: Claude on Amazon Bedrock, which costs money. `none`: no worker "
        "is running, so queued drafts wait. `mixed`: the running workers disagree."
    )
    model_label: str | None = Field(
        description="The writer's model when `mode` is `bedrock` (an account ID in an ARN is masked). "
        "Null otherwise."
    )
    last_seen_at: datetime | None = Field(
        description="When the newest worker reported in. With `none`, when one last did; null if none "
        "ever has."
    )

    @classmethod
    def from_status(cls, status: LlmStatus) -> "LlmStatusResponse":
        return cls(mode=status.mode, model_label=status.model_label, last_seen_at=status.last_seen_at)
