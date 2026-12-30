import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";
import { actAs } from "@/app/lib/api";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  // Each test is a new tab.
  sessionStorage.clear();
  actAs("");
});
