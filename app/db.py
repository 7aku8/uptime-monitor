"""Pula połączeń do Postgresa i prosty mechanizm migracji."""

import logging
from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.config import settings

logger = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


def make_pool() -> AsyncConnectionPool:
    """Tworzy (jeszcze nieotwartą) pulę połączeń.

    Wiersze zwracane jako dict — wygodniej niż krotki przy raw SQL.
    """
    return AsyncConnectionPool(
        conninfo=settings.database_url,
        min_size=1,
        max_size=10,
        open=False,
        kwargs={"row_factory": dict_row},
    )


async def run_migrations(pool: AsyncConnectionPool) -> None:
    """Skanuje ``migrations/*.sql`` i aplikuje brakujące wersje.

    Każda migracja jest aplikowana w jednej transakcji razem z wpisem do
    ``schema_migrations``, więc mechanizm jest idempotentny — ponowny start
    nie aplikuje niczego ponownie.
    """
    async with pool.connection() as conn:
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
              version TEXT PRIMARY KEY,
              applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        await conn.commit()

        cur = await conn.execute("SELECT version FROM schema_migrations")
        applied = {row["version"] for row in await cur.fetchall()}

    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not files:
        logger.warning("Brak plików migracji w %s", MIGRATIONS_DIR)
        return

    for path in files:
        version = path.stem
        if version in applied:
            logger.debug("Migracja %s już zaaplikowana — pomijam", version)
            continue

        sql = path.read_text(encoding="utf-8")
        logger.info("Aplikuję migrację %s", version)
        async with pool.connection() as conn:
            async with conn.transaction():
                await conn.execute(sql)
                await conn.execute(
                    "INSERT INTO schema_migrations (version) VALUES (%s)",
                    (version,),
                )
