"""Punkt wejścia FastAPI — lifespan inicjalizuje DB, scheduler i targety."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app import repo
from app.alerter import Alerter
from app.config import settings
from app.db import make_pool, run_migrations
from app.routes import router
from app.scheduler import build_scheduler, reload_jobs
from app.targets_loader import load_yaml, sync_to_db

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Start aplikacji — inicjalizacja")

    pool = make_pool()
    await pool.open()
    await pool.wait()

    await run_migrations(pool)

    # Synchronizacja targetów z pliku YAML do bazy.
    yaml_targets = load_yaml(settings.targets_file)
    await sync_to_db(pool, yaml_targets)

    alerter = Alerter()

    scheduler = build_scheduler()
    targets = await repo.get_enabled_targets(pool)
    reload_jobs(scheduler, targets, pool, alerter)
    scheduler.start()

    app.state.pool = pool
    app.state.alerter = alerter
    app.state.scheduler = scheduler

    logger.info("Aplikacja gotowa — %d aktywnych targetów", len(targets))
    try:
        yield
    finally:
        logger.info("Zamykanie aplikacji")
        scheduler.shutdown(wait=False)
        await alerter.aclose()
        await pool.close()


app = FastAPI(title="Uptime Monitor", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(router)
