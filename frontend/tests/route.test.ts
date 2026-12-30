// @vitest-environment node
import { NextRequest } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { POST } from "@/app/api/[...path]/route";

function sent(body: string) {
  return new NextRequest("http://handbook/api/documents?x=1", {
    method: "POST",
    headers: { "content-type": "application/json", "x-acting-as": "admin", "x-secret": "1" },
    body,
  });
}

describe("the way to the backend", () => {
  const backend = vi.fn<(url: string, init: RequestInit) => Promise<Response>>(async () => Response.json({ ok: true }));
  afterEach(() => backend.mockClear());

  it("passes a body on as it is, with the known headers only", async () => {
    vi.stubGlobal("fetch", backend);
    const text = JSON.stringify({ body: "Größe – 25 €".repeat(20_000) });
    expect((await POST(sent(text))).status).toBe(200);
    const [url, init] = backend.mock.calls[0];
    expect(url).toMatch(/\/api\/documents\?x=1$/);
    expect((await new Response(init.body).text()) === text).toBe(true); // too long to print when it differs
    expect(Object.fromEntries(init.headers as Headers)).toEqual({ "content-type": "application/json", "x-acting-as": "admin" });
  });

  it("stops reading a body that is too long, and never sends it on", async () => {
    vi.stubGlobal("fetch", backend);
    const reply = await POST(sent("x".repeat(1_500_001)));
    expect([reply.status, await reply.json()]).toEqual([413, { error: "That is too long to send." }]);
    expect(backend).not.toHaveBeenCalled();
  });
});
