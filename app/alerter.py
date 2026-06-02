"""Wysyłka alertów mailowych przez Resend HTTP API.

Świadomie używamy HTTP API zamiast SMTP — prostsze w kontenerze (brak portów
25/465/587), współdzielony async klient httpx, łatwe logowanie błędów.
"""

import logging
from datetime import datetime

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

RESEND_ENDPOINT = "https://api.resend.com/emails"


def human_duration(delta_seconds: float) -> str:
    """Sekundy -> czytelny format, np. ``3m 42s`` / ``1h 05m`` / ``12s``."""
    total = int(delta_seconds)
    if total < 0:
        total = 0
    hours, rem = divmod(total, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m {seconds:02d}s"
    return f"{seconds}s"


class Alerter:
    """Trzyma współdzielony klient httpx i wysyła maile DOWN/UP."""

    def __init__(self) -> None:
        self._client = httpx.AsyncClient(timeout=10.0)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _send(self, subject: str, text: str) -> None:
        if not settings.resend_api_key:
            # Dev mode bez konfiguracji — nie wysyłamy, tylko logujemy.
            logger.warning(
                "RESEND_API_KEY nie ustawione — pomijam wysyłkę maila: %s", subject
            )
            return
        if not settings.alert_to:
            logger.warning("ALERT_TO nie ustawione — pomijam wysyłkę maila: %s", subject)
            return

        payload = {
            "from": f"Uptime Monitor <{settings.resend_from}>",
            "to": [settings.alert_to],
            "subject": subject,
            "text": text,
        }
        headers = {
            "Authorization": f"Bearer {settings.resend_api_key}",
            "Content-Type": "application/json",
        }
        try:
            resp = await self._client.post(RESEND_ENDPOINT, json=payload, headers=headers)
            if resp.status_code >= 400:
                logger.error(
                    "Resend zwrócił %s przy wysyłce '%s': %s",
                    resp.status_code,
                    subject,
                    resp.text,
                )
            else:
                logger.info("Wysłano alert: %s", subject)
        except httpx.HTTPError as exc:
            # Błąd sieci/API nie może wywalić aplikacji ani transakcji checkera.
            logger.error("Błąd HTTP przy wysyłce alertu '%s': %s", subject, exc)

    async def send_down_alert(
        self,
        *,
        name: str,
        url: str,
        target_id: int,
        detected_at: datetime,
        status_code: int | None,
        error: str | None,
    ) -> None:
        lines = [
            f"Target: {name}",
            f"URL: {url}",
            f"Wykryto: {detected_at.isoformat()}",
            f"Status code: {status_code if status_code is not None else '-'}",
            f"Błąd: {error or '-'}",
        ]
        if settings.public_base_url:
            base = settings.public_base_url.rstrip("/")
            lines.append(f"Szczegóły: {base}/target/{target_id}")
        await self._send(f"[DOWN] {name}", "\n".join(lines))

    async def send_up_alert(
        self,
        *,
        name: str,
        url: str,
        target_id: int,
        duration_seconds: float,
        attempts: int,
    ) -> None:
        lines = [
            f"Target: {name}",
            f"URL: {url}",
            f"Czas trwania incydentu: {human_duration(duration_seconds)}",
            f"Liczba prób w trakcie incydentu: {attempts}",
        ]
        if settings.public_base_url:
            base = settings.public_base_url.rstrip("/")
            lines.append(f"Szczegóły: {base}/target/{target_id}")
        await self._send(f"[UP] {name} recovered", "\n".join(lines))
