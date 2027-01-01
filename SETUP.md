# Setup

How to install, configure, run, test and deploy DocuQuery. For an overview of the project, see the [README](README.md).

## Requirements

| Tool    | Version | Notes                                                        |
| ------- | ------- | ------------------------------------------------------------ |
| Python  | 3.12+   | 3.12 and 3.14 are tested in CI                               |
| Node.js | 20+     | 24 recommended; npm comes with it                            |
| Groq    | –       | Free API key from https://console.groq.com/keys              |
| Docker  | any     | Optional: only to build the same image Render runs          |

About 400 MB of disk is needed for Python packages and the embedding model (downloaded on first start, ~90 MB).

## Install

```bash
git clone https://github.com/kathanCodes/Document_RAG.git
cd Document_RAG

# Backend
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt   # or requirements.txt for runtime only
cd ..

# Frontend
cd frontend
npm ci
cd ..
```

## Configure

### Backend (`backend/.env`)

```bash
cp backend/.env.example backend/.env
```

| Variable               | Default                                  | Purpose                                                    |
| ---------------------- | ---------------------------------------- | ---------------------------------------------------------- |
| `GROQ_API_KEY`         | _(empty)_                                | Needed for AI answers. Without it `/api/ask` quotes the best-matching passages. |
| `GROQ_MODEL`           | `openai/gpt-oss-20b,openai/gpt-oss-120b` | Groq chat models, comma-separated. The next one is used when Groq [retires](https://console.groq.com/docs/deprecations) the first. |
| `EMBEDDING_MODEL`      | `sentence-transformers/all-MiniLM-L6-v2` | Any fastembed text model                                    |
| `MAX_UPLOAD_MB`        | `10`                                     | Largest accepted file                                       |
| `MAX_SESSIONS`         | `50`                                     | Sessions kept in memory; the least recently used is dropped |
| `SESSION_TTL_MINUTES`  | `60`                                     | Idle time before a session's documents are deleted          |
| `ASKS_PER_MINUTE`      | `20`                                     | Questions allowed per session per minute                    |
| `ALLOWED_ORIGINS`      | localhost:3000 and the Vercel domains    | Comma-separated frontend origins allowed by CORS            |
| `ALLOWED_ORIGIN_REGEX` | this team's Vercel preview URLs          | Extra origins allowed by pattern                            |

Never commit `.env`; it is git-ignored.

### Frontend (`frontend/.env.local`)

Nothing is needed locally: the dev server proxies `/api/*` to `http://localhost:8000`. To use another backend, set either:

- `NEXT_PUBLIC_API_URL=https://your-api.example.com/api` (the browser calls it directly; it must be in the backend's `ALLOWED_ORIGINS`), or
- `BACKEND_URL=http://host:port` (keeps the `/api` proxy, pointed elsewhere).

## Run

### Development

```bash
# Terminal 1: API on http://localhost:8000 (Swagger UI at /docs)
cd backend && source .venv/bin/activate
uvicorn app.main:app --reload --port 8000

# Terminal 2: UI on http://localhost:3000
cd frontend && npm run dev
```

### Production build

```bash
cd frontend && npm run build && npm run start
```

### Docker (the image Render runs)

```bash
docker build -t document-rag-api backend
docker run --rm -p 8000:8000 --env-file backend/.env document-rag-api
```

The image installs only runtime dependencies, bakes in the embedding model so cold starts don't download it, runs as a non-root user and listens on `$PORT` (default 8000).

## Scripts

| Where      | Command                     | What it does                                   |
| ---------- | --------------------------- | ---------------------------------------------- |
| `backend`  | `pytest`                    | 40 unit and API tests (no network, no key)     |
| `backend`  | `ruff check .`              | Lint                                           |
| `backend`  | `ruff format .`             | Format                                         |
| `frontend` | `npm run dev`               | Dev server with hot reload                     |
| `frontend` | `npm run build` / `start`   | Production build and server                    |
| `frontend` | `npm run lint`              | ESLint                                         |
| `frontend` | `npm run typecheck`         | TypeScript, no emit                            |
| `frontend` | `npm run test:e2e`          | Playwright + axe (builds and starts on :3100)  |

## Tests

```bash
cd backend && pytest
cd frontend && npx playwright install chromium   # first time only
cd frontend && npm run test:e2e
```

The frontend tests mock the API with `page.route`, so they don't need the backend running. To run one browser project: `npx playwright test --project=desktop`.

## Deployment

Both services run on free tiers; nothing here needs a paid plan.

### API on Render (free)

1. Render dashboard → **New → Blueprint** → pick this repository. Render reads [`render.yaml`](render.yaml): a Docker web service on the `free` plan, rooted at `backend/`, health check `/api/health`.
   (Already created as `document-rag-api`: https://document-rag-api-hhnl.onrender.com.)
2. In the service's **Environment** tab, add `GROQ_API_KEY` (free: https://console.groq.com/keys). Until then the app answers with quoted passages.
3. If the frontend lives on another domain, add it to `ALLOWED_ORIGINS`.

Free-plan behaviour: the instance sleeps after 15 minutes without requests and takes about a minute to wake, and has 512 MB of memory (this service uses about 320 MB). Documents are kept in memory, so they're lost when it sleeps or redeploys.

### Frontend on Vercel (Hobby)

1. Vercel → **Add New → Project** → import this repository, **Root Directory** `frontend`.
   (Already created as `docuquery`: https://kathan-docuquery.vercel.app.)
2. Add the environment variable `NEXT_PUBLIC_API_URL=https://document-rag-api-hhnl.onrender.com/api`.
3. Every push deploys: `main` to production, other branches to preview URLs.

### After merging the upgrade branch

The Render service currently deploys the `upgrade/industry-standard` branch. After merging, change **Settings → Branch** to `main`.

## Troubleshooting

| Symptom                                                    | Fix                                                                                       |
| ---------------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| "Can't reach the server…" in the UI                        | The API isn't running (locally) or is waking up (Render). Wait a minute and retry.        |
| Banner: "AI answers are switched off on this server"       | Set `GROQ_API_KEY` in `backend/.env` (locally) or the Render dashboard, then restart.    |
| Answer marked "Best-matching passages" despite a key       | The note above the answer gives the reason: key rejected, rate limit, or model retired (set `GROQ_MODEL`). |
| 429 "Limit of 20 questions per minute"                     | Wait a minute, or raise `ASKS_PER_MINUTE`.                                                |
| 413 on upload                                              | File is over `MAX_UPLOAD_MB`.                                                             |
| 422 "No text could be extracted"                           | The PDF is scanned (images only). OCR isn't supported yet.                                |
| CORS error in the browser console                          | Add the frontend's origin to `ALLOWED_ORIGINS` on the API.                                |
| Documents disappeared                                      | The session expired (1 hour idle), the tab was closed, or the free instance slept.       |
| `faiss … swigfaiss_avx2` "not found" in logs               | Harmless: FAISS falls back to its generic build.                                         |
| Port 3000/8000 busy                                        | `fuser -k 3000/tcp` (Linux) or run on another port with `-p` / `--port`.                  |
