"""Request and response models for ``/api/launches`` and ``PUT /api/solutions/{id}/launch``."""

from datetime import date, datetime

from pydantic import BaseModel, Field

from gtm_studio.domain.launch import ALIAS_MAX_CHARS, Launch, LaunchAlias, MemberRole, MemberView
from gtm_studio.domain.launch_naming import NameWarning, WarningCode
from gtm_studio.domain.solution import DESCRIPTION_MAX_CHARS, NAME_MAX_CHARS
from gtm_studio.services.launches import LaunchDetail


class LaunchCreate(BaseModel):
    name: str = Field(min_length=1, max_length=NAME_MAX_CHARS)
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX_CHARS)
    target_date: date | None = None


class LaunchRename(BaseModel):
    name: str = Field(min_length=1, max_length=NAME_MAX_CHARS)


class MemberAdd(BaseModel):
    user_id: str = Field(min_length=1, max_length=36)
    role: MemberRole = Field(
        default="member", description="`owner` manages the launch; `member` works on its solutions."
    )


class AliasAdd(BaseModel):
    aha_value: str = Field(
        min_length=1,
        max_length=ALIAS_MAX_CHARS,
        description="How the launch is written in an Aha! export, for the next import to recognise.",
    )


class SolutionLaunchSet(BaseModel):
    launch_id: str | None = Field(
        max_length=36, description="The launch to put the solution in, or null to take it out of its launch."
    )


class NameWarningResponse(BaseModel):
    code: WarningCode
    message: str
    launch_id: str | None = Field(description="The launch a `near_match` resembles.")

    @classmethod
    def from_warning(cls, warning: NameWarning) -> "NameWarningResponse":
        return cls(code=warning.code, message=warning.message, launch_id=warning.launch_id)


class LaunchResponse(BaseModel):
    id: str
    name: str
    description: str | None
    target_date: date | None
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None

    @classmethod
    def from_launch(cls, launch: Launch) -> "LaunchResponse":
        return cls(
            id=launch.id,
            name=launch.name,
            description=launch.description,
            target_date=launch.target_date,
            created_by_user_id=launch.created_by_user_id,
            created_at=launch.created_at,
            updated_at=launch.updated_at,
            archived_at=launch.archived_at,
        )


class LaunchCreated(BaseModel):
    launch: LaunchResponse
    warnings: list[NameWarningResponse]


class MemberResponse(BaseModel):
    id: str = Field(description="The user's ID.")
    display_name: str
    role_labels: list[str] = Field(description="The labels of the roles the person holds in the app.")
    role: MemberRole

    @classmethod
    def from_view(cls, view: MemberView) -> "MemberResponse":
        return cls(
            id=view.user_id,
            display_name=view.display_name,
            role_labels=list(view.role_labels),
            role=view.role,
        )


class AliasResponse(BaseModel):
    id: str
    aha_value: str

    @classmethod
    def from_alias(cls, alias: LaunchAlias) -> "AliasResponse":
        return cls(id=alias.id, aha_value=alias.aha_value)


class LaunchDetailResponse(BaseModel):
    launch: LaunchResponse
    members: list[MemberResponse]
    aliases: list[AliasResponse]
    name_warnings: list[NameWarningResponse]

    @classmethod
    def from_detail(cls, detail: LaunchDetail) -> "LaunchDetailResponse":
        return cls(
            launch=LaunchResponse.from_launch(detail.launch),
            members=[MemberResponse.from_view(member) for member in detail.members],
            aliases=[AliasResponse.from_alias(alias) for alias in detail.aliases],
            name_warnings=[NameWarningResponse.from_warning(w) for w in detail.name_warnings],
        )
