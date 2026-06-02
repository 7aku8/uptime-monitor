"""Wczytanie ``targets.yml`` i synchronizacja z tabelą ``targets``."""

import logging
from pathlib import Path
from typing import Any

import yaml
from psycopg_pool import AsyncConnectionPool

logger = logging.getLogger(__name__)


def load_yaml(path: str) -> list[dict[str, Any]]:
    """Parsuje plik YAML i zwraca listę słowników z domyślnymi wartościami."""
    file = Path(path)
    if not file.exists():
        logger.warning("Plik targetów %s nie istnieje — pomijam sync", path)
        return []

    data = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
    raw = data.get("targets") or []

    targets: list[dict[str, Any]] = []
    for item in raw:
        if "name" not in item or "url" not in item:
            logger.warning("Pomijam target bez name/url: %r", item)
            continue
        targets.append(
            {
                "name": item["name"],
                "url": item["url"],
                "check_interval_s": int(item.get("check_interval_s", 60)),
                "fail_threshold": int(item.get("fail_threshold", 2)),
                "timeout_s": int(item.get("timeout_s", 10)),
            }
        )
    return targets


async def sync_to_db(pool: AsyncConnectionPool, targets: list[dict[str, Any]]) -> None:
    """Upsert targetów po ``name`` + dezaktywacja tych usuniętych z YAML.

    Nie usuwamy rekordów (zachowujemy historię checków/incydentów) — targety
    których nie ma już w pliku oznaczamy ``enabled = FALSE``.
    """
    names = [t["name"] for t in targets]

    async with pool.connection() as conn:
        async with conn.transaction():
            for t in targets:
                cur = await conn.execute(
                    """
                    INSERT INTO targets (name, url, enabled, check_interval_s, fail_threshold, timeout_s)
                    VALUES (%(name)s, %(url)s, TRUE, %(check_interval_s)s, %(fail_threshold)s, %(timeout_s)s)
                    ON CONFLICT (name) DO UPDATE SET
                      url = EXCLUDED.url,
                      enabled = TRUE,
                      check_interval_s = EXCLUDED.check_interval_s,
                      fail_threshold = EXCLUDED.fail_threshold,
                      timeout_s = EXCLUDED.timeout_s
                    RETURNING id
                    """,
                    t,
                )
                row = await cur.fetchone()
                assert row is not None
                target_id = row["id"]

                # Inicjalizacja stanu dla nowych targetów (idempotentnie).
                await conn.execute(
                    """
                    INSERT INTO target_state (target_id, is_up, consecutive_failures)
                    VALUES (%s, TRUE, 0)
                    ON CONFLICT (target_id) DO NOTHING
                    """,
                    (target_id,),
                )

            # Dezaktywuj targety, których nie ma już w YAML.
            if names:
                await conn.execute(
                    "UPDATE targets SET enabled = FALSE WHERE name <> ALL(%s)",
                    (names,),
                )
            else:
                await conn.execute("UPDATE targets SET enabled = FALSE")

    logger.info("Zsynchronizowano %d targetów z YAML", len(targets))
