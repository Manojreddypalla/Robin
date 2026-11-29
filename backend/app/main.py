"""Robin 3.0 FastAPI application entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse

from .core.config import WORKSPACE_DIR, get_settings
from .core.db import init_db
from .routers import (
    attachments,
    books,
    chat,
    developer,
    external_agents,
    health,
    jobs,
    mcp,
    memories,
    models,
    providers,
    repos,
    research,
    settings,
    threads,
    tools,
    vault,
)


@asynccontextmanager
async def lifespan(application: FastAPI):
    init_db()
    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
    get_settings()
    from .services.jobs import JobRunner

    runner = JobRunner()
    application.state.jobs = runner
    runner.start()
    try:
        yield
    finally:
        runner.stop()


app = FastAPI(
    title="Robin 3.0 API",
    version="3.0.0",
    description="Modular FastAPI backend for Robin 3.0 AI Assistant",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=["127.0.0.1", "localhost", "[::1]", "testserver"],
)


@app.middleware("http")
async def validate_local_origin(request, call_next):
    origin = request.headers.get("origin")
    allowed = {
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    }
    if origin and origin not in allowed:
        return JSONResponse(
            {"detail": "Request origin is not allowed."}, status_code=403
        )
    return await call_next(request)


app.include_router(health.router)
app.include_router(jobs.router)
app.include_router(threads.router)
app.include_router(chat.router)
app.include_router(developer.router)
app.include_router(attachments.router)
app.include_router(vault.router)
app.include_router(books.router)
app.include_router(repos.router)
app.include_router(research.router)
app.include_router(memories.router)
app.include_router(models.router)
app.include_router(providers.router)
app.include_router(mcp.router)
app.include_router(external_agents.router)
app.include_router(tools.router)
app.include_router(settings.router)
