// Every call goes to this site's own address. The Next server passes /api on to the backend, so the
// session cookie stays first-party and the browser never needs to know where the backend is.

import type { FinalAnswer, Mode, Step } from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

// Tabs of one browser share the sign-in cookie, so another tab can change who is signed in. Each call says
// who this tab shows, and the server refuses it when the cookie is someone else's.
let person = "";
export const actAs = (id: string) => {
  person = id;
};
const TRIES = 3;

async function send(path: string, init: RequestInit): Promise<Response> {
  const call = () =>
    fetch(`/api${path}`, { ...init, headers: { ...init.headers, ...(person && { "X-Acting-As": person }) }, cache: "no-store" });
  let response = await call();
  // Signing in is only picking a person, so this tab can do it again: another tab changed it, or it ran out.
  for (let n = 1; n < TRIES && person && (response.status === 409 || response.status === 401); n += 1) {
    await signIn(person);
    response = await call();
  }
  return response;
}

export async function signIn(id: string): Promise<void> {
  const response = await fetch("/api/session", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: id }),
  });
  if (!response.ok) throw await failure(response);
  actAs(id);
}

async function failure(response: Response): Promise<ApiError> {
  let message = "The server did not answer properly. Please try again.";
  try {
    const body: unknown = await response.json();
    if (typeof body === "object" && body !== null && "error" in body) message = String(body.error);
  } catch {
    /* not JSON: keep the general message */
  }
  return new ApiError(response.status, message);
}

export async function api<T>(path: string, init?: { method?: string; body?: unknown; signal?: AbortSignal }): Promise<T> {
  const response = await send(path, {
    method: init?.method ?? "GET",
    headers: init?.body === undefined ? undefined : { "Content-Type": "application/json" },
    body: init?.body === undefined ? undefined : JSON.stringify(init.body),
    signal: init?.signal,
  });
  if (!response.ok) throw await failure(response);
  return (response.status === 204 ? undefined : await response.json()) as T;
}

/** A page id holds slashes and an @. Each part is encoded on its own. */
export const pagePath = (id: string) => id.split("/").map(encodeURIComponent).join("/");

export type AskEvent =
  | { type: "run"; data: { id: string; recorded: boolean; mode: Mode } }
  | { type: "step" | "step_done"; data: Step }
  | { type: "answer"; data: FinalAnswer }
  | { type: "error"; data: { message: string } };

/** Read server-sent events from a response body. Events may be split anywhere between two chunks. */
export async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<AskEvent> {
  const reader = body.pipeThrough(new TextDecoderStream() as TransformStream<Uint8Array, string>).getReader();
  let waiting = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return;
      waiting += value;
      let cut = waiting.indexOf("\n\n");
      while (cut >= 0) {
        const event = parseEvent(waiting.slice(0, cut));
        if (event) yield event;
        waiting = waiting.slice(cut + 2);
        cut = waiting.indexOf("\n\n");
      }
    }
  } finally {
    // Leaving early closes the connection, which stops the run on the server too.
    await reader.cancel().catch(() => undefined);
  }
}

function parseEvent(text: string): AskEvent | null {
  let type = "";
  let data = "";
  for (const line of text.split("\n")) {
    if (line.startsWith("event: ")) type = line.slice(7);
    if (line.startsWith("data: ")) data += line.slice(6);
  }
  return type && data ? ({ type, data: JSON.parse(data) } as AskEvent) : null;
}

export async function* ask(question: string, mode: Mode, signal: AbortSignal): AsyncGenerator<AskEvent> {
  const response = await send("/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, mode }),
    signal,
  });
  if (!response.ok) throw await failure(response);
  if (!response.body) throw new ApiError(502, "The answer stream did not open. Please try again.");
  yield* readEvents(response.body);
}
