import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent, within } from "@testing-library/react";
import "@testing-library/jest-dom";
import IngestPage from "./page";
import * as api from "../lib/api";

function makeFile(name: string, type = "text/markdown") {
  return new File(["# hello\n\ncontent"], name, { type });
}

describe("Ingest page", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(api, "getDocuments").mockResolvedValue([]);
  });

  it("renders one h1, a file input accepting md/pdf/docx, and an upload action", () => {
    render(<IngestPage />);
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    expect(fileInput).toBeInTheDocument();
    expect(fileInput.accept).toMatch(/\.md/);
    expect(fileInput.accept).toMatch(/\.pdf/);
    expect(fileInput.accept).toMatch(/\.docx/);
    expect(screen.getByRole("button", { name: /upload/i })).toBeInTheDocument();
  });

  it("uploads a markdown file, shows phase steps, and lists the document", async () => {
    const spy = vi.spyOn(api, "ingestDocument").mockResolvedValue({
      document_id: "doc-1",
      status: "done",
      chunk_count: 3,
    });
    vi.spyOn(api, "getDocuments")
      .mockResolvedValueOnce([])
      .mockResolvedValue([
        { id: "doc-1", source_uri: "policy.md", filename: "policy.md", version: 1, ingest_status: "done", superseded_by: null },
      ]);

    render(<IngestPage />);
    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    fireEvent.change(fileInput, { target: { files: [makeFile("policy.md")] } });
    fireEvent.click(screen.getByRole("button", { name: /upload/i }));

    await waitFor(() => expect(spy).toHaveBeenCalledTimes(1));
    // At least two discrete phase labels are surfaced (not just a spinner).
    const steps = screen.getByTestId("ingest-progress");
    expect(steps).toHaveTextContent(/parsing/i);
    expect(steps).toHaveTextContent(/embedding/i);
    await waitFor(() => expect(steps).toHaveTextContent(/done/i));

    await waitFor(() =>
      expect(within(screen.getByTestId("document-list")).getByText("policy.md")).toBeInTheDocument(),
    );
  });

  it("shows 'Already ingested' and no duplicate row on byte-identical re-upload", async () => {
    vi.spyOn(api, "ingestDocument").mockResolvedValue({ document_id: "doc-1", status: "done", chunk_count: 3, deduplicated: true });
    vi.spyOn(api, "getDocuments").mockResolvedValue([
      { id: "doc-1", source_uri: "policy.md", filename: "policy.md", version: 1, ingest_status: "done", superseded_by: null },
    ]);

    render(<IngestPage />);
    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    fireEvent.change(fileInput, { target: { files: [makeFile("policy.md")] } });
    fireEvent.click(screen.getByRole("button", { name: /upload/i }));

    await waitFor(() => expect(screen.getByText(/already ingested/i)).toBeInTheDocument());
    const rows = within(screen.getByTestId("document-list")).getAllByText("policy.md");
    expect(rows).toHaveLength(1);
  });

  it("rejects an .exe file client-side without uploading", async () => {
    const spy = vi.spyOn(api, "ingestDocument");
    render(<IngestPage />);
    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    fireEvent.change(fileInput, { target: { files: [makeFile("malware.exe", "application/octet-stream")] } });
    fireEvent.click(screen.getByRole("button", { name: /upload/i }));

    await waitFor(() => expect(screen.getByRole("alert")).toBeInTheDocument());
    expect(spy).not.toHaveBeenCalled();
  });
});
