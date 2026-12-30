// Passes /api calls to the backend. It is a route and not a `rewrites()` entry because Next fixes rewrites
// when it builds, and one image has to work with any backend address.

import type { NextRequest } from "next/server";

export const dynamic = "force-dynamic";

const PASSED_ON = ["content-type", "cookie", "authorization", "x-forwarded-for", "x-acting-as", "accept"];
const PASSED_BACK = ["content-type", "set-cookie", "cache-control", "x-accel-buffering", "retry-after"];

function pick(from: Headers, names: string[]): Headers {
  const kept = new Headers();
  for (const name of names) {
    const value = from.get(name);
    if (value !== null) kept.set(name, value);
  }
  return kept;
}

// The longest page the backend takes is 200,000 characters, and JSON may write each as six.
const LARGEST = 1_500_000;

/** The body, or null when it is too long. It stops reading there, so nobody can fill the memory. */
async function bodyOf(request: NextRequest): Promise<Blob | null> {
  const parts: Uint8Array<ArrayBuffer>[] = [];
  let size = 0;
  const reader = request.body?.getReader();
  for (let part = await reader?.read(); part?.value; part = await reader?.read()) {
    size += part.value.byteLength;
    if (size > LARGEST) {
      await reader?.cancel();
      return null;
    }
    parts.push(part.value);
  }
  return new Blob(parts);
}

async function forward(request: NextRequest): Promise<Response> {
  const backend = process.env.API_URL ?? "http://127.0.0.1:8000";
  const { pathname, search } = new URL(request.url);
  const hasBody = request.method !== "GET" && request.method !== "HEAD" && request.method !== "DELETE";
  try {
    const body = hasBody ? await bodyOf(request) : undefined;
    if (body === null) return Response.json({ error: "That is too long to send." }, { status: 413 });
    const reply = await fetch(`${backend}${pathname}${search}`, {
      method: request.method,
      headers: pick(request.headers, PASSED_ON),
      body,
      // When the reader leaves, the backend stops working on their question.
      signal: request.signal,
      cache: "no-store",
    });
    return new Response(reply.body, { status: reply.status, headers: pick(reply.headers, PASSED_BACK) });
  } catch {
    return Response.json({ error: "The app can't reach its server. Please try again in a moment." }, { status: 502 });
  }
}

export { forward as DELETE, forward as GET, forward as POST };
