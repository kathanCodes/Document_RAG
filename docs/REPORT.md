# Retrieval-Augmented Question Answering over User Documents: Audit, Re-architecture and Free-Tier Deployment

**Project report** · Kathan Zula · December 2026
Repository: `kathanCodes/Document_RAG` · Live: https://kathan-docuquery.vercel.app · API: https://document-rag-api-hhnl.onrender.com/api/health

---

## Abstract

DocuQuery is a web application that answers questions about documents a user uploads, using retrieval-augmented generation (RAG): relevant passages are found by semantic search and a large language model (LLM) answers from those passages only. This report audits the project's first version against professional standards for a publicly deployed service. The audit found fourteen defects. The most serious were that the API could not start at all (it imported a module that did not exist), that all visitors shared one global document index, so any visitor could read or replace another's documents, and that an unauthenticated endpoint let anyone overwrite the server's LLM API key. The live demo was also broken, because the deployed frontend pointed at `localhost`. The backend was rebuilt as a FastAPI package with isolated per-session indexes, input limits and correct error semantics. The PyTorch embedding stack was replaced with an ONNX runtime producing identical vectors, so the API uses about 314 MB of memory and fits a free 512 MB hosting instance; a PyTorch install alone typically needs more than that. The work added 26 backend tests and 16 browser tests, including accessibility scans, and both tiers are now deployed at no cost.

## 1. Introduction

### 1.1 Background

LLMs answer fluently but can state things that are not true ("hallucinate"), and they know nothing about a user's private documents. RAG addresses both problems [1]: the system retrieves passages from the user's own corpus and instructs the model to answer from them, which grounds the answer and makes it checkable against cited sources.

### 1.2 Objectives

1. Let a user upload common document formats (PDF, DOCX, TXT) and ask natural-language questions about them.
2. Produce answers grounded in, and traceable to, the uploaded text.
3. Operate safely as a public demo: no cross-user data exposure, bounded resource use, and no way for visitors to change server configuration.
4. Run entirely on free hosting tiers.

### 1.3 Scope

This report covers the audit of the original code, the fixes and improvements, the testing method, and the deployment. It does not attempt a formal evaluation of answer quality (see §8).

## 2. System Overview

### 2.1 Architecture

The system has two tiers (Figure 1). A Next.js single-page interface runs in the browser and calls a FastAPI service over HTTPS. The service holds a `RAGEngine` with one shared embedding model and LLM client, and a `SessionStore` that maps each browser session to its own vector index.

```mermaid
flowchart LR
    UI[Next.js UI] -- "HTTPS + X-Session-ID" --> API[FastAPI]
    API --> SS[(SessionStore: per-session FAISS indexes)]
    API --> EMB[fastembed MiniLM-L6-v2]
    API --> LLM[Groq Llama 3.1 8B]
```

*Figure 1. Component view.*

**Indexing.** An uploaded file is written to a temporary file, parsed (pypdf, python-docx or plain text), normalised, and split with a recursive character splitter into chunks of at most 1,200 characters with 200 characters of overlap. The splitter prefers paragraph, then sentence, then word boundaries [2]. Chunks under 50 characters are dropped. Each chunk is embedded into a 384-dimensional vector with `all-MiniLM-L6-v2` [3] and L2-normalised, so inner product equals cosine similarity. The vectors are added to the session's exact FAISS index (`IndexFlatIP`) [4].

**Answering.** The question is embedded in the same way, and the top *k* = 5 chunks with similarity ≥ 0.25 are retrieved. If none qualify, the service replies that the information is not in the document, without calling the LLM. Otherwise the excerpts are labelled with source and relevance and passed to the LLM with a prompt that restricts it to the provided context. The response includes the answer and the cited excerpts.

### 2.2 Technology

FastAPI and Pydantic provide request validation and an OpenAPI description. fastembed runs the embedding model on ONNX Runtime [5], avoiding PyTorch. Groq serves Llama 3.1 8B with low latency on a free tier. The frontend uses Next.js 16, React 19, Tailwind CSS 4 and Framer Motion.

## 3. Features and Current Status

| Feature                                            | Status before audit                         | Status now |
| -------------------------------------------------- | ------------------------------------------- | ---------- |
| Upload PDF/DOCX/TXT                                | Not working (API could not start)           | Working    |
| Several documents per user                         | UI listed them; API kept only the last one  | Working; re-upload replaces |
| Grounded answers with sources                      | Not working (API could not start)           | Working    |
| Cited source names                                 | Showed temporary names (`tmpyv_ryymu.pdf`)  | Original file names |
| Isolation between visitors                         | None (one global index)                     | Per-session indexes |
| Clear documents                                    | Missing                                     | Working    |
| Error reporting                                    | LLM errors returned as answers              | HTTP status codes and UI messages |
| Live demo                                          | Broken (frontend called `localhost:8000`)   | API live; frontend preview per push |
| Automated tests                                    | One manual script                           | 26 backend + 16 browser tests |

