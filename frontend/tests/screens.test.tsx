import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import EvaluationPage from "@/app/evaluation/page";
import NotFound from "@/app/not-found";
import { SessionProvider } from "@/app/lib/session";
import PagePage from "@/app/pages/[...id]/page";
import PagesPage from "@/app/pages/page";
import RunPage from "@/app/runs/[id]/page";

const route = vi.hoisted(() => ({
  params: {} as Record<string, string | string[]>,
  search: "",
  router: { push: vi.fn() },
}));
vi.mock("next/navigation", () => ({
  usePathname: () => "/",
  useParams: () => route.params,
  useRouter: () => route.router,
  useSearchParams: () => new URLSearchParams(route.search),
}));

const ADMIN = { id: "admin", name: "Ada", title: "Knowledge admin", groups: ["everyone"], is_admin: true };

function open(page: ReactNode, params: typeof route.params, answers: Record<string, unknown>, over = {}) {
  route.params = params;
  const session = {
    user: ADMIN,
    people: [ADMIN],
    live: true,
    budget: { spent_usd: 0, cap_usd: 2 },
    public: false,
    library: [],
    ...over,
  };
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const body = { "/api/session": session, ...answers }[init?.method === "DELETE" ? `DELETE ${url}` : url];
    return body ? Response.json(body) : new Response('{"error":"Not found."}', { status: 404 });
  });
  render(<SessionProvider>{page}</SessionProvider>);
}

