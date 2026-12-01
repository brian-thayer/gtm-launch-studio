"""Import every model module here so ``Base.metadata`` is complete wherever it is used (Alembic
autogenerate and its env.py import this package). A model that isn't imported here is invisible to
migrations."""

from gtm_studio.db.models.app_meta import AppMeta
from gtm_studio.db.models.audit import AuditEvent
from gtm_studio.db.models.identity import Role, User, UserRole
from gtm_studio.db.models.llm import LlmCall

__all__ = ["AppMeta", "AuditEvent", "LlmCall", "Role", "User", "UserRole"]
