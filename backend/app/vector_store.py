"""
vector_store.py — FAISS Vector Index
=====================================
Finds the document chunks that answer a question. Each chunk is indexed through
its passages: a question is compared with the passages, and a chunk scores as
high as its best passage. Embeddings are L2-normalised, so the inner product of
the FAISS IndexFlatIP equals cosine similarity.

Each user session gets its own in-memory VectorStore: documents uploaded by one
visitor are never visible to another, and nothing is written to disk.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np

from .documents import DocumentChunk

logger = logging.getLogger(__name__)

PASSAGES_PER_CHUNK = 8  # more than a chunk can hold, so a search always reaches top_k different chunks


@dataclass
class Hit:
    """A chunk found by a search, with its matching passages (best first)."""

    chunk: DocumentChunk
    passages: list[tuple[str, float]]

    @property
    def score(self) -> float:
        return self.passages[0][1]


class VectorStore:
    """passages[i] = (text, position of its chunk) belongs to vector i."""

    def __init__(self, dimension: int):
        import faiss

        self.dimension = dimension
        self.index = faiss.IndexFlatIP(dimension)
        self.chunks: list[DocumentChunk] = []
        self.passages: list[tuple[str, int]] = []

    def add_chunks(self, chunks: list[DocumentChunk], passages: list[list[str]], embeddings: np.ndarray) -> None:
        """Add `chunks`, where passages[i] are the passages of chunks[i] and `embeddings` has one row per passage."""
        total = sum(len(p) for p in passages)
        if len(chunks) != len(passages) or total != len(embeddings):
            raise ValueError(f"Mismatch: {len(chunks)} chunks, {total} passages, {len(embeddings)} embeddings")
        if not chunks:
            return
        first = len(self.chunks)
        self.chunks.extend(chunks)
        self.passages.extend((text, first + i) for i, texts in enumerate(passages) for text in texts)
        self.index.add(np.ascontiguousarray(embeddings, dtype=np.float32))
        logger.info(f"Added {len(chunks)} chunks ({total} passages). Total: {self.total_chunks} chunks")

    def search(self, query: np.ndarray, top_k: int, threshold: float) -> list[Hit]:
        """Return up to top_k chunks with a passage scoring at least `threshold`, best first."""
        if not self.passages:
            return []
        k = min(top_k * PASSAGES_PER_CHUNK, len(self.passages))
        scores, ids = self.index.search(np.ascontiguousarray(query.reshape(1, -1), dtype=np.float32), k)
        found: dict[int, list[tuple[str, float]]] = {}
        for score, i in zip(scores[0], ids[0], strict=True):  # sorted by score, best first
            if i != -1 and score >= threshold:
                text, chunk_id = self.passages[i]
                found.setdefault(chunk_id, []).append((text, float(score)))
        return [Hit(self.chunks[chunk_id], passages) for chunk_id, passages in list(found.items())[:top_k]]

    def remove_source(self, source: str) -> int:
        """Drop every chunk from `source`, keeping the stored vectors of the rest. Returns chunks removed."""
        kept = [i for i, c in enumerate(self.chunks) if c.metadata.get("source") != source]
        removed = len(self.chunks) - len(kept)
        if removed:
            import faiss

            new_id = {old: new for new, old in enumerate(kept)}
            rows = [row for row, (_, chunk_id) in enumerate(self.passages) if chunk_id in new_id]
            vectors = self.index.reconstruct_n(0, self.index.ntotal)[rows] if rows else None
            self.index = faiss.IndexFlatIP(self.dimension)
            if vectors is not None:
                self.index.add(np.ascontiguousarray(vectors, dtype=np.float32))
            self.passages = [(self.passages[row][0], new_id[self.passages[row][1]]) for row in rows]
            self.chunks = [self.chunks[i] for i in kept]
        return removed

    @property
    def total_chunks(self) -> int:
        return len(self.chunks)

    @property
    def sources(self) -> list[str]:
        return list(dict.fromkeys(c.metadata.get("source", "Unknown") for c in self.chunks))