describe("a handbook page", () => {
  const page = {
    id: "leave@2026-01-01",
    source: "leave",
    title: "Leave",
    url: null,
    groups: ["everyone"],
    effective_from: "2026-01-01",
    effective_to: null as string | null,
    current: true,
    body: "## Sick leave\n\nTell someone.\n\n## Holiday\n\nAsk first.\n\n### Carrying days over\n\nUp to five.\n\n#### Small print\n\nNone.",
    passages: [],
    versions: [
      { id: "leave@2025-01-01", current: false, effective_from: "2025-01-01", effective_to: "2026-01-01" },
      { id: "leave@2026-01-01", current: true, effective_from: "2026-01-01", effective_to: null },
    ],
  };

  it("lists its headings, and each one leads to a heading that is there", async () => {
    open(<PagePage />, { id: ["leave@2026-01-01"] }, { "/api/documents/leave%402026-01-01": page });
    const outline = await screen.findByRole("navigation", { name: "On this page" });
    const links = within(outline).getAllByRole("link");
    expect(links.map((link) => link.textContent)).toEqual(["Sick leave", "Holiday", "Carrying days over"]);
    for (const link of links) {
      const target = document.getElementById(link.getAttribute("href")!.slice(1));
      expect(target).toHaveTextContent(link.textContent);
    }
  });

  it("is removed by the admin after a second click, and says what happens to the older version", async () => {
    const at = "/api/documents/leave%402026-01-01";
    const job = { id: "j1", document_id: page.id, removal: true, status: "running", error: null as string | null };
    const answers = { [at]: page, [`DELETE ${at}`]: { job_id: "j1" }, "/api/jobs": { jobs: [job] } };
    open(<PagePage />, { id: [page.id] }, answers);
    fireEvent.click(await screen.findByRole("button", { name: "Remove this version" }));
    expect(screen.getByText(/The version from 1 Jan 2025 will be in force again/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Remove it" }));
    expect(screen.getByRole("button", { name: "Removing…" })).toBeDisabled(); // at once, so a double click sends one
    expect(route.router.push).not.toHaveBeenCalled();
    job.status = "done";
    await waitFor(() => expect(route.router.push).toHaveBeenCalledWith("/pages"), { timeout: 2000 });
  });

  it("says why it could not be removed", async () => {
    const at = "/api/documents/leave%402026-01-01";
    const failed = { id: "j1", document_id: page.id, removal: true, status: "failed", error: "the database is away" };
    const alone = { ...page, versions: page.versions.slice(1) };
    const answers = { [at]: alone, [`DELETE ${at}`]: { job_id: "j1" }, "/api/jobs": { jobs: [failed] } };
    open(<PagePage />, { id: [page.id] }, answers);
    fireEvent.click(await screen.findByRole("button", { name: "Remove this page" }));
    expect(screen.getByText(/Nobody will find it any more/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Remove it" }));
    expect(
      await screen.findByText(/It could not be removed: the database is away/, {}, { timeout: 2000 }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Remove it" })).toBeEnabled();
  });

  it("can't be removed by anyone else, or in the public demo", async () => {
    for (const over of [{ user: { ...ADMIN, is_admin: false } }, { public: true }]) {
      open(<PagePage />, { id: [page.id] }, { "/api/documents/leave%402026-01-01": page }, over);
      await screen.findByRole("navigation", { name: "On this page" });
      expect(screen.queryByRole("button", { name: /Remove/ })).not.toBeInTheDocument();
      cleanup();
    }
  });

  it("shows which version is in force", async () => {
    open(
      <PagePage />,
      { id: ["leave@2025-01-01"] },
      { "/api/documents/leave%402025-01-01": { ...page, id: "leave@2025-01-01" } },
    );
    const versions = within(await screen.findByRole("navigation", { name: "Versions of this page" })).getAllByRole(
      "link",
    );
    expect(versions[0]).toHaveTextContent("In force");
    expect(versions[1]).toHaveAttribute("aria-current", "page");
  });

  it("doesn't call a page replaced, or in force, before it has started", async () => {
    const later = { ...page, id: "leave@2099-01-01", effective_from: "2099-01-01", current: false };
    open(<PagePage />, { id: ["leave@2099-01-01"] }, { "/api/documents/leave%402099-01-01": later });
    expect(await screen.findByText("This version is not in force yet.")).toBeInTheDocument();
    expect(screen.queryByText(/replaced by a newer one/)).not.toBeInTheDocument();
  });

  it.each(["leave@2025-01-01", "leave@2026-01-01"])("compares old with new, whichever is open: %s", async (id) => {
    const old = {
      ...page,
      id: "leave@2025-01-01",
      effective_from: "2025-01-01",
      body: page.body.replace("five", "three"),
    };
    const answers = { "/api/documents/leave%402025-01-01": old, "/api/documents/leave%402026-01-01": page };
    open(<PagePage />, { id: [id] }, answers);
    fireEvent.click(await screen.findByRole("button", { name: "What changed" }));
    expect((await screen.findByText("three")).tagName).toBe("DEL");
    expect(screen.getByText("five").tagName).toBe("INS");
    expect(screen.getByText(/1 edited, 0 added, 0 removed/)).toBeInTheDocument();
    expect(screen.queryByText("Ask first.")).not.toBeInTheDocument();
  });

  it("says so when the page can't be opened", async () => {
    document.title = "Pages · Handbook";
    open(<PagePage />, { id: ["secret@2026-01-01"] }, {});
    expect(await screen.findByRole("alert")).toHaveTextContent("Not found.");
    // Trying again can't help here. The way back can.
    expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "All pages" })).toBeInTheDocument();
    expect(document.title).toBe("Not found · Handbook");
  });
});

describe("every screen that reads from the server", () => {
  it("shows that it is loading, says what went wrong, and can try again", async () => {
    const answers: Record<string, unknown> = {};
    open(<PagesPage />, {}, answers);
    expect(await screen.findByRole("status")).toHaveTextContent("Loading");
    expect(await screen.findByRole("alert")).toHaveTextContent("Not found.");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    answers["/api/documents"] = { documents: [] };
    cleanup();
    open(<PagesPage />, {}, answers);
    expect(await screen.findByText(/No page matches/)).toBeInTheDocument();
  });

  it("has somewhere to go from an address with nothing at it", () => {
    render(<NotFound />);
    expect(screen.getByRole("heading", { name: "There is nothing at this address" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "look through the pages" })).toHaveAttribute("href", "/pages");
  });
});

describe("the list of pages", () => {
  const listed = (title: string, group: string) => ({
    id: `${title}@1`,
    source: title,
    title,
    groups: [group],
    effective_from: "2026-01-01",
    effective_to: null,
    current: true,
    chars: 1,
    passages: 1,
  });

  it("starts with the group in the address", async () => {
    route.search = "group=security";
    const documents = [listed("Holidays", "everyone"), listed("Tokens", "security")];
    open(
      <PagesPage />,
      {},
      { "/api/documents": { documents } },
      { user: { ...ADMIN, groups: ["everyone", "security"] } },
    );
    expect(await screen.findByRole("link", { name: "Tokens" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Holidays" })).not.toBeInTheDocument();
    route.search = "";
  });
});

describe("adding a page", () => {
  const answers = { "/api/documents": { documents: [] }, "/api/jobs": { jobs: [] } };
  const fill = () => {
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Parking" } });
    fireEvent.change(screen.getByLabelText("Text, in Markdown"), { target: { value: "The garage closes at 22:00." } });
    return screen.getByRole("button", { name: "Add the page", hidden: true });
  };

  it("takes a page when there is an API key", async () => {
    open(<PagesPage />, {}, answers);
    await screen.findByText("Add a page");
    expect(screen.queryByText(/needs an OpenAI API key/)).not.toBeInTheDocument();
    expect(fill()).toBeEnabled();
  });

  it("says beforehand why it can't take one without a key", async () => {
    open(<PagesPage />, {}, answers, { live: false });
    expect(await screen.findByText(/needs an OpenAI API key/)).toBeInTheDocument();
    expect(fill()).toBeDisabled();
  });
});

describe("a saved run", () => {
  const step = {
    input: {},
    output: {},
    started_ms: 0,
    duration_ms: 900,
    input_tokens: 0,
    output_tokens: 0,
    cost_usd: 0,
  };
  const run = {
    id: "r1",
    question: "How long can a token live?",
    mode: "agent",
    model: "m",
    status: "verified",
    recorded: false,
    answer: { status: "verified", sentences: [], notes: [], text: "A year." },
    input_tokens: 1200,
    output_tokens: 80,
    cost_usd: 0.0006,
    latency_ms: 3700,
    created_at: "2026-12-29T10:00:00Z",
    asked_by: "Seo",
    asked_by_title: "Security engineer",
    steps: [
      { ...step, n: 1, kind: "model", name: "decide", input_tokens: 1200, output_tokens: 80, cost_usd: 0.0006 },
      {
        ...step,
        n: 2,
        kind: "tool",
        name: "search",
        started_ms: 900,
        input: { query: "token lifetime" },
        output: {
          hits: [
            { chunk_id: "tokens#1", score: 1, ranks: { vector: 1 } },
            { chunk_id: "hidden#1", score: 0.5, ranks: {} },
          ],
        },
      },
    ],
    passages: {
      "tokens#1": {
        chunk_id: "tokens#1",
        document_id: "tokens@2026-01-01",
        title: "Tokens",
        heading: "Tokens > Lifetime",
        body: "A token lives for a year.",
        kind: "text",
        effective_from: "2026-01-01",
        current: true,
      },
    },
  };

  it("opens on the first search, and hides a passage this person can't open", async () => {
    open(<RunPage />, { id: "r1" }, { "/api/runs/r1": run });
    const detail = await screen.findByRole("region", { name: "The chosen step" });
    expect(within(detail).getByRole("link", { name: "Tokens > Lifetime" })).toHaveAttribute(
      "href",
      "/pages/tokens%402026-01-01",
    );
    expect(detail).toHaveTextContent("You can't open this passage.");
    expect(document.body).not.toHaveTextContent("hidden#1");
  });

  it("names the tab after the question, and gives the name back", async () => {
    document.title = "Runs · Handbook";
    open(<RunPage />, { id: "r1" }, { "/api/runs/r1": run });
    await screen.findByRole("heading", { name: run.question });
    expect(document.title).toBe("How long can a token live? · Handbook");
    cleanup();
    expect(document.title).toBe("Runs · Handbook");
  });

  it("can be tried again when the server failed, and not when there is no such run", async () => {
    open(<RunPage />, { id: "r1" }, {});
    await screen.findByRole("alert");
    expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
    cleanup();
    open(<RunPage />, { id: "r1" }, {});
    const reply = globalThis.fetch;
    const busy = () => new Response('{"error":"The server is busy."}', { status: 503 });
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) =>
      url.startsWith("/api/runs") ? busy() : reply(url, init),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("The server is busy.");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("of someone else is read as them, says so, and links to no page", async () => {
    const seo = { ...ADMIN, id: "seo", name: "Seo", is_admin: false };
    route.search = "as=seo";
    open(<RunPage />, { id: "r1" }, { "/api/runs/r1": run }, { people: [ADMIN, seo] });
    const seen: (string | null)[] = [];
    const reply = globalThis.fetch;
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      if (url.startsWith("/api/runs")) seen.push(new Headers(init?.headers).get("X-Acting-As"));
      return reply(url, init);
    });
    const detail = await screen.findByRole("region", { name: "The chosen step" });
    expect(seen).toEqual(["seo"]);
    expect(screen.getByText("This run is Seo's, and it is opened as Seo. You are still Ada.")).toBeInTheDocument();
    expect(within(detail).getByText("Tokens > Lifetime")).toBeInTheDocument();
    expect(within(detail).queryByRole("link")).not.toBeInTheDocument();
    route.search = "";
  });

  it("shows the tokens and cost of a model call", async () => {
    open(<RunPage />, { id: "r1" }, { "/api/runs/r1": run });
    fireEvent.click(within(await screen.findByRole("list", { name: "Steps" })).getAllByRole("button")[0]);
    expect(screen.getByRole("region", { name: "The chosen step" })).toHaveTextContent(
      "1,200 tokens in and 80 out, $0.0006",
    );
  });
});

describe("the evaluation", () => {
  const share = (value: number) => ({ value, low: value - 0.1, high: value + 0.05 });
  const system = (id: string, name: string, value: number) => ({
    id,
    name,
    detail: id,
    model: "m",
    runs: 1,
    questions: 81,
    right: share(value),
    right_per_run: [Math.round(81 * value)],
    made_up: share(0.1),
    wrongly_refused: share(0.1),
    rightly_refused: share(1),
    found_evidence: share(0.9),
    restricted_answered: { count: 0, of: 6 },
    verified: { count: 10, right: 9, of: 81 },
    seconds_p50: 2,
    seconds_p95: 4,
    cost_usd: 0.0002,
    errors: 0,
    by_category: { lookup: value },
  });
  const summary = {
    made_at: "2026-12-30",
    judge: "j",
    questions: { dev: 53, test: 81 },
    categories: { lookup: 20 },
    pages: { all: 94, current: 78 },
    systems: [
      system("old", "First version", 0.4),
      system("old-new-model", "First version", 0.5),
      system("plain", "Plain", 0.8),
      system("agent", "Agent", 0.9),
    ],
    comparisons: [
      { from: "old-new-model", to: "agent", difference: 0.4, low: 0.3, high: 0.5 },
      { from: "plain", to: "agent", difference: 0.1, low: -0.02, high: 0.2 },
    ],
    retrieval: { dev: null, test: null },
  };

  it("compares with the hardest system first, and says how often each one ran", async () => {
    open(
      <EvaluationPage />,
      {},
      { "/api/results": { summary, redteam: null, calibration: null }, "/api/results/questions": [] },
    );
    const headline = await screen.findByRole("heading", { name: /^The agent gets 90% right/ });
    expect(headline).toHaveTextContent("One plain search gets 80%, and the first version of this project 50%.");
    const [first] = screen.getAllByText(/^Against/);
    expect(first).toHaveTextContent("Against one plain search:");
    expect(screen.getAllByText("1 run")).toHaveLength(4);
    expect(screen.queryByText(/before rounding/)).not.toBeInTheDocument();
  });

  it("says when a difference could be luck", async () => {
    open(
      <EvaluationPage />,
      {},
      { "/api/results": { summary, redteam: null, calibration: null }, "/api/results/questions": [] },
    );
    expect(await screen.findByText(/\+40 points, \+30 to \+50\.$/)).toBeInTheDocument();
    expect(screen.getByText(/\+10 points, -2 to \+20, so it could be luck/)).toBeInTheDocument();
  });

  it("says what the numbers don't show", async () => {
    open(
      <EvaluationPage />,
      {},
      { "/api/results": { summary, redteam: null, calibration: null }, "/api/results/questions": [] },
    );
    expect(await screen.findByRole("heading", { name: "What this does not show" })).toBeInTheDocument();
    expect(screen.getByText(/A model drafted the questions and their labels/)).toBeInTheDocument();
  });

  it("shows every number in the committed results", async () => {
    const read = (name: string) =>
      JSON.parse(readFileSync(`../evals/results/${name}.json`, "utf8")) as Record<string, unknown>;
    const results = { summary: read("summary"), redteam: read("redteam"), calibration: read("calibration") };
    open(<EvaluationPage />, {}, { "/api/results": results, "/api/results/questions": read("questions") });
    expect(await screen.findByRole("region", { name: "What each part of search adds" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Every system in numbers" })).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/NaN|undefined|null|Infinity/);
  });

  it("tells anyone else that the questions are the admin's to see, with a way to see them", async () => {
    const noor = { ...ADMIN, id: "new_hire", name: "Noor", is_admin: false };
    const sent: string[] = [];
    open(
      <EvaluationPage />,
      {},
      { "/api/results": { summary, redteam: null, calibration: null }, "/api/results/questions": [] },
      { user: noor, people: [noor, ADMIN] },
    );
    const reply = globalThis.fetch;
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      if (init?.method === "POST") sent.push(String(init.body));
      return init?.method === "POST" ? Response.json({}) : reply(url, init);
    });
    expect(await screen.findByText(/only the admin can see them/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Look at them as Ada" }));
    await waitFor(() => expect(sent).toEqual(['{"user_id":"admin","beside":false}']));
  });

  it("asks for a run when there are no results", async () => {
    open(<EvaluationPage />, {}, { "/api/results": { summary: null, redteam: null, calibration: null } });
    expect(await screen.findByText(/No results yet/)).toBeInTheDocument();
  });
});
