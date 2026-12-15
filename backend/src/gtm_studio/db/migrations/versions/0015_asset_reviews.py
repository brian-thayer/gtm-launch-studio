"""asset_reviews: the append-only record of review decisions on draft versions (S36).

Revision ID: 0015_asset_reviews
Revises: 0014_aha_imports
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015_asset_reviews"
down_revision: str | None = "0014_aha_imports"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_APPEND_ONLY = "asset_reviews is append-only"


def upgrade() -> None:
    op.create_table(
        "asset_reviews",
        sa.Column("asset_version_id", sa.String(length=36), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("decision", sa.String(length=30), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column("reviewer_user_id", sa.String(length=36), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(
            ["asset_version_id"],
            ["asset_versions.id"],
            name=op.f("fk_asset_reviews_asset_version_id_asset_versions"),
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_user_id"], ["users.id"], name=op.f("fk_asset_reviews_reviewer_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_asset_reviews")),
        sa.UniqueConstraint("asset_version_id", "seq", name="uq_asset_reviews_asset_version_id_seq"),
    )
    # Append-only, as audit_events is: SQLite has no GRANT, so triggers refuse any UPDATE or DELETE. On
    # Postgres the application's database role gets `REVOKE UPDATE, DELETE ON asset_reviews`
    # (docs/hosting.md).
    if op.get_bind().dialect.name == "sqlite":
        for verb in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER asset_reviews_no_{verb.lower()} BEFORE {verb} ON asset_reviews "
                f"BEGIN SELECT RAISE(ABORT, '{_APPEND_ONLY}'); END"
            )


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS asset_reviews_no_update")
        op.execute("DROP TRIGGER IF EXISTS asset_reviews_no_delete")
    op.drop_table("asset_reviews")
