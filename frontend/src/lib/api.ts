/**
 * api.ts — Backend fetch wrapper
 * ================================
 * All calls to the FastAPI backend go through here.
 *
 * NEXT_PUBLIC_API_URL points at the deployed API (e.g. https://<service>.onrender.com/api).
 * When it is unset (local dev), requests go to /api and next.config.ts proxies them to localhost:8000.
 *
 * Each browser tab gets a random session ID, sent as the X-Session-ID header. The backend keeps a
 * separate in-memory index per session, so visitors never see each other's documents.
 */

const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "/api").replace(/\/$/, "");
const SESSION_KEY = "docuquery-session-id";

function sessionId(): string {
  if (typeof window === "undefined") return "server-render";
  let id = window.sessionStorage.getItem(SESSION_KEY);
  if (!id) {
    id = window.crypto.randomUUID();
    window.sessionStorage.setItem(SESSION_KEY, id);
  }
  return id;
}

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${endpoint}`, {
      ...options,
      headers: { "X-Session-ID": sessionId(), ...options.headers },
    });
  } catch {
    throw new ApiError(
      "Can't reach the server. The free backend sleeps when idle — wait a minute and try again.",
      0,
    );
  }

  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const detail = body?.detail;
    // FastAPI validation errors arrive as a list of {msg} objects.
    const message = Array.isArray(detail)
      ? detail.map((d: { msg?: string }) => d.msg).join("; ")
      : detail || `Request failed (${res.status})`;
    throw new ApiError(message, res.status);
  }

  return res.json();
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

// ─── Types ───

export interface HealthResponse {
  status: string;
  version: string;
  api_key_configured: boolean;
  pipeline_ready: boolean;
  document_indexed: boolean;
}

export interface UploadResponse {
  status: string;
  filename: string;
  chunks: number;
  total_chunks: number;
  documents: string[];
}

export interface Source {
  source: string;
  chunk_index: number;
  similarity: number;
  /** The passage that matched the question: an exact quote of `text`. */
  preview: string;
  /** The whole chunk around it, which is what the AI model reads. */
  text: string;
}

export interface AskResponse {
  answer: string;
  /** "ai": written by the language model. "passages": quotes only, because no model was available. */
  mode: "ai" | "passages";
  /** Why the answer is not from the AI model, if so. */
  notice: string | null;
  sources: Source[];
  retrieved_chunks: number;
  question: string;
}

export interface StatsResponse {
  indexed: boolean;
  total_chunks: number;
  sources: string[];
  embedding_model?: string;
  llm_model?: string | null;
}

// ─── API Functions ───

export const api = {
  health: () => request<HealthResponse>("/health"),

  upload: (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    // No Content-Type header: the browser sets it with the multipart boundary.
    return request<UploadResponse>("/upload", { method: "POST", body: formData });
  },

  ask: (question: string, topK = 5) => request<AskResponse>("/ask", json({ question, top_k: topK })),

  stats: () => request<StatsResponse>("/stats"),

  clearDocuments: () => request<{ status: string }>("/documents", { method: "DELETE" }),
};

export const errorMessage = (err: unknown, fallback: string) =>
  err instanceof Error && err.message ? err.message : fallback;
