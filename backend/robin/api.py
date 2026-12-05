from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker
from .config import Settings
from .library import register_document, search_pages, original_evidence, source_path
from .persistence import Document


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    engine = create_engine(settings.database_url.get_secret_value(), pool_pre_ping=True, pool_size=3, max_overflow=2, connect_args={"connect_timeout": 3})
    sessions = sessionmaker(engine)

    @asynccontextmanager
    async def lifespan(app):
        yield
        engine.dispose()

    app = FastAPI(title="Robin workbench", version="3.0.0.dev1", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=[settings.web_origin], allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

    @app.middleware("http")
    async def check_origin(request: Request, call_next):
        origin = request.headers.get("origin")
        if origin and origin != settings.web_origin:
            from fastapi.responses import JSONResponse
            return JSONResponse({"detail": "Origin is not allowed"}, status_code=403)
        return await call_next(request)

    @app.get("/api/health")
    def health():
        try:
            with engine.connect() as connection:
                version = connection.scalar(text("SELECT extversion FROM pg_extension WHERE extname='vector'"))
                schema = connection.scalar(text("SELECT version_num FROM alembic_version"))
                if not version or not schema:
                    raise RuntimeError("Required database extensions or migrations are missing")
            return {"status": "ready", "database": "postgresql", "pgvector": version, "schema": schema}
        except Exception:
            raise HTTPException(503, "Database or schema unavailable; run setup and migrations")

    @app.get("/api/library")
    def library():
        with sessions() as session:
            return [{"id": str(d.id), "title": d.title, "format": d.format} for d in session.scalars(select(Document).order_by(Document.title))]

    @app.get("/api/library/discover")
    def discover():
        root = settings.books_dir.resolve()
        return {"files": [str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and p.suffix.lower() in {".pdf", ".md", ".txt"} and root in p.resolve().parents] if root.exists() else []}

    class ImportRequest(BaseModel):
        path: str = Field(min_length=1, max_length=2000)

    @app.post("/api/library/import", status_code=201)
    def import_file(body: ImportRequest):
        try:
            with sessions.begin() as session:
                return register_document(session, settings.books_dir, body.path)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/library/search")
    def search(q: str = Query(min_length=1, max_length=500)):
        with sessions() as session:
            return {"evidence": search_pages(session, q)}

    @app.get("/api/library/{document_id}/original")
    def original(document_id: UUID):
        with sessions() as session:
            document = session.get(Document, document_id)
            if not document:
                raise HTTPException(404, "Document not found")
            try:
                path = source_path(settings.books_dir, str(Path(document.path).relative_to(settings.books_dir.resolve())))
            except (OSError, ValueError, PermissionError):
                raise HTTPException(404, "Original unavailable")
            return FileResponse(path, media_type="application/pdf" if document.format == "pdf" else "text/plain", content_disposition_type="inline")

    @app.get("/api/evidence/{page_id}")
    def evidence(page_id: UUID, needle: str = Query(default="", max_length=500)):
        try:
            with sessions() as session:
                return original_evidence(session, settings.books_dir, page_id, needle)
        except (FileNotFoundError, PermissionError) as exc:
            raise HTTPException(404, "Evidence source unavailable") from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    return app
