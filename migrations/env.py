"""Alembic environment: uses the app's DATABASE_URL and models, so `alembic revision --autogenerate` sees every table."""
import os
import sys
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backend.app import config, models  # noqa: E402,F401  (models import registers all tables)
from backend.app.database import Base  # noqa: E402

cfg = context.config
cfg.set_main_option("sqlalchemy.url", config.DATABASE_URL.replace("%", "%%"))
if cfg.config_file_name:
    fileConfig(cfg.config_file_name)
target_metadata = Base.metadata
IS_SQLITE = config.DATABASE_URL.startswith("sqlite")


def run_migrations_offline():
    context.configure(url=config.DATABASE_URL, target_metadata=target_metadata, literal_binds=True,
                      render_as_batch=IS_SQLITE)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    engine = engine_from_config(cfg.get_section(cfg.config_ini_section, {}), prefix="sqlalchemy.", poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=IS_SQLITE,
                          compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_offline() if context.is_offline_mode() else run_migrations_online()
