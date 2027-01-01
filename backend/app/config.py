"""Settings, read once from environment variables (see backend/.env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


def _list(name: str, default: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    # LLM (Groq: free tier at https://console.groq.com/keys)
    groq_api_key: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", ""))
    # One or more model IDs. The next one is used when Groq retires the first, which it does regularly:
    # https://console.groq.com/docs/deprecations
    groq_models: list[str] = field(
        default_factory=lambda: _list("GROQ_MODEL", "openai/gpt-oss-20b,openai/gpt-oss-120b")
    )
    llm_temperature: float = 0.1
    llm_max_tokens: int = 1024

    # Embeddings: run locally on CPU through ONNX (no API key, no PyTorch)
    embedding_model: str = field(
        default_factory=lambda: os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
    )

    # Chunking
    chunk_size: int = 1200
    chunk_overlap: int = 200
    min_chunk_chars: int = 50
    # Passages are what gets embedded and matched; the chunk around a match is what the LLM reads.
    passage_size: int = 350
    min_passage_chars: int = 25

    # Retrieval
    top_k: int = 5
    max_top_k: int = 10
    similarity_threshold: float = 0.25

    # Limits that protect the free hosting tier and the LLM quota
    max_upload_mb: int = field(default_factory=lambda: int(os.getenv("MAX_UPLOAD_MB", "10")))
    max_chunks_per_session: int = 2000
    max_chunks_total: int = 6000  # all sessions together; the least recently used are dropped first
    max_sessions: int = field(default_factory=lambda: int(os.getenv("MAX_SESSIONS", "50")))
    session_ttl_minutes: int = field(default_factory=lambda: int(os.getenv("SESSION_TTL_MINUTES", "60")))
    asks_per_minute: int = field(default_factory=lambda: int(os.getenv("ASKS_PER_MINUTE", "20")))
    max_question_chars: int = 2000

    # Comma-separated list of frontend origins allowed to call the API
    allowed_origins: list[str] = field(
        default_factory=lambda: _list(
            "ALLOWED_ORIGINS",
            "http://localhost:3000,http://127.0.0.1:3000,https://kathan-docuquery.vercel.app,https://frontend-nine-khaki-66.vercel.app",
        )
    )
    # Also allow this project's Vercel preview deployments
    allowed_origin_regex: str = field(
        default_factory=lambda: os.getenv(
            "ALLOWED_ORIGIN_REGEX", r"https://[a-z0-9-]+-zula-kathan-s-projects\.vercel\.app"
        )
    )


RAG_PROMPT_TEMPLATE = """You are a highly capable AI research assistant.
Use ONLY the provided context to answer the question.

If the answer is not explicitly contained within the context, simply state:
"I could not find information about this in the provided document."
Do not hallucinate or guess.

Be precise, concise, and cite specific sections or concepts from the text when possible.

CONTEXT FROM UPLOADED DOCUMENT:
{context}

QUESTION:
{question}

ANSWER:"""

settings = Settings()
