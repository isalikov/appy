import io
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

ALEMBIC_INI = Path(__file__).parents[2] / "alembic.ini"


def test_migrations_need_only_the_postgres_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(os.environ):
        if name.startswith(("API_", "PUBLIC_", "APP_")):
            monkeypatch.delenv(name)
    monkeypatch.setenv("API_POSTGRES_DSN", "postgresql+asyncpg://user:secret@localhost:5432/db")
    sql = io.StringIO()

    # Offline mode runs migrations/env.py and renders the SQL without a database.
    command.upgrade(Config(ALEMBIC_INI, output_buffer=sql), "head", sql=True)

    assert "CREATE EXTENSION IF NOT EXISTS vector" in sql.getvalue()
