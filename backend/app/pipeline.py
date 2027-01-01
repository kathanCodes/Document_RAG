"""
pipeline.py — RAG orchestration and per-session state
======================================================
    upload: load → clean → chunk → split into passages → embed → add to the session's index
    ask:    embed question → find the closest passages → give the LLM the chunks around them
            (without a working LLM: quote those passages, marked as such)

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
from .documents import process_document, split_into_passages
from .embedder import Embedder
from .llm import AnswerGenerator, LLMError
from .vector_store import Hit, VectorStore

logger = logging.getLogger(__name__)

NOT_FOUND_ANSWER = "I could not find information about this in the provided document."
NO_KEY_NOTICE = "AI answers are switched off on this server."
PASSAGES_NOTICE = "These are the best-matching passages from your documents."

MAX_PASSAGES = 3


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

    def enforce_total(self, max_chunks: int, keep: str) -> None:
        """Drop the least recently used sessions (never `keep`) until all of them fit in memory."""
        with self._lock:
            total = sum(s.store.total_chunks for s in self._sessions.values())
            for sid in list(self._sessions):
                if total <= max_chunks:
                    break
                if sid != keep:
                    total -= self._sessions.pop(sid).store.total_chunks
                    logger.info(f"Evicted session {sid[:8]}… to free memory")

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
            passages = [split_into_passages(chunk.text) for chunk in chunks]
            embeddings = self.embedder.embed_texts([text for texts in passages for text in texts])
            session.store.remove_source(source_name)
            session.store.add_chunks(chunks, passages, embeddings)
            self.sessions.enforce_total(settings.max_chunks_total, keep=session_id)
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

        query = self.embedder.embed_text(question)
        hits = session.store.search(query, top_k=top_k, threshold=settings.similarity_threshold)
        response = {
            "answer": NOT_FOUND_ANSWER,
            "mode": "ai" if self.llm else "passages",  # who wrote the answer
            "notice": None,
            "sources": [source_entry(hit) for hit in hits],
            "retrieved_chunks": len(hits),
            "question": question,
        }
        if not hits:
            return response

        if self.llm is None:
            reason = NO_KEY_NOTICE
        else:
            try:
                response["answer"] = self.llm.generate_answer(question=question, context=build_context(hits))
                return response
            except LLMError as exc:
                logger.warning(f"Answering with passages: {exc}")
                reason = str(exc)
        response["answer"] = best_passages(hits)
        response["mode"] = "passages"
        response["notice"] = f"{reason} {PASSAGES_NOTICE}"
        return response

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


def best_passages(hits: list[Hit]) -> str:
    """Quote the passages closest to the question, each with its source. Nothing is generated."""
    ranked = sorted(
        ((score, text, hit.chunk.metadata.get("source", "Unknown")) for hit in hits for text, score in hit.passages),
        key=lambda item: -item[0],
    )
    quotes: list[tuple[str, str]] = []
    for score, text, source in ranked:
        if len(quotes) == MAX_PASSAGES or score < 0.6 * ranked[0][0]:
            break
        # Chunks overlap, so neighbours can contain the same passage.
        if not any(text in seen or seen in text for seen, _ in quotes):
            quotes.append((text, source))
    return "\n\n".join(f"“{text}” ({source})" for text, source in quotes)


def build_context(hits: list[Hit]) -> str:
    """Join retrieved chunks into the LLM context, labelled with their source and relevance."""
    parts = []
    for rank, hit in enumerate(hits, start=1):
        source = hit.chunk.metadata.get("source", "Unknown")
        parts.append(f"[Excerpt {rank} | {source} | relevance {hit.score:.2f}]\n{hit.chunk.text}")
    return "\n\n---\n\n".join(parts)


def source_entry(hit: Hit) -> dict[str, Any]:
    return {
        "source": hit.chunk.metadata.get("source", "Unknown"),
        "chunk_index": hit.chunk.metadata.get("chunk_index"),
        "similarity": round(hit.score, 3),
        "preview": hit.passages[0][0],  # the passage that matched, an exact quote of `text`
        "text": hit.chunk.text,
    }
