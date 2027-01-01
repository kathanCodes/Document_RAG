"""
main.py — FastAPI service for Document RAG
===========================================
Endpoints (all under /api):
    GET    /health      liveness + whether this session has a document indexed
    POST   /upload      index a PDF, DOCX or TXT file into the caller's session
    POST   /ask         answer a question from the session's documents
    GET    /stats       what the session has indexed
    DELETE /documents   forget the session's documents

Sessions: the browser sends a random `X-Session-ID` header. Each session gets
its own in-memory index, so visitors never see each other's documents.

Run locally:  uvicorn app.main:app --reload --port 8000   (from backend/)
"""

from __future__ import annotations

import logging
import os
import re
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import __version__
from .config import settings
from .documents import SUPPORTED_TYPES
from .llm import LLMError
from .pipeline import LimitExceeded, RAGEngine

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("document_rag")

SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
MAX_UPLOAD_BYTES = settings.max_upload_mb * 1024 * 1024


def build_engine() -> RAGEngine:
    """Load the embedding model and (if a key is set) the Groq client once at startup."""
    from .embedder import Embedder
    from .llm import GroqLLM

    llm = None
    if settings.groq_api_key:
        llm = GroqLLM()
    else:
        logger.warning("GROQ_API_KEY is not set: /api/ask will quote the best-matching passages instead.")
    return RAGEngine(embedder=Embedder(), llm=llm)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Tests inject a fake engine before startup; only build the real one if none is set.
    if getattr(app.state, "engine", None) is None:
        app.state.engine = build_engine()
    yield


app = FastAPI(title="Document RAG API", version=__version__, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_origin_regex=settings.allowed_origin_regex or None,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type", "X-Session-ID"],
)


# ── helpers ──


def engine(request: Request) -> RAGEngine:
    return request.app.state.engine


SessionHeader = Annotated[str | None, Header(alias="X-Session-ID")]


def session_id(value: str | None) -> str:
    if not value or not SESSION_ID_PATTERN.fullmatch(value):
        raise HTTPException(400, "Missing or invalid X-Session-ID header (8–64 letters, digits, '-' or '_').")
    return value


@app.exception_handler(LLMError)
async def llm_error_handler(_: Request, exc: LLMError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


@app.exception_handler(LimitExceeded)
async def limit_handler(_: Request, exc: LimitExceeded) -> JSONResponse:
    return JSONResponse(status_code=429, content={"detail": str(exc)})


# ── models ──


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=settings.max_question_chars)
    top_k: int = Field(default=settings.top_k, ge=1, le=settings.max_top_k)


# ── routes ──


@app.get("/api/health")
async def health(request: Request, x_session_id: SessionHeader = None) -> dict:
    rag = engine(request)
    indexed = bool(x_session_id and SESSION_ID_PATTERN.fullmatch(x_session_id) and rag.is_indexed(x_session_id))
    return {
        "status": "healthy",
        "version": __version__,
        "api_key_configured": rag.llm is not None,
        "pipeline_ready": True,
        "document_indexed": indexed,
    }


@app.post("/api/upload")
async def upload(request: Request, file: Annotated[UploadFile, File()], x_session_id: SessionHeader = None) -> dict:
    sid = session_id(x_session_id)
    filename = Path(file.filename or "").name
    suffix = Path(filename).suffix.lower()
    if not filename or suffix not in SUPPORTED_TYPES:
        raise HTTPException(415, f"Unsupported file type. Upload one of: {', '.join(sorted(SUPPORTED_TYPES))}.")

    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"File is larger than {settings.max_upload_mb} MB.")
    if not content:
        raise HTTPException(400, "The file is empty.")

    fd, tmp_path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as tmp:
            tmp.write(content)
        return await run_in_threadpool(engine(request).index_document, sid, tmp_path, filename)
    except ValueError as exc:  # unreadable or empty document
        raise HTTPException(422, str(exc)) from exc
    finally:
        os.unlink(tmp_path)


@app.post("/api/ask")
async def ask(request: Request, body: AskRequest, x_session_id: SessionHeader = None) -> dict:
    sid = session_id(x_session_id)
    question = body.question.strip()
    if not question:
        raise HTTPException(422, "The question is empty.")
    try:
        return await run_in_threadpool(engine(request).ask, sid, question, body.top_k)
    except LookupError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/stats")
async def stats(request: Request, x_session_id: SessionHeader = None) -> dict:
    return engine(request).stats(session_id(x_session_id))


@app.delete("/api/documents")
async def clear_documents(request: Request, x_session_id: SessionHeader = None) -> dict:
    engine(request).clear(session_id(x_session_id))
    return {"status": "cleared"}
