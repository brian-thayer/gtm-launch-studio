"""Freshness actions: a keep's baseline snapshot on asset_reviews, and asset_deferrals (S37).

Revision ID: 0016_freshness_actions
Revises: 0015_asset_reviews
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_freshness_actions"
down_revision: str | None = "0015_asset_reviews"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TRIGGERS = (
    ("asset_reviews", "asset_reviews is append-only"),
    ("asset_deferrals", "asset_deferrals is append-only"),
)


def _create_append_only_triggers(table: str, message: str) -> None:
    # Append-only, as audit_events is: SQLite has no GRANT, so triggers refuse any UPDATE or DELETE. On
    # Postgres the application's database role gets `REVOKE UPDATE, DELETE` (docs/hosting.md).
    if op.get_bind().dialect.name == "sqlite":
        for verb in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER {table}_no_{verb.lower()} BEFORE {verb} ON {table} "
                f"BEGIN SELECT RAISE(ABORT, '{message}'); END"
            )


def _drop_append_only_triggers(table: str) -> None:
    if op.get_bind().dialect.name == "sqlite":
        op.execute(f"DROP TRIGGER IF EXISTS {table}_no_update")
        op.execute(f"DROP TRIGGER IF EXISTS {table}_no_delete")


def upgrade() -> None:
    # SQLite can't add a foreign key in place: the batch copies the table, which drops its triggers, so they
    # are put back afterwards. The copy only inserts, which the triggers allow.
    _drop_append_only_triggers("asset_reviews")
    with op.batch_alter_table("asset_reviews") as batch:
        batch.add_column(sa.Column("baseline_snapshot_id", sa.String(length=36), nullable=True))
        batch.add_column(sa.Column("baseline_tier_key", sa.String(length=100), nullable=True))
        batch.create_foreign_key(
            op.f("fk_asset_reviews_baseline_snapshot_id_context_snapshots"),
            "context_snapshots",
            ["baseline_snapshot_id"],
            ["id"],
        )
    _create_append_only_triggers("asset_reviews", "asset_reviews is append-only")

    op.create_table(
        "asset_deferrals",
        sa.Column("asset_version_id", sa.String(length=36), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("deferred_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(
            ["asset_version_id"],
            ["asset_versions.id"],
            name=op.f("fk_asset_deferrals_asset_version_id_asset_versions"),
        ),
        sa.ForeignKeyConstraint(
            ["deferred_by_user_id"], ["users.id"], name=op.f("fk_asset_deferrals_deferred_by_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_asset_deferrals")),
        sa.UniqueConstraint("asset_version_id", "seq", name="uq_asset_deferrals_asset_version_id_seq"),
    )
    _create_append_only_triggers("asset_deferrals", "asset_deferrals is append-only")


def downgrade() -> None:
    _drop_append_only_triggers("asset_deferrals")
    op.drop_table("asset_deferrals")
    _drop_append_only_triggers("asset_reviews")
    with op.batch_alter_table("asset_reviews") as batch:
        batch.drop_constraint(
            op.f("fk_asset_reviews_baseline_snapshot_id_context_snapshots"), type_="foreignkey"
        )
        batch.drop_column("baseline_tier_key")
        batch.drop_column("baseline_snapshot_id")
    _create_append_only_triggers("asset_reviews", "asset_reviews is append-only")