## 4. Issues Identified and Resolutions

| #  | Issue                                                                                                   | Severity | Resolution |
| -- | ------------------------------------------------------------------------------------------------------- | -------- | ---------- |
| 1  | `backend/main.py` imported `core.rag_pipeline`, which did not exist: the API failed at startup.          | Critical | Restructured into the `backend/app` package with correct imports. |
| 2  | One global pipeline shared by every visitor: anyone could query or overwrite others' documents.          | Critical | `SessionStore` keyed by a random per-tab `X-Session-ID`, with LRU eviction and a 60-minute idle expiry. |
| 3  | `POST /api/configure` let any visitor replace the server's Groq API key.                                | Critical | Endpoint removed; the key comes only from the environment. |
| 4  | Deployed frontend had no `NEXT_PUBLIC_API_URL`, so it called `localhost:8000`: the live demo returned 404s. | High     | API deployed on Render; new git-linked Vercel project with the variable set. |
| 5  | `config.py` used `st.secrets` without importing Streamlit: `NameError` whenever the key was unset.      | High     | Plain environment-based `Settings` dataclass. |
| 6  | CORS allowed every origin with credentials.                                                              | High     | Explicit origin list plus a pattern for this project's preview URLs; no credentials. |
| 7  | No upload size or question rate limits on a public service backed by a metered API.                     | High     | 10 MB upload cap, 2,000 chunks and 50 sessions max, 20 questions per minute per session, 2,000-character questions. |
| 8  | Each upload replaced the index, while the UI showed an accumulating list.                                | Medium   | Uploads append; re-uploading a file name replaces its chunks, reusing the stored vectors of the others. |
| 9  | Sources cited the temporary upload file name.                                                           | Medium   | The original file name is passed through as the source. |
| 10 | Retrieval ran twice per question.                                                                        | Medium   | Retrieve once and build the context from the same results. |
| 11 | LLM failures (bad key, rate limit) were returned as if they were answers.                               | Medium   | `LLMError` mapped to 503, 429 or 502 and shown in the UI. |
| 12 | Embeddings used sentence-transformers on PyTorch, too heavy for a 512 MB free instance.                  | Medium   | fastembed (ONNX) with the same model and dimension; ~314 MB resident. |
| 13 | Dead and stray files: `retriever.py`, a Gradio shim, a file named `=3.9.0,`, a committed index; unused heavy dependencies (LangChain, unstructured, Gradio, tiktoken). | Low | Removed; dependencies pinned and reduced to what is imported. |
| 14 | README described an older Gemini/Streamlit design; frontend claimed "documents never leave this environment" although excerpts are sent to Groq. | Low | Documentation rewritten; UI privacy note corrected. |

The frontend audit also found four smaller defects:
- The lockfile was out of sync with `package.json`, so `npm ci` failed.
- Next.js 16.3.1 had critical security advisories. It was upgraded to 16.5.1, and `npm audit` now reports 0 vulnerabilities.
- The upload area could not be reached by keyboard.
- A header-merging bug in the API client would have discarded the JSON content type if a caller passed its own headers.

## 5. Industry Expectations and Improvements Implemented

| Expectation for a public AI web service      | Implementation |
| -------------------------------------------- | -------------- |
| Tenant isolation                              | Per-session indexes; session IDs validated (8–64 safe characters) |
| Secrets never exposed or settable by clients  | Key only from the environment; `.env` git-ignored; `.env.example` provided |
| Abuse and cost controls                       | Size, type, rate, session and chunk limits; LLM skipped when retrieval finds nothing |
| Correct HTTP semantics                        | 400/413/415/422/429/502/503 with readable `detail` messages |
| Reproducible builds                           | Pinned Python and npm dependencies; Dockerfile with the model baked in, non-root user |
| Automated testing and CI                      | pytest, Playwright, axe-core; GitHub Actions on Python 3.12 and 3.14, Node 24, plus a Docker build |
| Code quality                                  | Ruff lint and format, ESLint, strict TypeScript |
| Accessibility                                 | WCAG 2 A/AA scans in both views; keyboard-operable upload; `role="alert"` errors |
| Security headers                              | `nosniff`, `X-Frame-Options: DENY`, referrer and permissions policies; `X-Powered-By` removed |
| Honest privacy disclosure                     | UI explains in-memory storage, expiry, and that excerpts go to Groq |
| Infrastructure as code                        | `render.yaml` blueprint on the free plan |

