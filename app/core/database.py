"""SQLite connection settings. No business tables are created here."""
from sqlalchemy import event
from sqlalchemy.engine import Engine


def configure_sqlite(engine: Engine, busy_timeout_ms: int) -> None:
    if engine.dialect.name != "sqlite":
        raise ValueError("Phase 0 supports SQLite only.")
    if not isinstance(busy_timeout_ms, int) or busy_timeout_ms < 0:
        raise ValueError("SQLITE_BUSY_TIMEOUT_MS must be a non-negative integer.")
    is_memory = engine.url.database in (None, "", ":memory:")

    @event.listens_for(engine, "connect")
    def on_connect(connection, _):
        cursor = connection.cursor()
        try:
            cursor.execute(f"PRAGMA busy_timeout = {busy_timeout_ms}")
            cursor.execute("PRAGMA foreign_keys = ON")
            if not is_memory:
                cursor.execute("PRAGMA journal_mode = WAL")
                cursor.execute("PRAGMA synchronous = FULL")
        finally:
            cursor.close()
