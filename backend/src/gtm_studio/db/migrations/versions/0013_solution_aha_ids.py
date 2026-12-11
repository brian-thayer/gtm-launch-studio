"""Aha! identifiers on solutions and asset versions (S17b, ADR-0010).

A solution imported from an Aha! export keeps the record's Solution ID and Solution reference #, each unique
(NULL for a solution made by hand: SQLite and Postgres both allow many NULLs in a unique column). Every new
asset version copies them, so a draft can be traced back to its Aha! record whatever happens to the solution
later. Nothing is backfilled: an existing solution stays unlinked until an import links it.

Revision ID: 0013_solution_aha_ids
Revises: 0012_launches
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_solution_aha_ids"
down_revision: str | None = "0012_launches"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # solutions is referenced by most tables, so this copy-and-rename needs foreign keys off (env.py).
    with op.batch_alter_table("solutions") as batch_op:
        batch_op.add_column(sa.Column("aha_solution_id", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("aha_reference", sa.String(length=100), nullable=True))
        batch_op.create_unique_constraint(batch_op.f("uq_solutions_aha_solution_id"), ["aha_solution_id"])
        batch_op.create_unique_constraint(batch_op.f("uq_solutions_aha_reference"), ["aha_reference"])
    with op.batch_alter_table("asset_versions") as batch_op:
        batch_op.add_column(sa.Column("aha_solution_id", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("aha_reference", sa.String(length=100), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("asset_versions") as batch_op:
        batch_op.drop_column("aha_reference")
        batch_op.drop_column("aha_solution_id")
    with op.batch_alter_table("solutions") as batch_op:
        batch_op.drop_constraint(batch_op.f("uq_solutions_aha_reference"), type_="unique")
        batch_op.drop_constraint(batch_op.f("uq_solutions_aha_solution_id"), type_="unique")
        batch_op.drop_column("aha_reference")
        batch_op.drop_column("aha_solution_id")
