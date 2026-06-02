"""Endpointy HTTP — status page (HTML) oraz JSON/health."""

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from app import repo
from app.alerter import human_duration

router = APIRouter()

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=TEMPLATES_DIR)


def relative_time(value: datetime | None) -> str:
    """Jinja filter: czas względny, np. ``przed 3m 42s`` / ``przed chwilą``."""
    if value is None:
        return "-"
    now = datetime.now(timezone.utc)
    seconds = (now - value).total_seconds()
    if seconds < 5:
        return "przed chwilą"
    return f"przed {human_duration(seconds)}"


def fmt_pct(ratio: float | None) -> str:
    """Ratio 0..1 -> '99.5%' albo '—' gdy brak danych."""
    if ratio is None:
        return "—"
    return f"{ratio * 100:.1f}%"


templates.env.filters["relative_time"] = relative_time
templates.env.filters["fmt_pct"] = fmt_pct


def _checks_for_bar(checks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Odwraca listę (DESC -> ASC) tak, by najnowszy był z prawej, i buduje tooltipy."""
    bar = []
    for c in reversed(checks):
        ts = c["checked_at"].strftime("%Y-%m-%d %H:%M")
        if c["is_up"]:
            detail = f"{c['status_code']} OK ({c['response_time_ms']}ms)"
        elif c["status_code"] is not None:
            detail = f"{c['status_code']} ({c['response_time_ms']}ms)"
        else:
            detail = c["error"] or "error"
        bar.append({"is_up": c["is_up"], "title": f"{ts} — {detail}"})
    return bar


@router.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    pool = request.app.state.pool
    overview = await repo.get_status_overview(pool)

    cards = []
    for t in overview:
        target_id = t["id"]
        recent = await repo.get_recent_checks(pool, target_id, 90)
        cards.append(
            {
                "id": target_id,
                "name": t["name"],
                "url": t["url"],
                "is_up": t["is_up"],
                "last_check_at": t["last_check_at"],
                "down_since": t["down_since"],
                "uptime_24h": await repo.get_uptime(pool, target_id, "24 hours"),
                "uptime_7d": await repo.get_uptime(pool, target_id, "7 days"),
                "uptime_30d": await repo.get_uptime(pool, target_id, "30 days"),
                "bar": _checks_for_bar(recent),
            }
        )

    return templates.TemplateResponse(request, "index.html", {"cards": cards})


@router.get("/target/{target_id}", response_class=HTMLResponse)
async def target_detail(request: Request, target_id: int) -> HTMLResponse:
    pool = request.app.state.pool
    target = await repo.get_target(pool, target_id)
    if target is None:
        return HTMLResponse("Nie znaleziono targetu", status_code=404)

    recent = await repo.get_recent_checks(pool, target_id, 500)
    incidents = await repo.get_incidents(pool, target_id, 100)
    down_since = await repo.get_active_incident_start(pool, target_id)

    # Przygotuj incydenty z policzonym czasem trwania.
    inc_view = []
    for inc in incidents:
        if inc["ended_at"] is not None:
            duration = human_duration((inc["ended_at"] - inc["started_at"]).total_seconds())
            ongoing = False
        else:
            duration = human_duration(
                (datetime.now(timezone.utc) - inc["started_at"]).total_seconds()
            )
            ongoing = True
        inc_view.append({**inc, "duration": duration, "ongoing": ongoing})

    ctx = {
        "target": target,
        "is_up": down_since is None,
        "down_since": down_since,
        "bar": _checks_for_bar(recent),
        "incidents": inc_view,
        "uptime_24h": await repo.get_uptime(pool, target_id, "24 hours"),
        "uptime_7d": await repo.get_uptime(pool, target_id, "7 days"),
        "uptime_30d": await repo.get_uptime(pool, target_id, "30 days"),
    }
    return templates.TemplateResponse(request, "target.html", ctx)


@router.get("/api/status")
async def api_status(request: Request) -> JSONResponse:
    pool = request.app.state.pool
    overview = await repo.get_status_overview(pool)
    out = []
    for t in overview:
        out.append(
            {
                "id": t["id"],
                "name": t["name"],
                "url": t["url"],
                "is_up": t["is_up"],
                "last_check_at": t["last_check_at"].isoformat() if t["last_check_at"] else None,
                "down_since": t["down_since"].isoformat() if t["down_since"] else None,
            }
        )
    return JSONResponse({"targets": out})


@router.get("/healthz")
async def healthz() -> dict[str, bool]:
    return {"ok": True}
