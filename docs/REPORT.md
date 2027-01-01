# Retrieval-Augmented Question Answering over User Documents: Audit, Re-architecture and Free-Tier Deployment

**Project report** · Kathan Zula · January 2027
Repository: `kathanCodes/Document_RAG` · Live: https://kathan-docuquery.vercel.app · API: https://document-rag-api-hhnl.onrender.com/api/health

---

## Abstract

DocuQuery is a web application that answers questions about documents a user uploads, using retrieval-augmented generation (RAG): relevant passages are found by semantic search and a large language model (LLM) answers from those passages only. This report audits the project's first version against professional standards for a publicly deployed service. The audit found eighteen defects. The most serious were that the API could not start at all (it imported a module that did not exist), that all visitors shared one global document index, so any visitor could read or replace another's documents, and that an unauthenticated endpoint let anyone overwrite the server's LLM API key. The live demo was also broken, because the deployed frontend pointed at `localhost`. The backend was rebuilt as a FastAPI package with isolated per-session indexes, input limits and correct error semantics. The PyTorch embedding stack was replaced with an ONNX runtime producing identical vectors, so the API uses about 314 MB of memory and fits a free 512 MB hosting instance; a PyTorch install alone typically needs more than that. Retrieval matches questions against short passages instead of whole chunks, which raised the share of relevant questions that find their text from 8 to 12 of 12 in a small check. When the language model is unavailable, the service quotes the best-matching passages instead of failing. The work added 40 backend tests and 20 browser tests, including accessibility scans, and both tiers are deployed at no cost.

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
    API --> LLM[Groq gpt-oss-20b]
