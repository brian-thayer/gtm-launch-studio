"""solutions, context sources, facts, fact versions and snapshots (ADR-0003, ADR-0007).

Revision ID: 0006_solutions_context
Revises: 0005_llm_calls
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_solutions_context"
down_revision: str | None = "0005_llm_calls"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "solutions",
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("tier_key", sa.String(length=100), nullable=True),
        sa.Column("tier_set_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("tier_set_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], name=op.f("fk_solutions_created_by_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["tier_set_by_user_id"], ["users.id"], name=op.f("fk_solutions_tier_set_by_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_solutions")),
    )
    op.create_table(
        "context_sources",
        sa.Column("solution_id", sa.String(length=36), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column("blob_key", sa.String(length=255), nullable=True),
        sa.Column("meta", sa.JSON(), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("removed_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], name=op.f("fk_context_sources_created_by_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["removed_by_user_id"], ["users.id"], name=op.f("fk_context_sources_removed_by_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["solution_id"], ["solutions.id"], name=op.f("fk_context_sources_solution_id_solutions")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_context_sources")),
        sa.UniqueConstraint("solution_id", "seq", name="uq_context_sources_solution_id_seq"),
    )
    op.create_table(
        "facts",
        sa.Column("solution_id", sa.String(length=36), nullable=False),
        sa.Column("keypath", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(
            ["solution_id"], ["solutions.id"], name=op.f("fk_facts_solution_id_solutions")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_facts")),
        sa.UniqueConstraint("solution_id", "keypath", name="uq_facts_solution_id_keypath"),
    )
    op.create_table(
        "fact_versions",
        sa.Column("fact_id", sa.String(length=36), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.String(length=36), nullable=False),
        sa.Column("label", sa.String(length=300), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("value_hash", sa.String(length=64), nullable=False),
        sa.Column("context_key", sa.String(length=100), nullable=True),
        sa.Column("confirmed", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(["fact_id"], ["facts.id"], name=op.f("fk_fact_versions_fact_id_facts")),
        sa.ForeignKeyConstraint(
            ["source_id"], ["context_sources.id"], name=op.f("fk_fact_versions_source_id_context_sources")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fact_versions")),
        sa.UniqueConstraint("fact_id", "version", name="uq_fact_versions_fact_id_version"),
    )
    op.create_index("ix_fact_versions_source_id", "fact_versions", ["source_id"], unique=False)
    op.create_table(
        "context_snapshots",
        sa.Column("solution_id", sa.String(length=36), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(
            ["solution_id"], ["solutions.id"], name=op.f("fk_context_snapshots_solution_id_solutions")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_context_snapshots")),
        sa.UniqueConstraint(
            "solution_id", "content_hash", name="uq_context_snapshots_solution_id_content_hash"
        ),
    )
    op.create_table(
        "snapshot_facts",
        sa.Column("snapshot_id", sa.String(length=36), nullable=False),
        sa.Column("fact_version_id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(
            ["fact_version_id"],
            ["fact_versions.id"],
            name=op.f("fk_snapshot_facts_fact_version_id_fact_versions"),
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["context_snapshots.id"],
            name=op.f("fk_snapshot_facts_snapshot_id_context_snapshots"),
        ),
        sa.PrimaryKeyConstraint("snapshot_id", "fact_version_id", name=op.f("pk_snapshot_facts")),
    )


def downgrade() -> None:
    op.drop_table("snapshot_facts")
    op.drop_table("context_snapshots")
    op.drop_index("ix_fact_versions_source_id", table_name="fact_versions")
    op.drop_table("fact_versions")
    op.drop_table("facts")
    op.drop_table("context_sources")
    op.drop_table("solutions")
