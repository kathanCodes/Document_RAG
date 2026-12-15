"""
embedder.py — Text → Vector Embeddings
========================================
WHAT THIS FILE DOES:
  Converts text strings into numeric vectors (embeddings) so that
  mathematically similar texts end up "close" in vector space.

WHY FREE / LOCAL?
  We run "all-MiniLM-L6-v2" on the CPU through fastembed (ONNX Runtime).
  It's the same model sentence-transformers uses, without PyTorch, so it fits
  in the 512 MB of a free hosting instance. ~90 MB, downloaded once, then offline.

HOW EMBEDDINGS WORK (intuition):
  "The insured must notify within 30 days"  → [0.12, -0.45, 0.88, ...]
  "Policyholder notification deadline"       → [0.11, -0.43, 0.85, ...]  ← close!
  "The sky is blue"                          → [-0.9,  0.22, 0.01, ...]  ← far away

  When you ask a question, we embed the question and find chunks
  with vectors that are "close" (high cosine similarity).

COSINE SIMILARITY:
  Score = cos(angle between two vectors)
  1.0  = identical direction  (very similar)
  0.0  = perpendicular        (unrelated)
  -1.0 = opposite direction   (antonyms / opposites)
"""

from __future__ import annotations

import logging

import numpy as np

from .config import settings

logger = logging.getLogger(__name__)


class Embedder:
    """Embeds texts into L2-normalised float32 vectors (cosine similarity == dot product)."""

    def __init__(self, model_name: str = settings.embedding_model):
        from fastembed import TextEmbedding

        logger.info(f"Loading embedding model: {model_name}")
        self.model = TextEmbedding(model_name)
        self.model_name = model_name
        self.dimension = int(self.embed_text("dimension probe").shape[0])
        logger.info(f"Embedding model loaded ✓ (dim={self.dimension})")

    @staticmethod
    def _normalise(vectors: np.ndarray) -> np.ndarray:
        norms = np.linalg.norm(vectors, axis=-1, keepdims=True)
        return (vectors / np.clip(norms, 1e-12, None)).astype(np.float32)

    def embed_text(self, text: str) -> np.ndarray:
        """One string → 1D array, used for the user's question."""
        return self._normalise(np.asarray(next(iter(self.model.embed([text])))))

    def embed_texts(self, texts: list[str], batch_size: int = 32) -> np.ndarray:
        """Many strings → 2D array (N, dim), used for document chunks."""
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        vectors = np.asarray(list(self.model.embed(texts, batch_size=batch_size)))
        logger.info(f"Embedded {len(texts)} texts. Shape: {vectors.shape}")
        return self._normalise(vectors)

    def embed_chunks(self, chunks) -> np.ndarray:
        return self.embed_texts([chunk.text for chunk in chunks])
