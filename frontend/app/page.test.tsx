import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom";
import Home from "./page";

describe("Home", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders backend reachable when /health resolves", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ status: "ok", db: true, openai: true, reranker: false }), {
        headers: { "Content-Type": "application/json" },
      }),
    );

    render(<Home />);
    await waitFor(() => {
      expect(screen.getByTestId("backend-status")).toHaveTextContent("Backend reachable");
    });
  });

  it("renders backend unreachable when /health fails", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Network error"));

    render(<Home />);
    await waitFor(() => {
      expect(screen.getByTestId("backend-status")).toHaveTextContent("Backend unreachable");
    });
  });
});
