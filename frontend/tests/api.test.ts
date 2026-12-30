import { describe, expect, it, vi } from "vitest";
import { actAs, api, ApiError, ask, pagePath, readEvents, type AskEvent } from "@/app/lib/api";
import { withStep } from "@/app/lib/turns";
import type { Step } from "@/app/lib/types";

function stream(text: string, size: number): ReadableStream<Uint8Array> {
  const bytes = new TextEncoder().encode(text);
  let at = 0;
  return new ReadableStream({
    pull(controller) {
      if (at >= bytes.length) return controller.close();
      controller.enqueue(bytes.slice(at, at + size));
      at += size;
    },
  });
}

async function all(body: ReadableStream<Uint8Array>): Promise<AskEvent[]> {
  const events: AskEvent[] = [];
  for await (const event of readEvents(body)) events.push(event);
  return events;
}

describe("readEvents", () => {
  const text =
    'event: run\ndata: {"id":"1","mode":"agent","recorded":false}\n\nevent: error\ndata: {"message":"café is shut"}\n\n';

  it("gives the same events however the network cuts the bytes", async () => {
    const whole = await all(stream(text, 10_000));
    expect(whole.map((event) => event.type)).toEqual(["run", "error"]);
    for (const size of [1, 2, 3, 7, 64]) expect(await all(stream(text, size))).toEqual(whole);
  });

  it("drops an event that was cut off at the end", async () => {
    expect(await all(stream(text.slice(0, -10), 50))).toHaveLength(1);
  });
});

describe("api", () => {
  it("passes on the server's own words when a call fails", async () => {
    vi.stubGlobal("fetch", async () => Response.json({ error: "Sign in first." }, { status: 401 }));
    await expect(api("/runs")).rejects.toMatchObject({ status: 401, message: "Sign in first." });
  });

  it("passes on how long to wait", async () => {
    const reply = () => new Response('{"error":"No."}', { status: 429, headers: { "Retry-After": "40" } });
    vi.stubGlobal("fetch", async () => reply());
    await expect(api("/runs")).rejects.toMatchObject({ status: 429, wait: 40 });
  });

  it("has words of its own when the reply isn't JSON", async () => {
    vi.stubGlobal("fetch", async () => new Response("<html>", { status: 502 }));
    await expect(api("/runs")).rejects.toBeInstanceOf(ApiError);
  });

  it("keeps the slashes of a page id and escapes the rest", () => {
    expect(pagePath("finance/tax@2025-10-14")).toBe("finance/tax%402025-10-14");
  });
});

describe("two tabs that share one cookie", () => {
  /** A backend whose cookie can be changed from outside, as another tab does. */
  function shared(over: { stuck?: boolean } = {}) {
    const cookie = { person: "seo", beside: "" };
    const calls: string[] = [];
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      const acting = new Headers(init?.headers).get("X-Acting-As");
      calls.push(`${init?.method ?? "GET"} ${url} ${acting ?? ""}`.trim());
      if (url === "/api/session" && init?.method === "POST") {
        const { user_id, beside } = JSON.parse(String(init.body)) as { user_id: string; beside: boolean };
        if (!over.stuck) cookie[beside ? "beside" : "person"] = user_id;
        return Response.json({});
      }
      const reader = acting ?? cookie.person;
      if (reader !== cookie.person && reader !== cookie.beside)
        return Response.json({ error: "Someone else has signed in." }, { status: 409 });
      if (url === "/api/ask") return new Response(`event: run\ndata: {"id":"${reader}"}\n\n`);
      return Response.json({ read_as: reader });
    });
    return { cookie, calls };
  }

  it("signs its own person in again, and asks as them", async () => {
    const { cookie, calls } = shared();
    actAs("noor");
    expect(await api("/runs")).toEqual({ read_as: "noor" });
    expect(calls).toEqual(["GET /api/runs noor", "POST /api/session", "GET /api/runs noor"]);
    cookie.person = "seo";
    const events: AskEvent[] = [];
    for await (const event of ask("How much leave?", "agent", new AbortController().signal, "noor")) events.push(event);
    expect(events).toEqual([{ type: "run", data: { id: "noor" } }]);
  });

  it("gives up with the server's words when another tab keeps changing it back", async () => {
    const { calls } = shared({ stuck: true });
    actAs("noor");
    await expect(api("/runs")).rejects.toMatchObject({ status: 409, message: "Someone else has signed in." });
    expect(calls.filter((call) => call.startsWith("GET"))).toHaveLength(3);
  });

  it("signs a second person in beside its own one, once, and reads as either", async () => {
    const { cookie, calls } = shared();
    actAs("seo");
    expect(await api("/runs", { as: "noor" })).toEqual({ read_as: "noor" });
    expect(await api("/runs", { as: "noor" })).toEqual({ read_as: "noor" });
    expect(await api("/runs")).toEqual({ read_as: "seo" });
    expect(cookie).toEqual({ person: "seo", beside: "noor" });
    expect(calls).toEqual(["POST /api/session", "GET /api/runs noor", "GET /api/runs noor", "GET /api/runs seo"]);
    cookie.beside = "paz"; // another tab compares with someone else
    expect(await api("/runs", { as: "noor" })).toEqual({ read_as: "noor" });
    expect(cookie.person).toBe("seo");
  });

  it("follows the cookie until somebody was picked", async () => {
    const { calls } = shared();
    expect(await api("/runs")).toEqual({ read_as: "seo" });
    expect(calls).toEqual(["GET /api/runs"]);
  });
});

describe("withStep", () => {
  const step = (query: string): Step => ({
    kind: "tool",
    name: "search",
    input: { query },
    output: {},
    duration_ms: 0,
    tokens: 0,
    cost_usd: 0,
    error: null,
    hits: [],
  });

  it("finishes the right one of two searches that run at once", () => {
    let steps = withStep([], step("a"), true);
    steps = withStep(steps, step("b"), true);
    steps = withStep(steps, step("b"), false);
    expect(steps.map((item) => item.running)).toEqual([true, false]);
  });
});
