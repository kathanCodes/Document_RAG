"""Shared fixtures: a deterministic fake embedder and LLM, so tests need no model download or API key."""

from __future__ import annotations

import hashlib
import re

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.llm import LLMError
from app.main import app
from app.pipeline import RAGEngine

DIM = 64


class FakeEmbedder:
    """Bag-of-words hashed into DIM buckets, L2-normalised: shared words → high similarity."""

    model_name = "fake-embedder"
    dimension = DIM

    def embed_text(self, text: str) -> np.ndarray:
        vec = np.zeros(DIM, dtype=np.float32)
        for word in re.findall(r"[a-z]+", text.lower()):
            vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % DIM] += 1.0
        norm = np.linalg.norm(vec)
        return vec / norm if norm else vec

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        return np.stack([self.embed_text(t) for t in texts]) if texts else np.zeros((0, DIM), dtype=np.float32)

    def embed_chunks(self, chunks) -> np.ndarray:
        return self.embed_texts([c.text for c in chunks])


class FakeLLM:
    model_name = "fake-llm"

    def __init__(self):
        self.calls: list[tuple[str, str]] = []
        self.fail_with: LLMError | None = None

    def generate_answer(self, question: str, context: str) -> str:
        if self.fail_with:
            raise self.fail_with
        self.calls.append((question, context))
        return f"ANSWER to: {question}"


@pytest.fixture
def llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def engine(llm) -> RAGEngine:
    return RAGEngine(embedder=FakeEmbedder(), llm=llm)


@pytest.fixture
def client(engine):
    app.state.engine = engine
    with TestClient(app) as c:
        yield c
    app.state.engine = None


SESSION_A = {"X-Session-ID": "session-aaaaaaaa"}
SESSION_B = {"X-Session-ID": "session-bbbbbbbb"}

PHOTOSYNTHESIS = (
    "Photosynthesis is the process by which green plants use sunlight, water and carbon dioxide "
    "to produce glucose and oxygen. It takes place in the chloroplasts of plant cells. " * 3
)
VOLCANOES = (
    "Volcanoes form where magma from the mantle reaches the surface of the earth. Eruptions release "
    "lava, ash and gases, and can reshape landscapes over thousands of years. " * 3
)
