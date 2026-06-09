import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import "@testing-library/jest-dom";
import Home from "./page";
import * as api from "./lib/api";
import type { QueryResult } from "./lib/api";

function answered(answer: string, citations: api.Citation[] = []): QueryResult {
  return {
    status: "answered",
    answer,
    refusal_reason: null,
    clarification_question: null,
    citations,
    query_log_id: "ql-1",
    latency_ms: 30,
    validation: {
      gatekeeper: { score: 1, verdict: "pass", rationale: "" },
      auditor: { score: 1, verdict: "pass", rationale: "" },
      strategist: { score: 1, verdict: "pass", rationale: "" },
      failed_node: null,
      regeneration_count: 0,
    },
  };
}

const sampleCitation: api.Citation = {
  chunk_id: "c-1",
  document_id: "d-1",
  document_filename: "refund_policy.md",
  section_heading: "Refund Window",
  page_number: null,
  version: 2,
  access_level: "all_employees",
};

describe("Chat page", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders exactly one h1, an input, and a send button", () => {
    render(<Home />);
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(screen.getByRole("textbox")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /send/i })).toBeInTheDocument();
  });

  it("disables send when input is empty or whitespace", () => {
    render(<Home />);
    const send = screen.getByRole("button", { name: /send/i });
    expect(send).toBeDisabled();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "   " } });
    expect(send).toBeDisabled();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "hello" } });
    expect(send).toBeEnabled();
  });

  it("shows the user bubble immediately and clears the input on submit", async () => {
    vi.spyOn(api, "streamQuery").mockImplementation(async (_q, h) => {
      h.onToken("Hi ");
      h.onDone(answered("Hi there."));
    });
    render(<Home />);
    const input = screen.getByRole("textbox") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "What is the refund window?" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    expect(screen.getByText("What is the refund window?")).toBeInTheDocument();
    expect(input.value).toBe("");
    await waitFor(() => expect(screen.getByText("Hi there.")).toBeInTheDocument());
  });

  it("renders citation chips with filename, section heading and version", async () => {
    vi.spyOn(api, "streamQuery").mockImplementation(async (_q, h) => {
      h.onDone(answered("The refund window is 60 days.", [sampleCitation]));
    });
    render(<Home />);
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "refund?" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    const chip = await screen.findByRole("button", { name: /refund_policy\.md/i });
    expect(chip).toHaveTextContent("Refund Window");
    expect(chip).toHaveTextContent("v2");
  });

  it("expands a citation chip to show chunk text via getChunk", async () => {
    vi.spyOn(api, "streamQuery").mockImplementation(async (_q, h) => {
      h.onDone(answered("The refund window is 60 days.", [sampleCitation]));
    });
    vi.spyOn(api, "getChunk").mockResolvedValue({
      id: "c-1",
      text: "Customers may request a refund within 60 days.",
      section_heading: "Refund Window",
      version: 2,
    });
    render(<Home />);
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "refund?" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));
    const chip = await screen.findByRole("button", { name: /refund_policy\.md/i });
    fireEvent.click(chip);
    await waitFor(() =>
      expect(screen.getByText(/Customers may request a refund within 60 days/i)).toBeInTheDocument(),
    );
  });

  it("renders refusal text verbatim with no citations", async () => {
    const refusal: QueryResult = {
      ...answered(""),
      status: "refused",
      answer: null,
      refusal_reason: "I cannot answer this from the available documents.",
    };
    vi.spyOn(api, "streamQuery").mockImplementation(async (_q, h) => {
      h.onToken("I cannot answer this from the available documents.");
      h.onDone(refusal);
    });
    render(<Home />);
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "who is the ceo?" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));
    await waitFor(() =>
      expect(
        screen.getByText("I cannot answer this from the available documents."),
      ).toBeInTheDocument(),
    );
  });

  it("surfaces a backend error inline and keeps the input usable", async () => {
    vi.spyOn(api, "streamQuery").mockImplementation(async (_q, h) => {
      h.onError(new Error("Request failed (503)"));
    });
    render(<Home />);
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "hello" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));
    await waitFor(() => expect(screen.getByRole("alert")).toBeInTheDocument());
    expect(screen.getByRole("textbox")).toBeEnabled();
  });

  it("fires exactly one streamQuery per submit even on double click", async () => {
    const spy = vi.spyOn(api, "streamQuery").mockImplementation(async (_q, h) => {
      await new Promise((r) => setTimeout(r, 20));
      h.onDone(answered("done"));
    });
    render(<Home />);
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "hello" } });
    const send = screen.getByRole("button", { name: /send/i });
    fireEvent.click(send);
    fireEvent.click(send);
    expect(spy).toHaveBeenCalledTimes(1);
  });
});
