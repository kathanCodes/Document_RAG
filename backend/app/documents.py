"""
document_processor.py — Document Loading & Chunking
=====================================================
WHAT THIS FILE DOES:
  1. Loads documents (PDF, DOCX, TXT) from disk
  2. Cleans the raw text (removes junk characters, normalizes whitespace)
  3. Splits the text into semantic chunks (keeps sentences & paragraphs together)

WHY SEMANTIC CHUNKING?
  Hardcoded chunking slices text blindly (e.g. cutting a word or sentence in half).
  Semantic chunking recursively looks for structural boundaries (paragraphs ->
  sentences -> words) so that complete thoughts stay intact, giving the LLM
  much better context.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain_text_splitters import RecursiveCharacterTextSplitter

from .config import settings

SUPPORTED_TYPES = {".pdf", ".docx", ".txt"}

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Data class: represents one chunk with its metadata
# ─────────────────────────────────────────────────────────────────────────────
@dataclass
class DocumentChunk:
    """A piece of text + where it came from (source file, chunk index, character span)."""

    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


# ─────────────────────────────────────────────────────────────────────────────
# Text cleaner
# ─────────────────────────────────────────────────────────────────────────────
def clean_text(text: str) -> str:
    """
    Remove noise from extracted PDF/DOCX text.
    PDFs often have:
      - Multiple consecutive blank lines (page separators)
      - Weird unicode characters from bad OCR
      - Excessive whitespace
    """
    text = text.replace("\xa0", " ").replace("\u200b", "")
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"^\s*[-–—]?\s*\d+\s*[-–—]?\s*$", "", text, flags=re.MULTILINE)

    return text.strip()


# ─────────────────────────────────────────────────────────────────────────────
# Chunker: splits text semantically
# ─────────────────────────────────────────────────────────────────────────────
def split_into_chunks(
    text: str,
    source_name: str,
    chunk_size: int = settings.chunk_size,
    chunk_overlap: int = settings.chunk_overlap,
) -> list[DocumentChunk]:
    """
    Split `text` into semantic chunks using LangChain's Recursive splitter.

    This replaces the hardcoded slice method. It respects semantic boundaries
    by prioritizing paragraph breaks, then sentence breaks, then word breaks.
    """
    # Initialize the smart semantic chunker
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        length_function=len,
        is_separator_regex=False,
        # These separators define the semantic boundaries (Paragraph -> Sentence -> Word)
        separators=["\n\n", "\n", ". ", "? ", "! ", " ", ""],
    )

    # Let LangChain do the heavy lifting of semantic splitting
    raw_chunks = text_splitter.split_text(text)

    chunks = []
    current_search_start = 0

    for chunk_index, chunk_text in enumerate(raw_chunks):
        clean_chunk = chunk_text.strip()

        # Skip tiny garbage chunks
        if len(clean_chunk) < settings.min_chunk_chars:
            continue

        # Try to find the exact start character index for metadata
        try:
            start_char = text.index(clean_chunk, current_search_start)
            # Advance search pointer to avoid finding earlier duplicate strings
            current_search_start = start_char + len(clean_chunk) // 2
        except ValueError:
            start_char = -1

        chunks.append(
            DocumentChunk(
                text=clean_chunk,
                metadata={
                    "source": source_name,
                    "chunk_index": chunk_index,
                    "start_char": start_char,
                    "end_char": start_char + len(clean_chunk) if start_char != -1 else -1,
                },
            )
        )

    logger.info(f"Split '{source_name}' into {len(chunks)} semantic chunks")
    return chunks


# ─────────────────────────────────────────────────────────────────────────────
# Passages: the small pieces that are matched against a question
# ─────────────────────────────────────────────────────────────────────────────
PAGE_MARKER = re.compile(r"\[Page \d+\]")


def split_into_passages(text: str) -> list[str]:
    """
    Split a chunk into short passages (about one paragraph each).

    One vector for a whole chunk blurs its topics together, and the embedding
    model ignores everything after 256 tokens. So passages are embedded and
    searched, and the chunk around the best ones is used as context
    ("small-to-big" retrieval). Every passage is an exact quote of the chunk.
    """
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.passage_size,
        chunk_overlap=0,
        separators=["\n\n", "\n", ". ", "? ", "! ", " ", ""],
        keep_separator="end",  # a full stop stays with its sentence
    )
    parts = (part.strip() for block in PAGE_MARKER.split(text) for part in splitter.split_text(block))
    return [part for part in parts if len(part) >= settings.min_passage_chars] or [text[: settings.passage_size]]


# ─────────────────────────────────────────────────────────────────────────────
# Loaders — one function per file type
# ─────────────────────────────────────────────────────────────────────────────
def load_pdf(file_path: str) -> str:
    """Extract text from a PDF using pypdf."""
    from pypdf import PdfReader

    reader = PdfReader(file_path)
    pages_text = []

    for page_num, page in enumerate(reader.pages):
        page_text = page.extract_text() or ""
        if page_text.strip():
            # Prepend a page marker so we can reference pages in answers
            pages_text.append(f"[Page {page_num + 1}]\n{page_text}")

    full_text = "\n\n".join(pages_text)
    logger.info(f"Loaded PDF: {file_path} ({len(reader.pages)} pages)")
    return full_text


def load_docx(file_path: str) -> str:
    """Extract text from a Word document (.docx)."""
    from docx import Document

    doc = Document(file_path)
    paragraphs = [para.text for para in doc.paragraphs if para.text.strip()]
    full_text = "\n\n".join(paragraphs)
    logger.info(f"Loaded DOCX: {file_path} ({len(paragraphs)} paragraphs)")
    return full_text


def load_txt(file_path: str) -> str:
    """Load a plain text file."""
    with open(file_path, encoding="utf-8", errors="ignore") as f:
        text = f.read()
    logger.info(f"Loaded TXT: {file_path} ({len(text)} chars)")
    return text


# ─────────────────────────────────────────────────────────────────────────────
# Main public function: load + clean + chunk
# ─────────────────────────────────────────────────────────────────────────────
def process_document(file_path: str, source_name: str | None = None) -> list[DocumentChunk]:
    """
    Full pipeline for a single document:
      load → clean → chunk → return list of DocumentChunk

    `source_name` is the name shown to users. Uploads are saved to a temporary
    file first, so without it the answers would cite names like "tmpyv_ryymu.pdf".
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Document not found: {file_path}")

    suffix = path.suffix.lower()
    loaders = {".pdf": load_pdf, ".docx": load_docx, ".txt": load_txt}
    if suffix not in loaders:
        raise ValueError(f"Unsupported file type: {suffix}. Use .pdf, .docx, or .txt")

    cleaned_text = clean_text(loaders[suffix](file_path))
    if not cleaned_text:
        raise ValueError(f"No text could be extracted from: {source_name or path.name}")

    logger.info(f"Extracted {len(cleaned_text)} characters from {source_name or path.name}")
    return split_into_chunks(cleaned_text, source_name=source_name or path.name)
