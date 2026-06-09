import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent, within } from "@testing-library/react";
import "@testing-library/jest-dom";
import MetricsPage from "./page";
import * as api from "../lib/api";
import type { Metrics, QueryLogRow } from "../lib/api";

function metrics(windowParam: string, queryCount: number): Metrics {
  return {
    window: windowParam,
    query_count: queryCount,
    refusal_rate: 0.1,
    avg_latency_ms: 1234.5,
    latency_p50_ms: 900,
    latency_p95_ms: 2000,
    latency_p99_ms: 3000,
    total_cost_usd: 0.0123,
    avg_faithfulness: 0.95,
  };
}

const emptyMetrics: Metrics = {
  window: "24h",
  query_count: 0,
  refusal_rate: 0,
  avg_latency_ms: null,
  latency_p50_ms: null,
  latency_p95_ms: null,
  latency_p99_ms: null,
  total_cost_usd: 0,
  avg_faithfulness: null,
};

const rows: QueryLogRow[] = [
  { id: "q1", query_text: "What is the refund window?", status: "answered", latency_ms: 800, cost_usd: 0.001, created_at: "2026-06-08T10:00:00Z" },
];

describe("Metrics page", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders one h1 and five labelled numeric tiles from /metrics", async () => {
    vi.spyOn(api, "getMetrics").mockResolvedValue(metrics("24h", 42));
    vi.spyOn(api, "getRecentQueries").mockResolvedValue(rows);

    render(<MetricsPage />);
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);

    await waitFor(() => expect(screen.getByTestId("tile-query_count")).toHaveTextContent("42"));
    for (const id of ["query_count", "refusal_rate", "avg_latency", "total_cost", "avg_faithfulness"]) {
      const tile = screen.getByTestId(`tile-${id}`);
      expect(tile).toBeInTheDocument();
      expect(tile.textContent?.trim().length).toBeGreaterThan(0);
    }
  });

  it("toggles 24h/7d and re-fetches with the selected window", async () => {
    const spy = vi
      .spyOn(api, "getMetrics")
      .mockImplementation((w) => Promise.resolve(metrics(w, w === "7d" ? 100 : 42)));
    vi.spyOn(api, "getRecentQueries").mockResolvedValue(rows);

    render(<MetricsPage />);
    await waitFor(() => expect(screen.getByTestId("tile-query_count")).toHaveTextContent("42"));

    fireEvent.click(screen.getByRole("button", { name: /7d/i }));
    await waitFor(() => expect(screen.getByTestId("tile-query_count")).toHaveTextContent("100"));
    expect(spy).toHaveBeenCalledWith("7d");
    expect(screen.getByRole("button", { name: /7d/i })).toHaveAttribute("aria-pressed", "true");
  });

  it("renders the recent queries table", async () => {
    vi.spyOn(api, "getMetrics").mockResolvedValue(metrics("24h", 42));
    vi.spyOn(api, "getRecentQueries").mockResolvedValue(rows);

    render(<MetricsPage />);
    const list = await screen.findByTestId("recent-queries");
    await waitFor(() => expect(within(list).getByText(/What is the refund window/i)).toBeInTheDocument());
    expect(within(list).getByText("answered")).toBeInTheDocument();
  });

  it("shows an empty state with zero/n-a tiles and 'No queries yet'", async () => {
    vi.spyOn(api, "getMetrics").mockResolvedValue(emptyMetrics);
    vi.spyOn(api, "getRecentQueries").mockResolvedValue([]);

    render(<MetricsPage />);
    await waitFor(() => expect(screen.getByTestId("tile-query_count")).toHaveTextContent("0"));
    expect(screen.getByTestId("tile-avg_faithfulness")).toHaveTextContent(/n\/a|—/i);
    expect(screen.getByText(/no queries yet/i)).toBeInTheDocument();
  });
});
