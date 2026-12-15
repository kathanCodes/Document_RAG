"""
pipeline.py — RAG orchestration and per-session state
======================================================
    upload: load → clean → chunk → embed → add to the session's index
    ask:    embed question → search the session's index → build context → LLM

The embedding model and LLM client are shared (loaded once). Each session has
its own VectorStore, so visitors never see each other's documents. Sessions live
in memory and expire after SESSION_TTL_MINUTES without activity.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from typing import Any

from .config import settings
from .documents import DocumentChunk, process_document
from .embedder import Embedder
from .llm import AnswerGenerator, LLMError
from .vector_store import VectorStore

logger = logging.getLogger(__name__)

NOT_FOUND_ANSWER = "I could not find information about this in the provided document."


class LimitExceeded(Exception):
    """A per-session limit (document size, question rate) was hit."""


@dataclass
class Session:
    store: VectorStore
    last_used: float = field(default_factory=time.monotonic)
    asks: deque = field(default_factory=deque)  # timestamps of recent questions
    lock: threading.Lock = field(default_factory=threading.Lock)


class SessionStore:
    """At most `max_sessions` sessions; the least recently used is evicted first."""

    def __init__(self, dimension: int, max_sessions: int, ttl_seconds: float):
        self.dimension = dimension
        self.max_sessions = max_sessions
        self.ttl = ttl_seconds
        self._sessions: OrderedDict[str, Session] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, session_id: str, create: bool = True) -> Session | None:
        now = time.monotonic()
        with self._lock:
            self._expire(now)
            session = self._sessions.get(session_id)
            if session is None and create:
                session = Session(store=VectorStore(self.dimension))
                self._sessions[session_id] = session
                while len(self._sessions) > self.max_sessions:
                    evicted, _ = self._sessions.popitem(last=False)
                    logger.info(f"Evicted least recently used session {evicted[:8]}…")
            if session is not None:
                session.last_used = now
                self._sessions.move_to_end(session_id)
            return session

    def drop(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    def _expire(self, now: float) -> None:
        for sid in [sid for sid, s in self._sessions.items() if now - s.last_used > self.ttl]:
            del self._sessions[sid]

    def __len__(self) -> int:
        return len(self._sessions)


class RAGEngine:
    def __init__(self, embedder: Embedder, llm: AnswerGenerator | None):
        self.embedder = embedder
        self.llm = llm
        self.sessions = SessionStore(
            dimension=embedder.dimension,
            max_sessions=settings.max_sessions,
            ttl_seconds=settings.session_ttl_minutes * 60,
        )

    # ── indexing ──

    def index_document(self, session_id: str, file_path: str, source_name: str) -> dict[str, Any]:
        chunks = process_document(file_path, source_name=source_name)
        session = self.sessions.get(session_id)
        with session.lock:
            # Re-uploading a file replaces its old chunks instead of duplicating them.
            existing = sum(1 for c in session.store.chunks if c.metadata.get("source") != source_name)
            if existing + len(chunks) > settings.max_chunks_per_session:
                raise LimitExceeded(
                    f"This session can hold up to {settings.max_chunks_per_session} chunks. "
                    "Remove some documents first."
                )
            embeddings = self.embedder.embed_chunks(chunks)
            session.store.remove_source(source_name)
            session.store.add_chunks(chunks, embeddings)
            return {
                "status": "indexed",
                "filename": source_name,
                "chunks": len(chunks),
                "total_chunks": session.store.total_chunks,
                "documents": session.store.sources,
            }

    # ── question answering ──

    def ask(self, session_id: str, question: str, top_k: int = settings.top_k) -> dict[str, Any]:
        session = self.sessions.get(session_id, create=False)
        if session is None or session.store.total_chunks == 0:
            raise LookupError("No document indexed yet. Upload a document first.")
        self._check_rate(session)

        results = session.store.search(
            self.embedder.embed_text(question), top_k=top_k, threshold=settings.similarity_threshold
        )
        if not results:
            return {"answer": NOT_FOUND_ANSWER, "sources": [], "retrieved_chunks": 0, "question": question}

        if self.llm is None:
            raise LLMError("The server has no GROQ_API_KEY configured.", status_code=503)

        answer = self.llm.generate_answer(question=question, context=build_context(results))
        return {
            "answer": answer,
            "sources": [source_entry(chunk, score) for chunk, score in results],
            "retrieved_chunks": len(results),
            "question": question,
        }

    def _check_rate(self, session: Session) -> None:
        now = time.monotonic()
        with session.lock:
            while session.asks and now - session.asks[0] > 60:
                session.asks.popleft()
            if len(session.asks) >= settings.asks_per_minute:
                raise LimitExceeded(f"Limit of {settings.asks_per_minute} questions per minute reached.")
            session.asks.append(now)

    def stats(self, session_id: str) -> dict[str, Any]:
        session = self.sessions.get(session_id, create=False)
        base = {"embedding_model": self.embedder.model_name, "llm_model": getattr(self.llm, "model_name", None)}
        if session is None or session.store.total_chunks == 0:
            return {"indexed": False, "total_chunks": 0, "sources": [], **base}
        return {"indexed": True, "total_chunks": session.store.total_chunks, "sources": session.store.sources, **base}

    def clear(self, session_id: str) -> None:
        self.sessions.drop(session_id)

    def is_indexed(self, session_id: str) -> bool:
        session = self.sessions.get(session_id, create=False)
        return session is not None and session.store.total_chunks > 0


def build_context(results: list[tuple[DocumentChunk, float]]) -> str:
    """Join retrieved chunks into the LLM context, labelled with their source and relevance."""
    parts = []
    for rank, (chunk, score) in enumerate(results, start=1):
        source = chunk.metadata.get("source", "Unknown")
        parts.append(f"[Excerpt {rank} | {source} | relevance {score:.2f}]\n{chunk.text}")
    return "\n\n---\n\n".join(parts)


def source_entry(chunk: DocumentChunk, score: float) -> dict[str, Any]:
    text = chunk.text
    return {
        "source": chunk.metadata.get("source", "Unknown"),
        "chunk_index": chunk.metadata.get("chunk_index"),
        "similarity": round(score, 3),
        "preview": text[:200] + "..." if len(text) > 200 else text,
    }
