import { act, fireEvent, render, screen } from "@testing-library/react";
import { vi } from "vitest";
import Nav from "@/app/components/Nav";
import { Connection } from "@/app/components/Waiting";
import { AskingProvider } from "@/app/lib/asking";
import { SessionProvider } from "@/app/lib/session";
import AskPage from "@/app/page";

export const PEOPLE = [
  { id: "new_hire", name: "Noor", title: "New hire", groups: ["everyone"], is_admin: false },
  {
    id: "security_engineer",
    name: "Seo",
    title: "Security engineer",
    groups: ["everyone", "security"],
    is_admin: false,
  },
];
export const PAGE = {
  id: "security/tls@2026-01-01",
  source: "security/tls",
  title: "TLS rules",
  url: null,
  groups: ["security"],
  effective_from: "2026-01-01",
  effective_to: null,
  current: true,
  body: "## Versions\n\nOld text. TLS 1.3 must be used for new work. More text.",
  passages: [{ id: "tls#1", heading: "TLS rules", kind: "text", start_char: 13, end_char: 70 }],
  versions: [{ id: "security/tls@2026-01-01", current: true, effective_from: "2026-01-01", effective_to: null }],
};
export const QUOTE = {
  chunk_id: "tls#1",
  quote: "TLS 1.3 must be used for new work",
  document_id: PAGE.id,
  title: PAGE.title,
  heading: PAGE.title,
  effective_from: "2026-01-01",
  current: true,
  start: 10,
  end: 43,
};
export const REFUSAL = "I can't find this in the pages you can open.";
const TOTALS = { input_tokens: 1, output_tokens: 1, cost_usd: 0.0006, latency_ms: 3700, model: "m" };
const FOUND = {
  status: "verified",
  sentences: [{ text: "Use TLS 1.3.", citations: [QUOTE], calculation: null, problems: [] }],
};

const event = (name: string, data: unknown) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;
const gone = () => new Response('{"error":"The server is busy."}', { status: 503 });

interface Over {
  live?: boolean;
  answer?: object;
  /** The question that two people get different answers to. */
  contrast?: { question: string; other: string };
  documents?: object[];
}

/** A pretend backend. As the real one it holds two sessions, and a request gets the one that it names. Only the
    security engineer gets an answer. */
export function backend(over: Over = {}) {
  let user = "security_engineer";
  let beside = "";
  const asked: string[] = [];
  const held: (() => void)[] = [];
  /** `down` is what the server can't do now. `hold` makes each answer wait until it is let go. `limited` is how many
      seconds each person has to wait before they may ask again. */
  const state = { down: [] as string[], hold: false, limited: {} as Record<string, number> };
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (state.down.some((part) => url.startsWith(part))) return gone();
    if (url === "/api/session" && init?.method === "POST") {
      const body = JSON.parse(String(init.body)) as { user_id: string; beside: boolean };
      if (body.beside) beside = body.user_id;
      else user = body.user_id;
      return Response.json({});
    }
    const named = new Headers(init?.headers).get("X-Acting-As") ?? user;
    if (named !== user && named !== beside) return new Response('{"error":"Someone else."}', { status: 409 });
    if (url === "/api/session")
      return Response.json({
        user: PEOPLE.find((person) => person.id === named),
        people: PEOPLE,
        live: over.live ?? true,
        budget: { spent_usd: 0, cap_usd: 2 },
        public: true,
        library: [
          { name: "everyone", pages: 1 },
          { name: "security", pages: 1 },
        ],
      });
    if (url === "/api/suggested")
      return Response.json({ questions: ["Suggested first?"], contrast: over.contrast ?? null });
    if (url === "/api/documents") return Response.json({ documents: over.documents ?? [] });
    if (url.startsWith("/api/documents/"))
      return named === "security_engineer" ? Response.json(PAGE) : new Response('{"error":"no"}', { status: 404 });
    const wait = state.limited[named];
    if (wait)
      return new Response('{"error":"6 questions a minute is the limit."}', {
        status: 429,
        headers: { "Retry-After": String(wait) },
      });
    asked.push(named);
    if (state.hold) await new Promise<void>((go) => held.push(go));
    const refused = { status: "not_found", sentences: [], text: REFUSAL };
    const answer = over.answer ?? (named === "security_engineer" ? FOUND : refused);
    return new Response(
      event("run", { id: `run-of-${named}`, recorded: false, mode: "agent" }) +
        event("answer", { text: "", notes: [], run_id: `run-of-${named}`, totals: TOTALS, ...answer }),
    );
  });
  return {
    asked,
    state,
    letGo: () => act(async () => held.splice(0).forEach((go) => go())),
    signedIn: () => user,
  };
}

/** A page of the app with everything that is around it. */
export const inApp = (page: React.ReactNode) =>
  render(
    <SessionProvider>
      <AskingProvider>
        <Nav />
        <Connection />
        {page}
      </AskingProvider>
    </SessionProvider>,
  );

export async function openAsk() {
  const view = inApp(<AskPage />);
  await screen.findByPlaceholderText(/know\?/);
  return view;
}

export async function ask(question: string) {
  fireEvent.change(screen.getByLabelText("Your question"), { target: { value: question } });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
  });
}

/** Pick someone in the side bar. */
export const pick = (name: RegExp) => fireEvent.click(screen.getByRole("button", { name }));
export const NOOR = /^Noor\s*New hire$/;
export const SEO = /^Seo\s*Security engineer$/;
