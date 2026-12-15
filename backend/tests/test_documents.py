from pathlib import Path

import pytest
from docx import Document

from app.documents import clean_text, process_document, split_into_chunks


def test_clean_text_collapses_whitespace():
    assert clean_text("a   b\n\n\n\nc\t d") == "a b\n\nc d"


def test_split_into_chunks_respects_size_and_metadata():
    text = "Sentence number one is here. " * 200
    chunks = split_into_chunks(text, source_name="notes.txt", chunk_size=300, chunk_overlap=50)
    assert len(chunks) > 1
    assert all(len(c.text) <= 300 for c in chunks)
    assert [c.metadata["chunk_index"] for c in chunks] == list(range(len(chunks)))
    assert {c.metadata["source"] for c in chunks} == {"notes.txt"}


def test_process_txt_uses_given_source_name(tmp_path: Path):
    path = tmp_path / "tmpabc123.txt"
    path.write_text("Plants need sunlight to grow well. " * 20)
    chunks = process_document(str(path), source_name="biology.txt")
    assert chunks and all(c.metadata["source"] == "biology.txt" for c in chunks)


def test_process_docx(tmp_path: Path):
    path = tmp_path / "doc.docx"
    doc = Document()
    doc.add_paragraph("The mitochondria is the powerhouse of the cell. " * 5)
    doc.save(path)
    chunks = process_document(str(path))
    assert "mitochondria" in chunks[0].text


def test_unsupported_type(tmp_path: Path):
    path = tmp_path / "x.csv"
    path.write_text("a,b")
    with pytest.raises(ValueError, match="Unsupported"):
        process_document(str(path))


def test_empty_document(tmp_path: Path):
    path = tmp_path / "empty.txt"
    path.write_text("   \n  ")
    with pytest.raises(ValueError, match="No text"):
        process_document(str(path))
