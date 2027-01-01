import pytest

from app.documents import DocumentChunk, split_into_passages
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


def _store(engine, *chunks: tuple[str, list[str]]) -> VectorStore:
    """Each argument is (source, passages of one chunk)."""
    store = VectorStore(engine.embedder.dimension)
    for source, passages in chunks:
        chunk = DocumentChunk(" ".join(passages), {"source": source})
        store.add_chunks([chunk], [passages], engine.embedder.embed_texts(passages))
    return store


def test_vector_store_remove_source_keeps_other_vectors(engine):
    store = _store(engine, ("a", ["green plants", "sunlight"]), ("b", ["magma lava ash", "old craters"]))
    assert store.remove_source("a") == 1
    hits = store.search(engine.embedder.embed_text("magma lava"), top_k=5, threshold=0.1)
    assert [hit.chunk.metadata["source"] for hit in hits] == ["b"]
    assert hits[0].passages[0][0] == "magma lava ash"
    assert store.total_chunks == 1


def test_a_chunk_is_found_through_its_best_passage_and_listed_once(engine):
    mixed = ["insurance premiums are due monthly", "magma lava ash", "bread flour yeast", "rivers and lakes"]
    store = _store(engine, ("mixed", mixed), ("other", ["lava lamps glow"]))
    query = engine.embedder.embed_text("magma lava ash")
    hits = store.search(query, top_k=5, threshold=0.25)
    assert [hit.chunk.metadata["source"] for hit in hits] == ["mixed", "other"]
    assert hits[0].score == pytest.approx(1.0)
    # The whole chunk as one vector would have scored far lower.
    assert float(engine.embedder.embed_text(" ".join(mixed)) @ query) < 0.6


def test_passages_are_short_exact_quotes_of_the_chunk():
    sections = [
        f"Section {i}. Title {i}\n" + f"Sentence number {i} explains one rule of the policy. " * 5 for i in range(6)
    ]
    text = "[Page 1]\n" + "\n\n".join(sections[:3]) + "\n\n[Page 2]\n" + "\n\n".join(sections[3:])
    passages = split_into_passages(text)
    assert all(p in text and 25 <= len(p) <= 350 and "[Page" not in p for p in passages)
    assert passages[0].startswith("Section 0. Title 0")
    assert "".join("".join(passages).split()) == "".join(text.replace("[Page 1]", "").replace("[Page 2]", "").split())


def test_oldest_sessions_make_room_when_memory_is_full(engine, tmp_path, monkeypatch):
    from dataclasses import replace

    from app import pipeline

    monkeypatch.setattr(pipeline, "settings", replace(pipeline.settings, max_chunks_total=2))
    for sid in ("first-session", "second-session", "third-session"):
        engine.index_document(sid, write(tmp_path, "p.txt", PHOTOSYNTHESIS), "plants.txt")
    assert [engine.is_indexed(sid) for sid in ("first-session", "second-session", "third-session")] == [
        False,
        True,
        True,
    ]


def test_passages_quote_each_matching_source_once(engine, tmp_path):
    engine.llm = None
    sid = "s" * 8
    engine.index_document(sid, write(tmp_path, "p.txt", PHOTOSYNTHESIS), "plants.txt")
    engine.index_document(sid, write(tmp_path, "v.txt", VOLCANOES), "volcano.txt")
    result = engine.ask(sid, "How do volcanoes form from magma?")
    passages = result["answer"].split("\n\n")
    assert passages[0].startswith("“Volcanoes form where magma")
    assert passages[0].endswith("(volcano.txt)")
    assert len(passages) == len(set(passages)) <= 3
