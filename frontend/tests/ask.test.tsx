import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AskPage from "@/app/page";
import { claim } from "./claim";
import { ask, backend, inApp, openAsk as open, pickNoor, QUOTE } from "./handbook";

const route = vi.hoisted(() => ({ path: "/", router: { push: vi.fn() } }));
vi.mock("next/navigation", () => ({ usePathname: () => route.path, useRouter: () => route.router }));
beforeEach(() => {
  route.path = "/";
});

const wide = () =>
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.startsWith("(min-width: 1101px)") }));

describe("asking", () => {
  it("lights up the quoted words in the page when a claim is opened", async () => {
    backend();
    await open();
    await ask("Is TLS 1.2 fine?");
    fireEvent.click(await screen.findByRole("button", { name: "Quote 1, from TLS rules" }));
    const page = await screen.findByRole("complementary", { name: "Source page" });
    expect(within(page).getByText(QUOTE.quote).tagName).toBe("MARK");
    expect(page).toHaveTextContent("Old text. TLS 1.3 must be used");
    expect(screen.getByText("Verified")).toBeInTheDocument();
  });

  it("opens the first quoted page by itself on a wide screen, after showing it on the shelf", async () => {
    wide();
    backend();
    await open();
    await ask("Is TLS 1.2 fine?");
    await screen.findByText(claim(/Use TLS 1.3/));
    expect(screen.getByRole("complementary", { name: "Library" })).toBeInTheDocument();
    const page = await screen.findByRole("complementary", { name: "Source page" }, { timeout: 2000 });
    expect(within(page).getByText(QUOTE.quote).tagName).toBe("MARK");
  });

  it("does not open the last person's page when someone else signs in first", async () => {
    wide();
    backend();
    route.path = "/runs"; // picking someone on the Ask screen asks as them instead
    await open();
    await ask("Is TLS 1.2 fine?");
    await screen.findByText(claim(/Use TLS 1.3/));
    pickNoor();
    await waitFor(() => expect(screen.queryByText(claim(/Use TLS 1.3/))).not.toBeInTheDocument());
    await act(() => new Promise((done) => setTimeout(done, 1000)));
    expect(screen.queryByRole("complementary", { name: "Source page" })).not.toBeInTheDocument();
  });

  it("does not open the last person's page when the same question is asked as someone else first", async () => {
    wide();
    backend();
    await open();
    await ask("Is TLS 1.2 fine?");
    await screen.findByText(claim(/Use TLS 1.3/));
    pickNoor();
    await screen.findByText("What made the difference");
    await act(() => new Promise((done) => setTimeout(done, 1000)));
    expect(screen.queryByRole("complementary", { name: "Source page" })).not.toBeInTheDocument();
  });

  it("is not stopped by the second click of a double click", async () => {
    backend();
    await open();
    fireEvent.change(screen.getByLabelText("Your question"), { target: { value: "Is TLS 1.2 fine?" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }), { detail: 1 });
    fireEvent.click(screen.getByRole("button", { name: "Stop" }), { detail: 2 });
    expect(await screen.findByText(claim(/Use TLS 1.3/))).toBeInTheDocument();
    expect(screen.queryByText("You stopped this one.")).not.toBeInTheDocument();
  });

  it("is still the same person after the tab is loaded again", async () => {
    backend();
    await open();
    pickNoor();
    await screen.findByPlaceholderText("What does Noor want to know?");
    cleanup();
    backend(); // signed in as Seo, as another tab left it
    await open();
    expect(screen.getByPlaceholderText("What does Noor want to know?")).toBeInTheDocument();
  });

  it("clears the last person's answers when someone else signs in", async () => {
    backend();
    route.path = "/runs";
    await open();
    await ask("Is TLS 1.2 fine?");
    await screen.findByText(claim(/Use TLS 1.3/));
    pickNoor();
    await waitFor(() => expect(screen.queryByText(claim(/Use TLS 1.3/))).not.toBeInTheDocument());
  });

  it("says plainly when an answer isn't verified, and why", async () => {
    const sentences = [
      { text: "It is 30 days.", citations: [], calculation: null, problems: ["30 is not in the quoted text"] },
    ];
    backend({ answer: { status: "unverified", sentences, notes: ["It may be incomplete."] } });
    await open();
    await ask("How long is it?");
    expect(await screen.findByText("Not verified")).toBeInTheDocument();
    expect(screen.getByText("Sentence 1: 30 is not in the quoted text")).toBeInTheDocument();
    expect(screen.queryByText("Verified")).not.toBeInTheDocument();
  });

  it("says there is no API key, and still offers questions to try", async () => {
    backend({ live: false });
    await open();
    expect(await screen.findByRole("button", { name: "Suggested first?" })).toBeInTheDocument();
    expect(screen.getByText(/No API key is set/)).toBeInTheDocument();
  });

  it("counts the characters once the end is near", async () => {
    backend();
    await open();
    const box = screen.getByLabelText("Your question");
    fireEvent.change(box, { target: { value: "a".repeat(400) } });
    expect(screen.queryByText(/of 500/)).not.toBeInTheDocument();
    fireEvent.change(box, { target: { value: "a".repeat(460) } });
    expect(screen.getByText("460 of 500")).toBeInTheDocument();
  });
});

