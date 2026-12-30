import { act, fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ask, backend, openAsk, PAGE } from "./handbook";

vi.mock("next/navigation", () => ({ usePathname: () => "/" }));

const pages = [
  { ...PAGE, id: "a@1", title: "Holidays", groups: ["everyone"], passages: 1 },
  { ...PAGE, passages: 1 },
];
const shelves = () => screen.getByRole("group", { name: /^Pages\./ });

describe("the shelf", () => {
  it("is one stop for Tab, and the arrow keys move inside it", async () => {
    backend({ documents: pages });
    await openAsk();
    const holidays = await screen.findByRole("button", { name: "Holidays" });
    const tls = screen.getByRole("button", { name: "TLS rules" });
    expect([holidays.tabIndex, tls.tabIndex]).toEqual([0, -1]);
    act(() => holidays.focus());
    expect(screen.getByText("Holidays")).toBeInTheDocument(); // its name shows while it has the keyboard
    fireEvent.keyDown(shelves(), { key: "ArrowRight" });
    expect(tls).toHaveFocus();
    expect([holidays.tabIndex, tls.tabIndex]).toEqual([-1, 0]);
    fireEvent.keyDown(shelves(), { key: "ArrowRight" }); // the last one: it stays
    expect(tls).toHaveFocus();
    fireEvent.keyDown(shelves(), { key: "Home" });
    expect(holidays).toHaveFocus();
  });

  it("gets the keyboard back on the same sheet when its page closes", async () => {
    backend({ documents: pages });
    await openAsk();
    const sheet = await within(shelves()).findByRole("button", { name: "TLS rules" });
    act(() => sheet.focus());
    fireEvent.click(sheet);
    await screen.findByRole("complementary", { name: "Source page" });
    fireEvent.keyDown(window, { key: "Escape" });
    expect(within(shelves()).getByRole("button", { name: "TLS rules" })).toHaveFocus();
  });

  it("lists the groups for a small screen, with a way into each open one", async () => {
    backend({ documents: pages });
    await openAsk();
    await ask("Is TLS 1.2 fine?");
    await screen.findByText("Verified");
    const link = screen.getByRole("link", { name: "Security" });
    expect(link).toHaveAttribute("href", "/pages?group=security");
    expect(link.closest("li")).toHaveTextContent("1 quoted, 1 page");
  });

  it("explains its marks only when something is marked", async () => {
    backend({ documents: pages });
    await openAsk();
    await screen.findByRole("button", { name: "Holidays" });
    expect(screen.queryByText(/quoted in the answer/)).not.toBeInTheDocument();
    await ask("Is TLS 1.2 fine?");
    expect(await screen.findByText(/quoted in the answer/)).toBeInTheDocument();
  });

  it("says so when a page can't be opened", async () => {
    const { state } = backend({ documents: pages });
    await openAsk();
    const sheet = await within(shelves()).findByRole("button", { name: "TLS rules" });
    state.down = ["/api/documents/"];
    fireEvent.click(sheet);
    expect(await screen.findByRole("alert")).toHaveTextContent("“TLS rules” could not be opened. Please try again.");
  });
});
