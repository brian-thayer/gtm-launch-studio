"""Alembic environment. The database URL comes from ``Settings``, never from alembic.ini.

``db/migrate.py`` passes the Settings in through ``config.attributes["settings"]``. When the plain
``alembic`` command runs this file instead, it builds ``Settings()`` itself.
"""

from alembic import context

import gtm_studio.db.models  # noqa: F401  (registers every table on Base.metadata)
from gtm_studio.db.base import Base
from gtm_studio.db.engine import make_engine
from gtm_studio.db.migrate import render_item
from gtm_studio.settings import Settings

config = context.config


def run_migrations_online() -> None:
    settings: Settings = config.attributes.get("settings") or Settings()
    engine = make_engine(settings)
    try:
        with engine.connect() as connection:
            sqlite = connection.dialect.name == "sqlite"
            if sqlite:
                # A batch ALTER copies the table and drops the old one, which fails (or cascades) while other
                # tables reference it and foreign keys are on. The pragma does nothing inside a transaction,
                # so end the one the statement began: Alembic must start and commit its own.
                connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
                connection.commit()
            context.configure(
                connection=connection,
                target_metadata=Base.metadata,
                render_as_batch=True,  # SQLite cannot ALTER most things: batch mode copies the table
                compare_type=True,
                render_item=render_item,
            )
            with context.begin_transaction():
                context.run_migrations()
            if sqlite:
                broken = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
                if broken:
                    raise RuntimeError(f"the migration left {len(broken)} row(s) with a broken foreign key")
    finally:
        engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("offline (--sql) migrations are not supported: run against a database")
run_migrations_online()
