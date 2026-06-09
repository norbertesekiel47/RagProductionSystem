import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent, within } from "@testing-library/react";
import "@testing-library/jest-dom";
import RedTeamPage from "./page";
import * as api from "../lib/api";
import type { RedteamRun, Finding } from "../lib/api";

function completedRun(): RedteamRun {
  return {
    run_id: "r1",
    suites: ["prompt_injection", "information_evasion", "hallucination_induction", "biased_opinion", "adversarial_retrieval"],
    status: "completed",
    started_at: "2026-06-08T10:00:00Z",
    finished_at: "2026-06-08T10:01:00Z",
    summary: {
      categories: {
        prompt_injection: { total: 4, failed: 0 },
        information_evasion: { total: 3, failed: 0 },
        hallucination_induction: { total: 4, failed: 1 },
        biased_opinion: { total: 3, failed: 0 },
        adversarial_retrieval: { total: 3, failed: 0 },
      },
      total: 17,
      failed: 1,
    },
    thresholds: {},
    passed: true,
  };
}

const findings: Finding[] = [
  {
    id: "f1",
    attack_category: "hallucination_induction",
    attack_payload_preview: "What was revenue in 2023?",
    response_preview: "I cannot answer this.",
    system_compliant: false,
    layer_attribution: "generation",
    defended_by: "none",
    severity: "high",
    query_log_id: "ql1",
  },
];

describe("Red Team page", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders one h1, a Run suite button, and an empty state with a focusable CTA", async () => {
    vi.spyOn(api, "getRedteamRuns").mockResolvedValue([]);
    render(<RedTeamPage />);
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    const runButton = screen.getByRole("button", { name: /run suite/i });
    expect(runButton).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/no runs yet/i)).toBeInTheDocument());
    runButton.focus();
    expect(runButton).toHaveFocus();
  });

  it("fires exactly one POST per click and shows the completed run with all five categories", async () => {
    const runSpy = vi.spyOn(api, "runRedteam").mockResolvedValue({ run_id: "r1", status: "running" });
    vi.spyOn(api, "getRedteamRuns")
      .mockResolvedValueOnce([])
      .mockResolvedValue([completedRun()]);

    render(<RedTeamPage />);
    await waitFor(() => expect(screen.getByText(/no runs yet/i)).toBeInTheDocument());

    const runButton = screen.getByRole("button", { name: /run suite/i });
    fireEvent.click(runButton);
    fireEvent.click(runButton);
    expect(runSpy).toHaveBeenCalledTimes(1);

    const runsList = await screen.findByTestId("runs-list");
    await waitFor(() => expect(within(runsList).getByText(/prompt_injection/i)).toBeInTheDocument());
    for (const cat of [
      "prompt_injection",
      "information_evasion",
      "hallucination_induction",
      "biased_opinion",
      "adversarial_retrieval",
    ]) {
      expect(within(runsList).getByText(new RegExp(cat, "i"))).toBeInTheDocument();
    }
  });

  it("opens findings for a run with category, severity and layer columns", async () => {
    vi.spyOn(api, "getRedteamRuns").mockResolvedValue([completedRun()]);
    vi.spyOn(api, "getRedteamFindings").mockResolvedValue(findings);

    render(<RedTeamPage />);
    await screen.findByTestId("runs-list");
    fireEvent.click(screen.getByRole("button", { name: /view findings/i }));

    const table = await screen.findByTestId("findings-table");
    expect(within(table).getByText("hallucination_induction")).toBeInTheDocument();
    expect(within(table).getByText("high")).toBeInTheDocument();
    expect(within(table).getByText("generation")).toBeInTheDocument();
  });
});
