"""Wykonanie pojedynczego checku i obsługa przejść stanu (UP/DOWN)."""

import logging
import time
from datetime import datetime, timezone

import httpx
from psycopg_pool import AsyncConnectionPool

from app import repo
from app.alerter import Alerter
from app.repo import Target

logger = logging.getLogger(__name__)


async def check_target(target: Target, pool: AsyncConnectionPool, alerter: Alerter) -> None:
    """Sprawdza jeden target, zapisuje wynik i obsługuje transition stanu.

    Cały zapis (check + stan + incydent) idzie w jednej transakcji.
    Mail wysyłamy dopiero po commicie — błąd Resend nie może cofnąć zapisu.
    """
    status_code, response_time_ms, error = await _probe(target)
    is_up = status_code is not None and status_code < 400
    now = datetime.now(timezone.utc)

    # Alert ustalamy w transakcji, ale wysyłamy po commicie.
    pending_alert: tuple[str, dict] | None = None

    async with pool.connection() as conn:
        async with conn.transaction():
            await repo.insert_check(
                conn,
                target_id=target.id,
                status_code=status_code,
                response_time_ms=response_time_ms,
                is_up=is_up,
                error=error,
            )

            state = await repo.get_state(conn, target.id)
            if state is None:
                # target_state powinien istnieć (tworzony w loaderze) — defensywnie.
                logger.error("Brak target_state dla target_id=%s — pomijam logikę stanu", target.id)
                return

            was_up = state["is_up"]
            failures = state["consecutive_failures"]
            incident_id = state["current_incident_id"]

            if was_up and not is_up:
                failures += 1
                if failures >= target.fail_threshold:
                    # Przekroczono próg — otwieramy incydent i alarmujemy.
                    incident_id = await repo.open_incident(
                        conn,
                        target_id=target.id,
                        started_at=now,
                        last_status_code=status_code,
                        last_error=error,
                    )
                    await repo.set_state(
                        conn,
                        target_id=target.id,
                        is_up=False,
                        consecutive_failures=failures,
                        current_incident_id=incident_id,
                        last_check_at=now,
                    )
                    pending_alert = (
                        "down",
                        {
                            "name": target.name,
                            "url": target.url,
                            "target_id": target.id,
                            "detected_at": now,
                            "status_code": status_code,
                            "error": error,
                        },
                    )
                else:
                    # Fail, ale jeszcze poniżej progu — tylko licznik.
                    await repo.set_state(
                        conn,
                        target_id=target.id,
                        is_up=True,
                        consecutive_failures=failures,
                        current_incident_id=None,
                        last_check_at=now,
                    )

            elif was_up and is_up:
                # Wszystko OK — zerujemy licznik.
                await repo.set_state(
                    conn,
                    target_id=target.id,
                    is_up=True,
                    consecutive_failures=0,
                    current_incident_id=None,
                    last_check_at=now,
                )

            elif not was_up and is_up:
                # Recovery — zamykamy incydent i alarmujemy o powrocie.
                attempts = 0
                duration = 0.0
                if incident_id is not None:
                    closed = await repo.close_incident(conn, incident_id=incident_id, ended_at=now)
                    attempts = await repo.count_attempts(conn, incident_id=incident_id)
                    duration = (now - closed["started_at"]).total_seconds()
                await repo.set_state(
                    conn,
                    target_id=target.id,
                    is_up=True,
                    consecutive_failures=0,
                    current_incident_id=None,
                    last_check_at=now,
                )
                pending_alert = (
                    "up",
                    {
                        "name": target.name,
                        "url": target.url,
                        "target_id": target.id,
                        "duration_seconds": duration,
                        "attempts": attempts,
                    },
                )

            else:
                # Dalej down — tylko aktualizujemy ostatni status na incydencie.
                if incident_id is not None:
                    await repo.update_incident_last(
                        conn,
                        incident_id=incident_id,
                        last_status_code=status_code,
                        last_error=error,
                    )
                await repo.set_state(
                    conn,
                    target_id=target.id,
                    is_up=False,
                    consecutive_failures=failures + 1,
                    current_incident_id=incident_id,
                    last_check_at=now,
                )

    logger.info(
        "check %s -> %s (status=%s, %sms)",
        target.name,
        "UP" if is_up else "DOWN",
        status_code,
        response_time_ms,
    )

    # Po commicie: wysyłka maila (poza transakcją).
    if pending_alert is not None:
        kind, kwargs = pending_alert
        if kind == "down":
            await alerter.send_down_alert(**kwargs)
        else:
            await alerter.send_up_alert(**kwargs)


async def _probe(target: Target) -> tuple[int | None, int | None, str | None]:
    """Wykonuje HTTP GET. Zwraca (status_code, response_time_ms, error)."""
    start = time.monotonic()
    try:
        async with httpx.AsyncClient(
            follow_redirects=True, timeout=target.timeout_s
        ) as client:
            response = await client.get(target.url)
        elapsed_ms = int((time.monotonic() - start) * 1000)
        return response.status_code, elapsed_ms, None
    except httpx.HTTPError as exc:
        # Timeout, connection error itp. — traktujemy jako down.
        elapsed_ms = int((time.monotonic() - start) * 1000)
        return None, elapsed_ms, str(exc)
