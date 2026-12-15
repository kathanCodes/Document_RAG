import pytest

from app.pipeline import NOT_FOUND_ANSWER, LimitExceeded, SessionStore
from app.vector_store import VectorStore
from conftest import PHOTOSYNTHESIS, VOLCANOES


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text)
    return str(path)


def test_sessions_are_isolated(engine, tmp_path):
    engine.index_document("a" * 8, write(tmp_path, "p.txt", PHOTOSYNTHESIS), "plants.txt")
    assert engine.is_indexed("a" * 8)
    assert not engine.is_indexed("b" * 8)
    with pytest.raises(LookupError):
        engine.ask("b" * 8, "What is photosynthesis?")


def test_uploads_accumulate_and_reupload_replaces(engine, tmp_path):
    sid = "s" * 8
    first = engine.index_document(sid, write(tmp_path, "p.txt", PHOTOSYNTHESIS), "plants.txt")
    second = engine.index_document(sid, write(tmp_path, "v.txt", VOLCANOES), "volcano.txt")
    assert second["documents"] == ["plants.txt", "volcano.txt"]
    assert second["total_chunks"] == first["chunks"] + second["chunks"]

    again = engine.index_document(sid, write(tmp_path, "p2.txt", PHOTOSYNTHESIS), "plants.txt")
    assert again["total_chunks"] == second["total_chunks"]  # replaced, not duplicated
    assert sorted(again["documents"]) == ["plants.txt", "volcano.txt"]


def test_ask_retrieves_relevant_document_once(engine, llm, tmp_path):
    sid = "s" * 8
    engine.index_document(sid, write(tmp_path, "p.txt", PHOTOSYNTHESIS), "plants.txt")
    engine.index_document(sid, write(tmp_path, "v.txt", VOLCANOES), "volcano.txt")
    result = engine.ask(sid, "How do volcanoes form from magma?")
    assert result["answer"].startswith("ANSWER")
    assert result["sources"][0]["source"] == "volcano.txt"
    assert len(llm.calls) == 1
    assert "volcano.txt" in llm.calls[0][1]


def test_ask_without_relevant_chunks_skips_llm(engine, llm, tmp_path):
    sid = "s" * 8
    engine.index_document(sid, write(tmp_path, "p.txt", PHOTOSYNTHESIS), "plants.txt")
    result = engine.ask(sid, "zzz qqq xxyy")
    assert result["answer"] == NOT_FOUND_ANSWER
    assert llm.calls == []


def test_rate_limit(engine, tmp_path, monkeypatch):
    from dataclasses import replace

    from app import pipeline

    monkeypatch.setattr(pipeline, "settings", replace(pipeline.settings, asks_per_minute=2))
    sid = "s" * 8
    engine.index_document(sid, write(tmp_path, "p.txt", PHOTOSYNTHESIS), "plants.txt")
    engine.ask(sid, "What is photosynthesis in green plants?")
    engine.ask(sid, "What is photosynthesis in green plants?")
    with pytest.raises(LimitExceeded):
        engine.ask(sid, "What is photosynthesis in green plants?")


def test_session_store_evicts_least_recently_used():
    store = SessionStore(dimension=4, max_sessions=2, ttl_seconds=3600)
    store.get("one")
    store.get("two")
    store.get("one")  # touch → "two" is now the oldest
    store.get("three")
    assert store.get("two", create=False) is None
    assert store.get("one", create=False) is not None


def test_session_store_expires_idle_sessions():
    store = SessionStore(dimension=4, max_sessions=10, ttl_seconds=0)
    store.get("one")
    assert store.get("one", create=False) is None


def test_vector_store_remove_source_keeps_other_vectors(engine):
    from app.documents import DocumentChunk

    store = VectorStore(engine.embedder.dimension)
    chunks = [
        DocumentChunk("green plants sunlight", {"source": "a"}),
        DocumentChunk("magma lava ash", {"source": "b"}),
    ]
    store.add_chunks(chunks, engine.embedder.embed_chunks(chunks))
    assert store.remove_source("a") == 1
    hits = store.search(engine.embedder.embed_text("magma lava"), top_k=5, threshold=0.1)
    assert [c.metadata["source"] for c, _ in hits] == ["b"]
