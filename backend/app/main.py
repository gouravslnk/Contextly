"""Contextly FastAPI application entrypoint."""
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .api import analytics, auth, chat, collections, documents, insights, search, study
from .core.config import BACKEND_DIR, CORS_ORIGINS, SERVE_FRONTEND
from .core.diagnostics import RUN_ID, error_details, log_event
from .db.session import init_db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Contextly API", version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_log(request: Request, call_next):
    request_id = uuid.uuid4().hex[:12]
    request.state.request_id = request_id
    token = RUN_ID.set(request_id)
    start = time.perf_counter()
    tracked = request.method != "GET" or request.url.path == "/api/chat"
    try:
        if tracked:
            log_event("http.started", method=request.method, path=request.url.path)
        response = await call_next(request)
        if tracked or response.status_code >= 400:
            log_event(
                "http.responded",
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                duration_ms=round((time.perf_counter() - start) * 1000),
            )
        response.headers["X-Request-ID"] = request_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.url.path.startswith("/api/auth"):
            response.headers["Cache-Control"] = "no-store"
        return response
    except Exception as error:
        log_event("http.failed", level="error", method=request.method, path=request.url.path, **error_details(error))
        return JSONResponse(
            {"detail": "Internal server error. Check diagnostic logs for details.", "run_id": request_id},
            status_code=500,
            headers={"X-Request-ID": request_id},
        )
    finally:
        RUN_ID.reset(token)


for router in (
    auth.router,
    collections.router,
    documents.router,
    chat.router,
    search.router,
    insights.router,
    study.router,
    analytics.router,
):
    app.include_router(router)


_FRONTEND_DIST = BACKEND_DIR.parent / "frontend" / "dist"
if SERVE_FRONTEND and _FRONTEND_DIST.is_dir():
    _assets = _FRONTEND_DIST / "assets"
    if _assets.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_assets)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(status_code=404, detail="API endpoint not found.")
        candidate = (_FRONTEND_DIST / full_path).resolve()
        dist_root = _FRONTEND_DIST.resolve()
        if full_path and candidate.is_relative_to(dist_root) and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(_FRONTEND_DIST / "index.html"))
else:
    @app.get("/", include_in_schema=False)
    def root_status():
        return {"service": "Contextly API", "status": "ok", "health": "/api/health"}