## 6. Testing and Evaluation

### 6.1 Method

Backend tests replace the embedding model with a deterministic hashed bag-of-words embedder and the LLM with a recording fake. Tests therefore run offline in under a second and can check exactly what reached the LLM. Frontend tests run a production build in Chromium (desktop and Pixel 7 profiles) against a mocked API. Finally, the real stack was exercised end to end:
- locally: the real model, uvicorn, and the Next.js proxy, driven by Playwright through the UI;
- against the deployed Render service, using curl.

### 6.2 Coverage

| Area           | Tests | What is checked |
| -------------- | ----- | --------------- |
| Documents      | 6     | Whitespace cleaning, chunk size and metadata, source naming, DOCX parsing, unsupported and empty files |
| Pipeline       | 8     | Session isolation, accumulate/replace, correct document retrieved, LLM skipped on no match, rate limit, LRU eviction, expiry, vector removal |
| API            | 12    | Health, session header validation, upload→ask flow, cross-session denial, clearing, 415/413/400/422 validation, LLM error mapping, removed endpoint, CORS |
| UI (×2 devices)| 8     | Upload→ask→sources, multiple documents and clearing, error display, keyboard upload, no horizontal scroll at 375/768/1440 px, axe WCAG 2 A/AA in both views |

### 6.3 Results

- 26/26 backend tests and 16/16 browser tests pass; Ruff, ESLint and TypeScript report no errors; `npm audit` reports 0 vulnerabilities.
- With the real model, the question "When was the peace treaty signed?" retrieved the Westphalia passage (similarity 0.56) and "How do plants make energy?" retrieved the photosynthesis passage (0.64), each above all unrelated passages.
- The API process used about 314 MB of resident memory after loading the model and indexing a document, within the 512 MB free instance.
- The deployed API returned the expected responses for health, upload, ask (503 until a key is configured), clear, the removed `/configure` (404), and a CORS preflight from an unknown origin (refused).

## 7. Deployment

| Tier     | Platform            | Plan            | Configuration |
| -------- | ------------------- | --------------- | ------------- |
| API      | Render web service  | Free            | Docker from `backend/`, health check `/api/health`, `GROQ_API_KEY` set in the dashboard |
| Frontend | Vercel              | Hobby (free)    | Project `docuquery` at `kathan-docuquery.vercel.app`, root `frontend`, `NEXT_PUBLIC_API_URL` → Render |

The frontend calls the API directly, with CORS, instead of through a Vercel rewrite, so slow cold starts on the free API instance can't hit the proxy's timeout. The free Render instance sleeps after 15 idle minutes, so the first request after that waits about a minute. The UI wakes the API with a health check as soon as the page loads, and explains the delay if a request fails.

## 8. Limitations and Future Work

- **Ephemeral storage.** Documents live in process memory. They are lost when the free instance sleeps or redeploys, and the design runs as a single instance. Persistent per-user storage would need authentication and an object store or vector database.
- **No answer-quality evaluation.** Retrieval was spot-checked, but faithfulness and relevance were not measured. A small labelled question set scored with RAG metrics such as faithfulness and context precision [6] would allow regressions to be detected.
- **Scanned PDFs** yield no text; OCR is not supported.
- **Retrieval** is dense-only with a fixed threshold. Hybrid lexical and dense search and a cross-encoder re-ranker typically improve recall on keyword-heavy questions.
- **Streaming.** Answers arrive only once complete; server-sent events would improve perceived latency.
- **Prompt injection.** A document can contain instructions aimed at the model. The prompt restricts the model to the context, but this is not a guarantee [7].

## References

1. P. Lewis et al. "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks." *NeurIPS*, 2020. https://arxiv.org/abs/2005.11401
2. LangChain. *Recursively split by character.* https://python.langchain.com/docs/how_to/recursive_text_splitter/
3. N. Reimers and I. Gurevych. "Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks." *EMNLP*, 2019. https://arxiv.org/abs/1908.10084
4. J. Johnson, M. Douze and H. Jégou. "Billion-scale similarity search with GPUs." *IEEE Transactions on Big Data*, 2019. https://arxiv.org/abs/1702.08734
5. Qdrant. *FastEmbed documentation.* https://qdrant.github.io/fastembed/
6. S. Es et al. "RAGAS: Automated Evaluation of Retrieval Augmented Generation." 2023. https://arxiv.org/abs/2309.15217
7. OWASP. *Top 10 for Large Language Model Applications: LLM01 Prompt Injection.* https://genai.owasp.org/
8. W3C. *Web Content Accessibility Guidelines (WCAG) 2.2*, 2023. https://www.w3.org/TR/WCAG22/
