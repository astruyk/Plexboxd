"""Long-running mode: hourly rebuilds plus a debounced /rebuild webhook."""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings

log = logging.getLogger(__name__)

WEBHOOK_EVENTS = {"media.rate", "media.scrobble"}
MAX_DEBOUNCE_FACTOR = 5  # never hold a rebuild back longer than 5x the debounce


def is_relevant_event(event: dict[str, Any], settings: Settings) -> bool:
    """Only my own rate/scrobble events trigger a rebuild."""
    if event.get("event") not in WEBHOOK_EVENTS:
        return False
    account = event.get("Account") or {}
    name = str(account.get("title") or "")
    if settings.plex_username and name.casefold() == settings.plex_username.casefold():
        return True
    if settings.plex_account_id is not None and account.get("id") == settings.plex_account_id:
        return True
    return False


class Rebuilder:
    def __init__(self, settings: Settings, build_fn: Callable[[], Any]) -> None:
        self.settings = settings
        self.build_fn = build_fn
        self._event = asyncio.Event()
        self.last_status = "starting"
        self.last_finished: float | None = None
        self.builds = 0

    def trigger(self) -> None:
        self._event.set()

    async def _build(self, reason: str) -> None:
        log.info("Rebuild triggered (%s)", reason)
        try:
            await asyncio.to_thread(self.build_fn)
            self.last_status = "ok"
        except Exception as exc:  # noqa: BLE001 - keep the service alive
            self.last_status = "error"
            log.error("Build failed: %s", exc)
            log.debug("Build failure detail", exc_info=True)
        self.last_finished = time.time()
        self.builds += 1

    async def _debounce(self) -> None:
        """Wait until triggers have been quiet for debounce_seconds."""
        quiet = self.settings.debounce_seconds
        deadline = time.monotonic() + quiet * MAX_DEBOUNCE_FACTOR
        while quiet > 0 and time.monotonic() < deadline:
            self._event.clear()
            try:
                await asyncio.wait_for(self._event.wait(), timeout=quiet)
            except asyncio.TimeoutError:
                break
        self._event.clear()

    async def run(self) -> None:
        interval = self.settings.rebuild_interval_minutes * 60
        log.info(
            "Scheduler running: every %d min, webhook debounce %ds",
            self.settings.rebuild_interval_minutes, self.settings.debounce_seconds,
        )
        await self._build("startup")
        while True:
            try:
                await asyncio.wait_for(self._event.wait(), timeout=interval)
            except asyncio.TimeoutError:
                await self._build("schedule")
                continue
            await self._debounce()
            await self._build("webhook")


def create_app(
    settings: Settings,
    build_fn: Callable[[], Any] | None = None,
    *,
    serve_dir: Path | None = None,
) -> FastAPI:
    rebuilder = Rebuilder(settings, build_fn) if build_fn else None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(rebuilder.run()) if rebuilder else None
        yield
        if task:
            task.cancel()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.rebuilder = rebuilder

    @app.get("/healthz")
    async def healthz() -> JSONResponse:
        if not rebuilder:
            return JSONResponse({"status": "ok"})
        body = {
            "status": rebuilder.last_status,
            "builds": rebuilder.builds,
            "last_finished": rebuilder.last_finished,
        }
        return JSONResponse(body, status_code=503 if rebuilder.last_status == "error" else 200)

    @app.post("/rebuild")
    async def rebuild(request: Request) -> JSONResponse:
        if not rebuilder or not settings.webhook_enabled:
            raise HTTPException(status_code=404)
        if settings.webhook_secret:
            given = request.query_params.get("secret") or request.headers.get(
                "x-plexboxd-secret", ""
            )
            if not hmac.compare_digest(given.encode(), settings.webhook_secret.encode()):
                raise HTTPException(status_code=403)

        # Plex posts multipart/form-data with a JSON "payload" field. A plain
        # POST with no payload is a manual trigger.
        payload = None
        if "multipart/form-data" in request.headers.get("content-type", ""):
            form = await request.form()
            payload = form.get("payload")
        if isinstance(payload, str) and payload:
            try:
                event = json.loads(payload)
            except json.JSONDecodeError:
                raise HTTPException(status_code=400) from None
            if not is_relevant_event(event, settings):
                return JSONResponse({"status": "ignored"})
            log.info("Webhook: %s", event.get("event"))
        else:
            log.info("Webhook: manual trigger")
        rebuilder.trigger()
        return JSONResponse({"status": "queued"}, status_code=202)

    if serve_dir is not None:
        app.mount("/", StaticFiles(directory=serve_dir, html=True), name="site")
    return app
