"""FastAPI application: JSON API under /api, the React SPA for everything else."""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .config import settings
from .db import SessionLocal, init_db

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("venator")

STATIC_DIR = Path(os.environ.get("STATIC_DIR", Path(__file__).resolve().parent / "static"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    from .services.discovery.runner import ensure_sources, seed_companies

    with SessionLocal() as db:
        ensure_sources(db)
        n = seed_companies(db)
        if n:
            log.info("seeded %d companies", n)
    if settings.run_worker:
        from .services.scheduler.worker import start_background

        start_background()
    yield
    from .services.scheduler.worker import stop_background

    stop_background()


app = FastAPI(title="Venator", version="1.0.0", lifespan=lifespan, docs_url="/api/docs" if settings.is_dev else None, redoc_url=None, openapi_url="/api/openapi.json" if settings.is_dev else None)
app.add_middleware(GZipMiddleware, minimum_size=800)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp: Response = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if settings.cookie_secure:
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    if request.url.path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    elif request.url.path.startswith("/assets/") and resp.status_code == 200:
        # Vite file names carry a content hash, so they never change: cache for a year.
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return resp


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    msgs = []
    for e in exc.errors()[:5]:
        loc = ".".join(str(x) for x in e.get("loc", []) if x not in ("body", "query"))
        msgs.append(f"{loc}: {e.get('msg')}" if loc else e.get("msg"))
    return JSONResponse({"detail": "; ".join(msgs)}, status_code=422)


from .api import admin, applications, auth, integrations, jobs, notifications, profile, resumes, system, tracker  # noqa: E402

for r in (auth.router, profile.router, jobs.router, resumes.router, applications.router, tracker.router, tracker.ics_router, integrations.router,
          notifications.router, system.router, admin.router):
    app.include_router(r)


@app.get("/api/{rest:path}", include_in_schema=False)
async def api_404(rest: str):
    return JSONResponse({"detail": "Not found"}, status_code=404)


# ---------------------------------------------------------------------------
# SPA
# ---------------------------------------------------------------------------
if (STATIC_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
async def spa(path: str):
    f = (STATIC_DIR / path).resolve()
    if path and f.is_file() and STATIC_DIR.resolve() in f.parents:
        headers = {"Cache-Control": "no-cache"} if path in ("sw.js", "manifest.webmanifest") else {"Cache-Control": "public, max-age=86400"}
        return FileResponse(f, headers=headers)
    index = STATIC_DIR / "index.html"
    if index.exists():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return JSONResponse({"detail": "Frontend not built. Run `npm run build` in frontend/ (the Docker image does this)."}, status_code=503)
