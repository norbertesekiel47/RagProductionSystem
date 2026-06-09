import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom";
import Nav from "./Nav";

describe("Nav", () => {
  it("renders a nav landmark with links to all four pages", () => {
    render(<Nav />);
    expect(screen.getByRole("navigation")).toBeInTheDocument();

    const targets: Record<string, string> = {
      Chat: "/",
      Ingest: "/ingest",
      Metrics: "/metrics",
      "Red Team": "/redteam",
    };
    for (const [label, href] of Object.entries(targets)) {
      const link = screen.getByRole("link", { name: label });
      expect(link).toHaveAttribute("href", href);
    }
  });
});
