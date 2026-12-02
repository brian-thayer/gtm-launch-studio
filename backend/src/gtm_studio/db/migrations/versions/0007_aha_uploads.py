"""aha_uploads: which person uploaded which Aha! export (S17).

Revision ID: 0007_aha_uploads
Revises: 0006_solutions_context
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_aha_uploads"
down_revision: str | None = "0006_solutions_context"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "aha_uploads",
        sa.Column("blob_key", sa.String(length=255), nullable=False),
        sa.Column("filename", sa.String(length=200), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("uploaded_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(
            ["uploaded_by_user_id"], ["users.id"], name=op.f("fk_aha_uploads_uploaded_by_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_aha_uploads")),
        sa.UniqueConstraint("uploaded_by_user_id", "blob_key", name="uq_aha_uploads_user_blob"),
    )


def downgrade() -> None:
    op.drop_table("aha_uploads")
