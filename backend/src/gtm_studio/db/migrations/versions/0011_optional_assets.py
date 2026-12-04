"""solution_optional_assets: a person's opt-in to an optional asset, per solution (S32b).

Revision ID: 0011_optional_assets
Revises: 0010_profile_source
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_optional_assets"
down_revision: str | None = "0010_profile_source"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "solution_optional_assets",
        sa.Column("solution_id", sa.String(length=36), nullable=False),
        sa.Column("asset_key", sa.String(length=100), nullable=False),
        sa.Column("opted_in", sa.Boolean(), nullable=False),
        sa.Column("set_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(
            ["set_by_user_id"], ["users.id"], name=op.f("fk_solution_optional_assets_set_by_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["solution_id"], ["solutions.id"], name=op.f("fk_solution_optional_assets_solution_id_solutions")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_solution_optional_assets")),
        sa.UniqueConstraint(
            "solution_id", "asset_key", name="uq_solution_optional_assets_solution_id_asset_key"
        ),
    )


def downgrade() -> None:
    op.drop_table("solution_optional_assets")
