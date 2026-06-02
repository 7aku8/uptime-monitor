"""Warstwa dostępu do danych — raw SQL na psycopg.

Funkcje przyjmują albo pulę połączeń (operacje czytające), albo otwarte
połączenie ``conn`` (operacje zapisujące wewnątrz transakcji checkera).
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool


@dataclass(slots=True)
class Target:
    id: int
    name: str
    url: str
    enabled: bool
    check_interval_s: int
    fail_threshold: int
    timeout_s: int


def _row_to_target(row: dict[str, Any]) -> Target:
    return Target(
        id=row["id"],
        name=row["name"],
        url=row["url"],
        enabled=row["enabled"],
        check_interval_s=row["check_interval_s"],
        fail_threshold=row["fail_threshold"],
        timeout_s=row["timeout_s"],
    )


async def get_enabled_targets(pool: AsyncConnectionPool) -> list[Target]:
    """Targety, które scheduler ma faktycznie sprawdzać."""
    async with pool.connection() as conn:
        cur = await conn.execute(
            """
            SELECT id, name, url, enabled, check_interval_s, fail_threshold, timeout_s
            FROM targets
            WHERE enabled = TRUE
            ORDER BY name
            """
        )
        return [_row_to_target(r) for r in await cur.fetchall()]


async def get_target(pool: AsyncConnectionPool, target_id: int) -> Target | None:
    async with pool.connection() as conn:
        cur = await conn.execute(
            """
            SELECT id, name, url, enabled, check_interval_s, fail_threshold, timeout_s
            FROM targets WHERE id = %s
            """,
            (target_id,),
        )
        row = await cur.fetchone()
        return _row_to_target(row) if row else None


async def insert_check(
    conn: AsyncConnection,
    *,
    target_id: int,
    status_code: int | None,
    response_time_ms: int | None,
    is_up: bool,
    error: str | None,
) -> None:
    await conn.execute(
        """
        INSERT INTO checks (target_id, status_code, response_time_ms, is_up, error)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (target_id, status_code, response_time_ms, is_up, error),
    )


async def get_state(conn: AsyncConnection, target_id: int) -> dict[str, Any] | None:
    cur = await conn.execute(
        """
        SELECT target_id, is_up, consecutive_failures, current_incident_id, last_check_at
        FROM target_state WHERE target_id = %s
        FOR UPDATE
        """,
        (target_id,),
    )
    return await cur.fetchone()


async def open_incident(
    conn: AsyncConnection,
    *,
    target_id: int,
    started_at: datetime,
    last_status_code: int | None,
    last_error: str | None,
) -> int:
    cur = await conn.execute(
        """
        INSERT INTO incidents (target_id, started_at, last_status_code, last_error)
        VALUES (%s, %s, %s, %s)
        RETURNING id
        """,
        (target_id, started_at, last_status_code, last_error),
    )
    row = await cur.fetchone()
    assert row is not None
    return row["id"]


async def update_incident_last(
    conn: AsyncConnection,
    *,
    incident_id: int,
    last_status_code: int | None,
    last_error: str | None,
) -> None:
    await conn.execute(
        "UPDATE incidents SET last_status_code = %s, last_error = %s WHERE id = %s",
        (last_status_code, last_error, incident_id),
    )


async def close_incident(
    conn: AsyncConnection, *, incident_id: int, ended_at: datetime
) -> dict[str, Any]:
    """Zamyka incydent i zwraca jego wiersz (potrzebny do treści maila UP)."""
    cur = await conn.execute(
        """
        UPDATE incidents SET ended_at = %s WHERE id = %s
        RETURNING id, started_at, ended_at, last_status_code, last_error
        """,
        (ended_at, incident_id),
    )
    row = await cur.fetchone()
    assert row is not None
    return row


async def set_state(
    conn: AsyncConnection,
    *,
    target_id: int,
    is_up: bool,
    consecutive_failures: int,
    current_incident_id: int | None,
    last_check_at: datetime,
) -> None:
    await conn.execute(
        """
        UPDATE target_state
        SET is_up = %s,
            consecutive_failures = %s,
            current_incident_id = %s,
            last_check_at = %s
        WHERE target_id = %s
        """,
        (is_up, consecutive_failures, current_incident_id, last_check_at, target_id),
    )


async def count_attempts(conn: AsyncConnection, *, incident_id: int) -> int:
    """Liczba checków (prób) od początku danego incydentu — do maila UP."""
    cur = await conn.execute(
        """
        SELECT COUNT(*) AS n
        FROM checks c
        JOIN incidents i ON i.id = %s
        WHERE c.target_id = i.target_id AND c.checked_at >= i.started_at
        """,
        (incident_id,),
    )
    row = await cur.fetchone()
    return row["n"] if row else 0


# --- zapytania dla widoków (read-only) ---


async def get_uptime(pool: AsyncConnectionPool, target_id: int, interval: str) -> float | None:
    """Zwraca ratio uptime (0..1) w danym oknie czasowym lub None gdy brak danych."""
    async with pool.connection() as conn:
        cur = await conn.execute(
            """
            SELECT COUNT(*) FILTER (WHERE is_up)::float / NULLIF(COUNT(*), 0) AS uptime_ratio
            FROM checks
            WHERE target_id = %s AND checked_at > now() - %s::interval
            """,
            (target_id, interval),
        )
        row = await cur.fetchone()
        return row["uptime_ratio"] if row else None


async def get_recent_checks(
    pool: AsyncConnectionPool, target_id: int, limit: int
) -> list[dict[str, Any]]:
    """Ostatnie checki (najnowsze pierwsze) — używane do paska historii."""
    async with pool.connection() as conn:
        cur = await conn.execute(
            """
            SELECT checked_at, status_code, response_time_ms, is_up, error
            FROM checks
            WHERE target_id = %s
            ORDER BY checked_at DESC
            LIMIT %s
            """,
            (target_id, limit),
        )
        return await cur.fetchall()


async def get_active_incident_start(
    pool: AsyncConnectionPool, target_id: int
) -> datetime | None:
    """``started_at`` aktywnego incydentu — do wyświetlenia 'down since'."""
    async with pool.connection() as conn:
        cur = await conn.execute(
            """
            SELECT i.started_at
            FROM target_state s
            JOIN incidents i ON i.id = s.current_incident_id
            WHERE s.target_id = %s AND s.is_up = FALSE
            """,
            (target_id,),
        )
        row = await cur.fetchone()
        return row["started_at"] if row else None


async def get_incidents(
    pool: AsyncConnectionPool, target_id: int, limit: int
) -> list[dict[str, Any]]:
    async with pool.connection() as conn:
        cur = await conn.execute(
            """
            SELECT id, started_at, ended_at, last_status_code, last_error
            FROM incidents
            WHERE target_id = %s
            ORDER BY started_at DESC
            LIMIT %s
            """,
            (target_id, limit),
        )
        return await cur.fetchall()


async def get_status_overview(pool: AsyncConnectionPool) -> list[dict[str, Any]]:
    """Stan wszystkich targetów — wspólne źródło dla strony '/' i '/api/status'."""
    async with pool.connection() as conn:
        cur = await conn.execute(
            """
            SELECT t.id, t.name, t.url, t.enabled,
                   s.is_up, s.consecutive_failures, s.last_check_at,
                   i.started_at AS down_since
            FROM targets t
            LEFT JOIN target_state s ON s.target_id = t.id
            LEFT JOIN incidents i
              ON i.id = s.current_incident_id AND s.is_up = FALSE
            WHERE t.enabled = TRUE
            ORDER BY t.name
            """
        )
        return await cur.fetchall()
