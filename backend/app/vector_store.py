"""
vector_store.py — FAISS Vector Index
=====================================
Stores chunk embeddings in a FAISS IndexFlatIP so the most similar chunks for a
question can be found quickly. Embeddings are L2-normalised, so inner product
equals cosine similarity.

Each user session gets its own in-memory VectorStore: documents uploaded by one
visitor are never visible to another, and nothing is written to disk.
"""

from __future__ import annotations

import logging

import numpy as np

from .documents import DocumentChunk

logger = logging.getLogger(__name__)


class VectorStore:
    """A FAISS index plus a parallel list of chunks (chunks[i] ↔ vector i)."""

    def __init__(self, dimension: int):
        import faiss

        self.dimension = dimension
        self.index = faiss.IndexFlatIP(dimension)
        self.chunks: list[DocumentChunk] = []

    def add_chunks(self, chunks: list[DocumentChunk], embeddings: np.ndarray) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError(f"Mismatch: {len(chunks)} chunks but {len(embeddings)} embeddings")
        if not chunks:
            return
        self.index.add(np.ascontiguousarray(embeddings, dtype=np.float32))
        self.chunks.extend(chunks)
        logger.info(f"Added {len(chunks)} chunks. Total in index: {self.index.ntotal}")

    def search(self, query: np.ndarray, top_k: int, threshold: float) -> list[tuple[DocumentChunk, float]]:
        """Return up to top_k (chunk, similarity) pairs scoring at least `threshold`, best first."""
        if self.index.ntotal == 0:
            return []
        k = min(top_k, self.index.ntotal)
        scores, ids = self.index.search(np.ascontiguousarray(query.reshape(1, -1), dtype=np.float32), k)
        return [
            (self.chunks[i], float(score))
            for score, i in zip(scores[0], ids[0], strict=True)
            if i != -1 and score >= threshold
        ]

    def remove_source(self, source: str) -> int:
        """Drop every chunk from `source`, keeping the stored vectors of the rest. Returns chunks removed."""
        keep = [i for i, c in enumerate(self.chunks) if c.metadata.get("source") != source]
        removed = len(self.chunks) - len(keep)
        if removed:
            import faiss

            vectors = self.index.reconstruct_n(0, self.index.ntotal)[keep] if keep else None
            self.index = faiss.IndexFlatIP(self.dimension)
            if vectors is not None:
                self.index.add(np.ascontiguousarray(vectors, dtype=np.float32))
            self.chunks = [self.chunks[i] for i in keep]
        return removed

    @property
    def total_chunks(self) -> int:
        return self.index.ntotal

    @property
    def sources(self) -> list[str]:
        return list(dict.fromkeys(c.metadata.get("source", "Unknown") for c in self.chunks))
