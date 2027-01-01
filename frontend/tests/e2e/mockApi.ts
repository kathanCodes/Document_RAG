import type { Page, Route } from "@playwright/test";

export interface MockOptions {
  apiKeyConfigured?: boolean;
  askStatus?: number;
  /** Answer with quoted passages and this notice, as the backend does when the AI model is unavailable. */
  passagesNotice?: string;
}

/** Fake backend: keeps the uploaded document list per test and records the session header. */
export async function mockApi(page: Page, opts: MockOptions = {}) {
  const state = { documents: [] as string[], sessionIds: new Set<string>() };
  const reply = (route: Route, status: number, body: unknown) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    const sid = req.headers()["x-session-id"];
    if (sid) state.sessionIds.add(sid);

    if (path.endsWith("/health"))
      return reply(route, 200, {
        status: "healthy",
        version: "2.0.0",
        api_key_configured: opts.apiKeyConfigured ?? true,
        pipeline_ready: true,
        document_indexed: state.documents.length > 0,
      });
    if (path.endsWith("/upload")) {
      const name = /filename="([^"]+)"/.exec(req.postData() ?? "")?.[1] ?? "file.txt";
      if (!state.documents.includes(name)) state.documents.push(name);
      return reply(route, 200, {
        status: "indexed",
        filename: name,
        chunks: 4,
        total_chunks: state.documents.length * 4,
        documents: state.documents,
      });
    }
    if (path.endsWith("/ask")) {
      if (opts.askStatus && opts.askStatus !== 200)
        return reply(route, opts.askStatus, { detail: "Limit of 20 questions per minute reached." });
      const { question } = req.postDataJSON();
      return reply(route, 200, {
        answer: opts.passagesNotice
          ? `“Water damage is covered when caused by a burst pipe.” (${state.documents[0]})`
          : `The policy covers water damage. (${question})`,
        mode: opts.passagesNotice ? "passages" : "ai",
        notice: opts.passagesNotice ?? null,
        question,
        retrieved_chunks: 1,
        sources: [
          {
            source: state.documents[0],
            chunk_index: 0,
            similarity: 0.82,
            preview: "Water damage is covered when caused by a burst pipe.",
            text: "Section 2.\nWater damage is covered when caused by a burst pipe. Floods are excluded.",
          },
        ],
      });
    }
    if (path.endsWith("/documents")) {
      state.documents = [];
      return reply(route, 200, { status: "cleared" });
    }
    if (path.endsWith("/stats"))
      return reply(route, 200, {
        indexed: state.documents.length > 0,
        total_chunks: state.documents.length * 4,
        sources: state.documents,
      });
    return reply(route, 404, { detail: "Not found" });
  });
  return state;
}

export const textFile = (name: string) => ({
  name,
  mimeType: "text/plain",
  buffer: Buffer.from("Water damage is covered when caused by a burst pipe."),
});
