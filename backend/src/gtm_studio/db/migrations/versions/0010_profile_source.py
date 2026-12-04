"""context_sources.created_by_user_id may be NULL: the system made a competitor profile source (S13c).

Revision ID: 0010_profile_source
Revises: 0009_jobs
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_profile_source"
down_revision: str | None = "0009_jobs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # fact_versions references context_sources, so this copy-and-rename needs foreign keys off (env.py).
    with op.batch_alter_table("context_sources") as batch_op:
        batch_op.alter_column("created_by_user_id", existing_type=sa.String(length=36), nullable=True)


def downgrade() -> None:
    # A source the system made has no user to restore: refuse rather than invent one.
    with op.batch_alter_table("context_sources") as batch_op:
        batch_op.alter_column("created_by_user_id", existing_type=sa.String(length=36), nullable=False)
