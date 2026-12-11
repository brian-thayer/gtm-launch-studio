"""Import records, the solutions each import handled, and fact tombstones (S17c, ADR-0010).

``aha_imports`` is one row per import that changed anything; ``aha_import_solutions`` is one row for each
solution it handled (created, updated or unchanged, where it was and is, and how many facts were added,
changed and retired). ``context_sources.import_id`` ties the source an import wrote to its record, so every
fact version it wrote can be traced to the import and the person. ``fact_versions.retired`` marks a
tombstone: the import found the fact gone from the row. ``fact_versions.replaces_version`` is the version
a new one replaced as a reader saw it, so a change report names the same "old" value the writer compared
with. Nothing is backfilled: sources written before this step belong to no import record, and their versions
replace nothing on record.

Revision ID: 0014_aha_imports
Revises: 0013_solution_aha_ids
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014_aha_imports"
down_revision: str | None = "0013_solution_aha_ids"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "aha_imports",
        sa.Column("upload_id", sa.String(length=36), nullable=False),
        sa.Column("sheet", sa.String(length=200), nullable=False),
        sa.Column("imported_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("summary", sa.JSON(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(
            ["imported_by_user_id"], ["users.id"], name=op.f("fk_aha_imports_imported_by_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["upload_id"], ["aha_uploads.id"], name=op.f("fk_aha_imports_upload_id_aha_uploads")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_aha_imports")),
    )
    with op.batch_alter_table("aha_imports") as batch_op:
        batch_op.create_index(batch_op.f("ix_aha_imports_at"), ["at"], unique=False)

    op.create_table(
        "aha_import_solutions",
        sa.Column("import_id", sa.String(length=36), nullable=False),
        sa.Column("solution_id", sa.String(length=36), nullable=False),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("launch_id", sa.String(length=36), nullable=True),
        sa.Column("from_launch_id", sa.String(length=36), nullable=True),
        sa.Column("moved", sa.Boolean(), nullable=False),
        sa.Column("facts_added", sa.Integer(), nullable=False),
        sa.Column("facts_changed", sa.Integer(), nullable=False),
        sa.Column("facts_retired", sa.Integer(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(
            ["from_launch_id"], ["launches.id"], name=op.f("fk_aha_import_solutions_from_launch_id_launches")
        ),
        sa.ForeignKeyConstraint(
            ["import_id"], ["aha_imports.id"], name=op.f("fk_aha_import_solutions_import_id_aha_imports")
        ),
        sa.ForeignKeyConstraint(
            ["launch_id"], ["launches.id"], name=op.f("fk_aha_import_solutions_launch_id_launches")
        ),
        sa.ForeignKeyConstraint(
            ["solution_id"], ["solutions.id"], name=op.f("fk_aha_import_solutions_solution_id_solutions")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_aha_import_solutions")),
        sa.UniqueConstraint("import_id", "solution_id", name="uq_aha_import_solutions_import_solution"),
    )
    with op.batch_alter_table("aha_import_solutions") as batch_op:
        batch_op.create_index(
            batch_op.f("ix_aha_import_solutions_from_launch_id"), ["from_launch_id"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_aha_import_solutions_launch_id"), ["launch_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_aha_import_solutions_solution_id"), ["solution_id"], unique=False
        )

    # context_sources and fact_versions are referenced by other tables, so these copy-and-rename batches
    # need foreign keys off on SQLite (env.py does that and checks the keys afterwards).
    with op.batch_alter_table("context_sources") as batch_op:
        batch_op.add_column(sa.Column("import_id", sa.String(length=36), nullable=True))
        batch_op.create_index(batch_op.f("ix_context_sources_import_id"), ["import_id"], unique=False)
        batch_op.create_foreign_key(
            batch_op.f("fk_context_sources_import_id_aha_imports"), "aha_imports", ["import_id"], ["id"]
        )
    with op.batch_alter_table("fact_versions") as batch_op:
        batch_op.add_column(sa.Column("retired", sa.Boolean(), server_default=sa.false(), nullable=False))
        batch_op.add_column(sa.Column("replaces_version", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("fact_versions") as batch_op:
        batch_op.drop_column("replaces_version")
        batch_op.drop_column("retired")
    with op.batch_alter_table("context_sources") as batch_op:
        batch_op.drop_constraint(batch_op.f("fk_context_sources_import_id_aha_imports"), type_="foreignkey")
        batch_op.drop_index(batch_op.f("ix_context_sources_import_id"))
        batch_op.drop_column("import_id")
    with op.batch_alter_table("aha_import_solutions") as batch_op:
        batch_op.drop_index(batch_op.f("ix_aha_import_solutions_solution_id"))
        batch_op.drop_index(batch_op.f("ix_aha_import_solutions_launch_id"))
        batch_op.drop_index(batch_op.f("ix_aha_import_solutions_from_launch_id"))
    op.drop_table("aha_import_solutions")
    with op.batch_alter_table("aha_imports") as batch_op:
        batch_op.drop_index(batch_op.f("ix_aha_imports_at"))
    op.drop_table("aha_imports")