```

*Figure 1. Component view.*

**Indexing.** An uploaded file is written to a temporary file, parsed (pypdf, python-docx or plain text), normalised, and split with a recursive character splitter into chunks of at most 1,200 characters with 200 characters of overlap. The splitter prefers paragraph, then sentence, then word boundaries [2]. Chunks under 50 characters are dropped. Each chunk is then divided into passages of at most 350 characters, about one paragraph. Every passage is embedded into a 384-dimensional vector with `all-MiniLM-L6-v2` [3] and L2-normalised, so inner product equals cosine similarity. The vectors are added to the session's exact FAISS index (`IndexFlatIP`) [4].

**Answering.** The question is embedded in the same way and compared with the passages. A chunk scores as high as its best passage, and the top *k* = 5 chunks with similarity ≥ 0.25 are retrieved (small-to-big retrieval [9]). If none qualify, the service replies that the information is not in the document, without calling the LLM. Otherwise the excerpts are labelled with source and relevance and passed to the LLM with a prompt that restricts it to the provided context. The response includes the answer and the cited excerpts. If no key is configured or the LLM fails, the response quotes up to three of the best passages instead, and is labelled as quotes together with the reason.

### 2.2 Technology

FastAPI and Pydantic provide request validation and an OpenAPI description. fastembed runs the embedding model on ONNX Runtime [5], avoiding PyTorch. Groq serves the open-weight model gpt-oss-20b with low latency on a free tier; a second model is configured for when Groq retires the first. The frontend uses Next.js 16, React 19, Tailwind CSS 4 and Framer Motion.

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
| Service without the LLM                            | Not possible                                | Quoted passages, labelled as such |
| Live demo                                          | Broken (frontend called `localhost:8000`)   | Both tiers live |
| Automated tests                                    | One manual script                           | 40 backend + 20 browser tests |

## 4. Issues Identified and Resolutions

| #  | Issue                                                                                                   | Severity | Resolution |
| -- | ------------------------------------------------------------------------------------------------------- | -------- | ---------- |
| 1  | `backend/main.py` imported `core.rag_pipeline`, which did not exist: the API failed at startup.          | Critical | Restructured into the `backend/app` package with correct imports. |
| 2  | One global pipeline shared by every visitor: anyone could query or overwrite others' documents.          | Critical | `SessionStore` keyed by a random per-tab `X-Session-ID`, with LRU eviction and a 60-minute idle expiry. |
| 3  | `POST /api/configure` let any visitor replace the server's Groq API key.                                | Critical | Endpoint removed; the key comes only from the environment. |
| 4  | Deployed frontend had no `NEXT_PUBLIC_API_URL`, so it called `localhost:8000`: the live demo returned 404s. | High     | API deployed on Render; new git-linked Vercel project with the variable set. |
| 5  | `config.py` used `st.secrets` without importing Streamlit: `NameError` whenever the key was unset.      | High     | Plain environment-based `Settings` dataclass. |
| 6  | CORS allowed every origin with credentials.                                                              | High     | Explicit origin list plus a pattern for this project's preview URLs; no credentials. |
| 7  | No upload size or question rate limits on a public service backed by a metered API.                     | High     | 10 MB upload cap, 2,000 chunks per session, 6,000 chunks and 50 sessions in total, 20 questions per minute per session, 2,000-character questions. |
| 8  | Each upload replaced the index, while the UI showed an accumulating list.                                | Medium   | Uploads append; re-uploading a file name replaces its chunks, reusing the stored vectors of the others. |
| 9  | Sources cited the temporary upload file name.                                                           | Medium   | The original file name is passed through as the source. |
| 10 | Retrieval ran twice per question.                                                                        | Medium   | Retrieve once and build the context from the same results. |
| 11 | LLM failures (bad key, rate limit) were returned as if they were answers.                               | Medium   | `LLMError` with a readable reason, shown in the UI (see also 16). |
| 12 | Embeddings used sentence-transformers on PyTorch, too heavy for a 512 MB free instance.                  | Medium   | fastembed (ONNX) with the same model and dimension; ~314 MB resident. |
| 13 | Dead and stray files: `retriever.py`, a Gradio shim, a file named `=3.9.0,`, a committed index; unused heavy dependencies (LangChain, unstructured, Gradio, tiktoken). | Low | Removed; dependencies pinned and reduced to what is imported. |
| 14 | README described an older Gemini/Streamlit design; frontend claimed "documents never leave this environment" although excerpts are sent to Groq. | Low | Documentation rewritten; UI privacy note corrected. |
| 15 | The configured model `llama-3.1-8b-instant` was shut down by Groq for free accounts on 16 August 2026 [10]: every AI answer would have failed even with a valid key. | High | `openai/gpt-oss-20b`, Groq's recommended replacement; `GROQ_MODEL` takes a list, and the next model is used when one is retired. |
| 16 | Without a key, or when Groq was rate-limited, every question ended in an error. | High | The best-matching passages are quoted, labelled, with the reason. |
| 17 | One vector per 1,200-character chunk blurred its topics, and the embedding model ignores text after 256 tokens: 13 of 20 chunks of a technical report were cut off. Relevant questions were answered "not found", including two of the app's own examples. | High | Passages are embedded and matched; the surrounding chunk is the context. |
| 18 | The source viewer showed only the first 200 characters; source cards worked only with a mouse. | Medium | Full text with the matching passage highlighted; cards are buttons and the viewer is a keyboard-operable dialog. |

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
| Correct HTTP semantics                        | 400/413/415/422/429 with readable `detail` messages |
| Graceful degradation                          | Quoted passages when the LLM is missing, limited or retired |
| Reproducible builds                           | Pinned Python and npm dependencies; Dockerfile with the model baked in, non-root user |
| Automated testing and CI                      | pytest, Playwright, axe-core; GitHub Actions on Python 3.12 and 3.14, Node 24, plus a Docker build |
| Code quality                                  | Ruff lint and format, ESLint, strict TypeScript |
| Accessibility                                 | WCAG 2 A/AA scans in both views; keyboard-operable upload, source cards and dialog; `role="alert"` errors |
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
| Pipeline       | 12    | Session isolation, accumulate/replace, correct document and passage retrieved, exact quotes, LLM skipped on no match, rate limit, LRU eviction, memory limit, expiry, vector removal |
| LLM client     | 9     | Retired model replaced, reasoning kept out of answers, readable errors for a rejected key, rate limit, outage and empty reply |
| API            | 13    | Health, session header validation, upload→ask flow, cross-session denial, clearing, 415/413/400/422 validation, quoted passages on LLM errors and without a key, removed endpoint, CORS |
| UI (×2 devices)| 10    | Upload→ask→sources, multiple documents and clearing, error display, answers without an AI key, source dialog from the keyboard, keyboard upload, no horizontal scroll at 375/768/1440 px, axe WCAG 2 A/AA in both views |

### 6.3 Results

- 40/40 backend tests and 20/20 browser tests pass; Ruff, ESLint and TypeScript report no errors; `npm audit` reports 0 vulnerabilities.
- With the real model, the question "When was the peace treaty signed?" retrieved the Westphalia passage (similarity 0.56) and "How do plants make energy?" retrieved the photosynthesis passage (0.64), each above all unrelated passages.
- Retrieval was compared on a one-page insurance policy and a 20-chunk technical report, with 12 relevant and 8 off-topic questions written by hand (Table 1). The sample is small, so it shows the direction of the effect, not its exact size. Embedding passages took 2.0 s against 1.8 s for 80 whole chunks.
- The API process used about 314 MB of resident memory after loading the model and indexing a document, within the 512 MB free instance.

| Matched against | Relevant questions that find text (≥ 0.25) | Their scores | Off-topic questions rejected | Their scores |
| --- | --- | --- | --- | --- |
| Whole chunks (before) | 8 of 12 | 0.11–0.51 | 8 of 8 | at most 0.14 |
| Passages (now) | **12 of 12** | 0.28–0.76 | 8 of 8 | at most 0.24 |

*Table 1. Retrieval with a similarity threshold of 0.25.* One more question, "What is the capital of France?", reached 0.25 on the report, which mentions landmarks in Paris. In such cases the language model is instructed to say that the answer is not in the text.

- The deployed API returned the expected responses for health, upload, ask, clear, the removed `/configure` (404), and a CORS preflight from an unknown origin (refused).

## 7. Deployment

| Tier     | Platform            | Plan            | Configuration |
| -------- | ------------------- | --------------- | ------------- |
| API      | Render web service  | Free            | Docker from `backend/`, health check `/api/health`, `GROQ_API_KEY` set in the dashboard |
| Frontend | Vercel              | Hobby (free)    | Project `docuquery` at `kathan-docuquery.vercel.app`, root `frontend`, `NEXT_PUBLIC_API_URL` → Render |

The frontend calls the API directly, with CORS, instead of through a Vercel rewrite, so slow cold starts on the free API instance can't hit the proxy's timeout. The free Render instance sleeps after 15 idle minutes, so the first request after that waits about a minute. The UI wakes the API with a health check as soon as the page loads, and explains the delay if a request fails.

## 8. Limitations and Future Work

- **Ephemeral storage.** Documents live in process memory. They are lost when the free instance sleeps or redeploys, and the design runs as a single instance. Persistent per-user storage would need authentication and an object store or vector database.
- **No answer-quality evaluation.** Retrieval was checked on 20 questions only, but faithfulness and relevance were not measured. A small labelled question set scored with RAG metrics such as faithfulness and context precision [6] would allow regressions to be detected.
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
9. LangChain. *Parent document retriever.* https://python.langchain.com/docs/how_to/parent_document_retriever/
10. Groq. *Model deprecations.* https://console.groq.com/docs/deprecations
