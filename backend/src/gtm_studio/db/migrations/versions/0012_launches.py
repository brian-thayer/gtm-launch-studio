"""launches, launch_members, launch_aliases and solutions.launch_id (S16b, ADR-0010).

Revision ID: 0012_launches
Revises: 0011_optional_assets
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_launches"
down_revision: str | None = "0011_optional_assets"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "launches",
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("target_date", sa.String(length=10), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["archived_by_user_id"], ["users.id"], name=op.f("fk_launches_archived_by_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], name=op.f("fk_launches_created_by_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_launches")),
    )
    op.create_table(
        "launch_aliases",
        sa.Column("launch_id", sa.String(length=36), nullable=False),
        sa.Column("aha_value", sa.String(length=200), nullable=False),
        sa.Column("normalized", sa.String(length=200), nullable=False),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], name=op.f("fk_launch_aliases_created_by_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["launch_id"], ["launches.id"], name=op.f("fk_launch_aliases_launch_id_launches")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_launch_aliases")),
        sa.UniqueConstraint("normalized", name="uq_launch_aliases_normalized"),
    )
    op.create_index(op.f("ix_launch_aliases_launch_id"), "launch_aliases", ["launch_id"], unique=False)
    op.create_table(
        "launch_members",
        sa.Column("launch_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("role", sa.String(length=10), nullable=False),
        sa.Column("added_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(
            ["added_by_user_id"], ["users.id"], name=op.f("fk_launch_members_added_by_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["launch_id"], ["launches.id"], name=op.f("fk_launch_members_launch_id_launches")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_launch_members_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_launch_members")),
        sa.UniqueConstraint("launch_id", "user_id", name="uq_launch_members_launch_id_user_id"),
    )
    op.create_index(op.f("ix_launch_members_user_id"), "launch_members", ["user_id"], unique=False)
    # solutions is referenced by most tables, so this copy-and-rename needs foreign keys off (env.py).
    with op.batch_alter_table("solutions") as batch_op:
        batch_op.add_column(sa.Column("launch_id", sa.String(length=36), nullable=True))
        batch_op.create_index(batch_op.f("ix_solutions_launch_id"), ["launch_id"], unique=False)
        batch_op.create_foreign_key(
            batch_op.f("fk_solutions_launch_id_launches"), "launches", ["launch_id"], ["id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("solutions") as batch_op:
        batch_op.drop_constraint(batch_op.f("fk_solutions_launch_id_launches"), type_="foreignkey")
        batch_op.drop_index(batch_op.f("ix_solutions_launch_id"))
        batch_op.drop_column("launch_id")
    op.drop_index(op.f("ix_launch_members_user_id"), table_name="launch_members")
    op.drop_table("launch_members")
    op.drop_index(op.f("ix_launch_aliases_launch_id"), table_name="launch_aliases")
    op.drop_table("launch_aliases")
    op.drop_table("launches")
