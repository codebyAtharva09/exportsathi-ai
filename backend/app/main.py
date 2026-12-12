"""LogiSEAL API: document intelligence for Indian exporters."""
import logging
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from pathlib import Path

from fastapi.staticfiles import StaticFiles

from .api.demo import router as demo_router
from .api.routes import router
from .api.v1 import router as v1_router
from .api.xport import router as xport_router
from .core.config import get_settings
from .core.db import init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
settings = get_settings()

app = FastAPI(
    title="LogiSEAL",
    version="1.0.0",
    description="Pre-filing document intelligence for Indian exporters: extract, reconcile, correct, generate, and surface compliance and incentives.",
)
origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
if origins:
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])

# The app's own scripts only, and no framing by other sites (the app frames its own PDFs).
SECURITY = {
    "X-Content-Type-Options": "nosniff", "X-Frame-Options": "SAMEORIGIN", "Referrer-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                               "font-src 'self' https://fonts.gstatic.com; img-src 'self' data: blob:; object-src 'self'; frame-ancestors 'self'; base-uri 'self'",
}


@app.middleware("http")
async def api_key_and_timing(request: Request, call_next):
    if settings.api_key and request.url.path.startswith("/api") and request.url.path != "/api/health":
        if request.headers.get("x-api-key") != settings.api_key:
            return JSONResponse({"detail": "Invalid or missing X-API-Key"}, status_code=401)
    start = time.perf_counter()
    response = await call_next(request)
    for k, v in SECURITY.items():
        if k != "Content-Security-Policy" or not request.url.path.startswith(("/docs", "/redoc")):  # the API docs page loads its scripts from a CDN
            response.headers.setdefault(k, v)
    response.headers["X-Response-Time-ms"] = f"{(time.perf_counter() - start) * 1000:.1f}"
    return response


@app.on_event("startup")
def _startup() -> None:
    init_db()
    from .services import rag

    rag.build_in_background()  # official-source index; rebuilt only when the manifest or a PDF changes
    if settings.live_checks:
        from .services import live

        live.start()


app.include_router(router)
app.include_router(demo_router)
app.include_router(v1_router)
app.include_router(xport_router)

# Serve the built web app (frontend/dist) from the same origin when present: one deployable unit.
WEB = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if not WEB.exists():
    WEB = Path(__file__).resolve().parents[1] / "web"
if WEB.exists():
    app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
else:
    @app.get("/", include_in_schema=False)
    def root():
        return {"app": "LogiSEAL", "docs": "/docs", "health": "/api/health"}
