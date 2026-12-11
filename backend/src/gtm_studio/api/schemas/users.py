"""Response model for ``GET /api/users``."""

from pydantic import BaseModel, Field

from gtm_studio.services.directory import DirectoryEntry


class UserResponse(BaseModel):
    id: str
    display_name: str
    role_labels: list[str]
    email: str | None = Field(description="Only for a person with `user:admin`; null for everyone else.")

    @classmethod
    def from_entry(cls, entry: DirectoryEntry) -> "UserResponse":
        return cls(
            id=entry.id,
            display_name=entry.display_name,
            role_labels=list(entry.role_labels),
            email=entry.email,
        )
