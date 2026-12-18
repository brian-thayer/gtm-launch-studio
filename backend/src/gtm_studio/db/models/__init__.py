"""Import every model module here so ``Base.metadata`` is complete wherever it is used (Alembic
autogenerate and its env.py import this package). A model that isn't imported here is invisible to
migrations."""

from gtm_studio.db.models.aha import AhaImport, AhaImportSolution, AhaUpload
from gtm_studio.db.models.app_meta import AppMeta
from gtm_studio.db.models.asset import Asset, AssetVersion
from gtm_studio.db.models.audit import AuditEvent
from gtm_studio.db.models.identity import Role, User, UserRole
from gtm_studio.db.models.job import Job
from gtm_studio.db.models.launch import Launch, LaunchAlias, LaunchMember
from gtm_studio.db.models.llm import LlmCall
from gtm_studio.db.models.review import AssetDeferral, AssetReview
from gtm_studio.db.models.solution import (
    ContextSnapshot,
    ContextSource,
    Fact,
    FactVersion,
    SnapshotFact,
    Solution,
    SolutionOptionalAsset,
)
from gtm_studio.db.models.worker import WorkerHeartbeat

__all__ = [
    "AhaImport",
    "AhaImportSolution",
    "AhaUpload",
    "AppMeta",
    "Asset",
    "AssetDeferral",
    "AssetReview",
    "AssetVersion",
    "AuditEvent",
    "ContextSnapshot",
    "ContextSource",
    "Fact",
    "FactVersion",
    "Job",
    "Launch",
    "LaunchAlias",
    "LaunchMember",
    "LlmCall",
    "Role",
    "SnapshotFact",
    "Solution",
    "SolutionOptionalAsset",
    "User",
    "UserRole",
    "WorkerHeartbeat",
]