describe("a question that failed", () => {
  it("says why, and asking again takes its place", async () => {
    const { state, asked } = backend();
    await open();
    state.down = ["/api/ask"];
    await ask("Is TLS 1.2 fine?");
    const again = await screen.findByRole("button", { name: "Ask again" });
    expect(screen.getByText("The server is busy.")).toBeInTheDocument();
    state.down = [];
    fireEvent.click(again);
    expect(await screen.findByText(claim(/Use TLS 1.3/))).toBeInTheDocument();
    expect(screen.queryByText("The server is busy.")).not.toBeInTheDocument();
    expect(screen.getAllByRole("region", { name: "Asked as Seo" })).toHaveLength(1);
    expect(asked).toEqual(["security_engineer"]);
  });

  it("can be asked again after it was stopped", async () => {
    const { state, letGo } = backend();
    await open();
    state.hold = true;
    await ask("Is TLS 1.2 fine?");
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    await letGo();
    expect(await screen.findByText("You stopped this one.")).toBeInTheDocument();
    expect(screen.queryByText(claim(/Use TLS 1.3/))).not.toBeInTheDocument();
    state.hold = false;
    fireEvent.click(screen.getByRole("button", { name: "Ask again" }));
    expect(await screen.findByText(claim(/Use TLS 1.3/))).toBeInTheDocument();
  });
});

describe("the page beside the answer", () => {
  it("takes the keyboard when it is chosen, and Escape gives it back", async () => {
    backend();
    await open();
    await ask("Is TLS 1.2 fine?");
    const cite = await screen.findByRole("button", { name: "Quote 1, from TLS rules" });
    cite.focus();
    fireEvent.click(cite);
    const page = await screen.findByRole("complementary", { name: "Source page" });
    expect(within(page).getAllByRole("heading", { name: "TLS rules" })[0]).toHaveFocus();
    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("complementary", { name: "Source page" })).not.toBeInTheDocument());
    await waitFor(() => expect(screen.getByRole("button", { name: "Quote 1, from TLS rules" })).toHaveFocus());
  });

  it("is a sheet on a phone, and Back closes it without leaving the screen", async () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.startsWith("(max-width: 1100px)") }));
    Element.prototype.scrollIntoView = () => {};
    const push = vi.spyOn(window.history, "pushState");
    backend();
    await open();
    await ask("Is TLS 1.2 fine?");
    push.mockClear();
    fireEvent.click(await screen.findByRole("button", { name: "Quote 1, from TLS rules" }));
    expect(await screen.findByRole("dialog", { name: "Source page" })).toBeInTheDocument();
    expect(push).toHaveBeenCalledTimes(1);
    fireEvent.popState(window);
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.getByText(claim(/Use TLS 1.3/))).toBeInTheDocument();
  });
});

describe("the server", () => {
  it("says so when it can't be reached, and gets going when it is back", async () => {
    vi.stubGlobal("fetch", async () => {
      throw new TypeError("failed to fetch");
    });
    inApp(<AskPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("The app can't reach its server");
    backend();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByPlaceholderText("What does Seo want to know?")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
