# DocuQuery · Document RAG

[![CI](https://github.com/kathanCodes/Document_RAG/actions/workflows/ci.yml/badge.svg)](https://github.com/kathanCodes/Document_RAG/actions/workflows/ci.yml)
[![Live demo](https://img.shields.io/badge/live-vercel-black?logo=vercel)](https://kathan-docuquery.vercel.app)
[![API on Render](https://img.shields.io/badge/api-render-46e3b7?logo=render&logoColor=white)](https://document-rag-api-hhnl.onrender.com/api/health)
![Python](https://img.shields.io/badge/Python-3.12%20%7C%203.14-3776ab?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.168-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-black?logo=next.js)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Upload a PDF, Word or text document and ask questions about it. DocuQuery finds the passages that matter with semantic search, then has a large language model answer **only from those passages**, and shows you the excerpts each answer came from.

**Live:** https://kathan-docuquery.vercel.app · **API:** https://document-rag-api-hhnl.onrender.com/api/health
(free instance: the first request after 15 idle minutes takes about a minute)

## Features

- **Upload PDF, DOCX or TXT** (up to 10 MB each), by drag-and-drop, file picker or keyboard. Add several documents and question them together; re-uploading a file replaces its old version.
- **Grounded answers:** retrieval-augmented generation with Groq's Llama 3.1. The model is told to answer only from the retrieved excerpts and to say so when the answer isn't there.
- **Source citations:** every answer lists the excerpts used, with file name and similarity score, and each excerpt can be opened in full.
- **Private per visitor:** each browser tab has its own in-memory index. Visitors can't see each other's documents, and documents are deleted after an hour of inactivity or on "Clear all".
- **Safe for a public free deployment:** upload size and type checks, a per-session question rate limit, a cap on sessions and chunks, restricted CORS, and no endpoint that changes server settings.
- **Clear errors:** a missing API key, a rate limit or an unreachable (sleeping) server each show a specific message instead of a fake answer.
- **Accessible, responsive UI:** WCAG 2 A/AA checked with axe, usable from 375 px phones up.

## Tech stack

| Layer      | Choice                                                                 |
| ---------- | ---------------------------------------------------------------------- |
| Frontend   | Next.js 16 (App Router) · React 19 · Tailwind CSS 4 · Framer Motion    |
| API        | FastAPI · Uvicorn · Pydantic                                           |
| Parsing    | pypdf · python-docx · LangChain recursive text splitter                |
| Embeddings | fastembed (ONNX) with `sentence-transformers/all-MiniLM-L6-v2`, 384-d |
| Search     | FAISS `IndexFlatIP` on L2-normalised vectors (cosine similarity)       |
| LLM        | Groq API, `llama-3.1-8b-instant`                                       |
| Testing    | pytest (26 tests) · Playwright + axe-core (16 tests)                   |
| Quality    | Ruff · ESLint 9 · TypeScript · GitHub Actions CI                       |
| Hosting    | Render free web service (API, Docker) · Vercel Hobby (frontend)        |

## Architecture

```mermaid
flowchart LR
    subgraph Browser
        UI[Next.js UI<br/>session ID in sessionStorage]
    end
    subgraph Render["Render (free, Docker)"]
        API[FastAPI<br/>/api/upload · /api/ask]
        SS[(SessionStore<br/>per-session FAISS index)]
        EMB[fastembed<br/>MiniLM-L6-v2]
    end
    GROQ[Groq API<br/>Llama 3.1 8B]

    UI -- "X-Session-ID" --> API
    API -- "parse → chunk → embed" --> EMB
    EMB --> SS
    API -- "embed question → top-k search" --> SS
    API -- "question + retrieved excerpts" --> GROQ
    GROQ -- answer --> API
    API -- "answer + sources" --> UI
```

**Upload:** the file is parsed, cleaned and split into ~1,200-character chunks with 200 characters of overlap, preferring paragraph and sentence boundaries. Each chunk is embedded and added to the session's index.

**Ask:** the question is embedded, the five most similar chunks above a 0.25 similarity threshold are retrieved, and only those are sent to the LLM with a grounding prompt. If nothing passes the threshold, the API says so without calling the LLM.

## Quick start

You need Python 3.12+, Node 20+ and a free [Groq API key](https://console.groq.com/keys).

```bash
# API
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # then paste your GROQ_API_KEY into .env
uvicorn app.main:app --reload --port 8000

# UI (second terminal)
cd frontend
npm ci
npm run dev                     # http://localhost:3000
```

Full instructions, Docker and troubleshooting: **[SETUP.md](SETUP.md)**.

## API

All endpoints except `/api/health` need an `X-Session-ID` header (8–64 letters, digits, `-` or `_`).

| Method | Path             | Purpose                                                    |
| ------ | ---------------- | ---------------------------------------------------------- |
| GET    | `/api/health`    | Liveness, whether a key is configured, whether you have docs |
| POST   | `/api/upload`    | Multipart `file`: index a PDF, DOCX or TXT                 |
| POST   | `/api/ask`       | `{"question": "...", "top_k": 5}` → answer and sources     |
| GET    | `/api/stats`     | Your indexed documents and chunk count                     |
| DELETE | `/api/documents` | Forget your documents                                      |

Interactive docs are served at `/docs` (Swagger UI) when the API is running.

## Project structure

```
Document_RAG/
├── backend/
│   ├── app/
│   │   ├── main.py          # FastAPI routes, validation, CORS, error mapping
│   │   ├── pipeline.py      # RAGEngine + SessionStore (per-session indexes, limits)
│   │   ├── documents.py     # load PDF/DOCX/TXT → clean → chunk
│   │   ├── embedder.py      # fastembed wrapper (normalised vectors)
│   │   ├── vector_store.py  # in-memory FAISS index + chunk list
│   │   ├── llm.py           # Groq client, prompt, error mapping
│   │   └── config.py        # settings from environment variables
│   ├── tests/               # pytest: documents, pipeline, API
│   ├── Dockerfile           # Python 3.14 slim, model baked in, non-root
│   └── requirements*.txt
├── frontend/
│   ├── src/app/             # page and layout
│   ├── src/components/      # upload, chat, sources, document list
│   ├── src/lib/api.ts       # typed API client (session header, errors)
│   └── tests/e2e/           # Playwright + axe, mocked API
├── docs/REPORT.md           # project report
├── render.yaml              # Render blueprint (free plan)
└── SETUP.md                 # how to run
```

## Testing

```bash
cd backend  && pytest && ruff check . && ruff format --check .
cd frontend && npm run lint && npm run typecheck && npm run build && npm run test:e2e
```

- **Backend (26 tests):** chunking and parsing, session isolation, accumulate/replace uploads, retrieval picks the right document, no LLM call when nothing is relevant, rate limit, LRU eviction and expiry, upload validation (type, size, empty), question validation, LLM error → HTTP status mapping, the removed `/configure` endpoint, CORS. A deterministic fake embedder and LLM keep them fast and offline.
- **Frontend (16 tests, desktop and Pixel 7):** upload → ask → sources, multiple documents and clearing, error display, keyboard upload, no sideways scroll at 375/768/1440 px, and axe WCAG 2 A/AA scans of both views.

CI runs all of this, plus a Docker build, on every push and pull request.

## Deployment

- **API:** Render free web service from [`render.yaml`](render.yaml) (Docker, `backend/`). Set `GROQ_API_KEY` in the Render dashboard. The free instance sleeps after 15 idle minutes, and documents live in memory, so they're lost when it sleeps or redeploys.
- **Frontend:** Vercel Hobby project `docuquery` (https://kathan-docuquery.vercel.app) with root directory `frontend` and `NEXT_PUBLIC_API_URL=https://document-rag-api-hhnl.onrender.com/api`.

Both are free tiers. See [SETUP.md](SETUP.md#deployment).

## Roadmap

- Stream answers token by token (server-sent events).
- Optional persistent storage per user (sign-in + object storage) instead of memory-only sessions.
- OCR for scanned PDFs.
- Hybrid search (BM25 + embeddings) and a re-ranker for better recall.
- A small evaluation set to measure answer faithfulness over time.

## Documentation

- [SETUP.md](SETUP.md): installation, configuration, running, deployment and troubleshooting.
- [docs/REPORT.md](docs/REPORT.md): project report (design, audit, fixes, testing, limitations).

## License

[MIT](LICENSE)

## Author

**Kathan Zula** · [GitHub @kathanCodes](https://github.com/kathanCodes)
