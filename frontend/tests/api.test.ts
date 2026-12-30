import { describe, expect, it, vi } from "vitest";
import { api, ApiError, pagePath, readEvents, type AskEvent } from "@/app/lib/api";
import { withStep } from "@/app/lib/useAsk";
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
  const text = 'event: run\ndata: {"id":"1","mode":"agent","recorded":false}\n\nevent: error\ndata: {"message":"café is shut"}\n\n';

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

  it("has words of its own when the reply isn't JSON", async () => {
    vi.stubGlobal("fetch", async () => new Response("<html>", { status: 502 }));
    await expect(api("/runs")).rejects.toBeInstanceOf(ApiError);
  });

  it("keeps the slashes of a page id and escapes the rest", () => {
    expect(pagePath("finance/tax@2025-10-14")).toBe("finance/tax%402025-10-14");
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
