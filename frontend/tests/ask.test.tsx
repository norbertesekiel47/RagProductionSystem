import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import AskPage from "@/app/page";
import { claim } from "./claim";
import { ask, backend, inApp, NOOR, openAsk as open, pick, QUOTE, REFUSAL } from "./handbook";

vi.mock("next/navigation", () => ({ usePathname: () => "/" }));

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
    await open();
    await ask("Is TLS 1.2 fine?");
    await screen.findByText(claim(/Use TLS 1.3/));
    pick(NOOR);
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
    fireEvent.click(screen.getByRole("button", { name: /^Ask as Noor/ }));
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
    pick(NOOR);
    await screen.findByPlaceholderText("What does Noor want to know?");
    cleanup();
    backend(); // signed in as Seo, as another tab left it
    await open();
    expect(screen.getByPlaceholderText("What does Noor want to know?")).toBeInTheDocument();
  });

  it("keeps all the numbers of a sentence on the line of its last word", async () => {
    const citations = [10, 50, 90].map((start) => ({ ...QUOTE, start }));
    const sentences = [{ text: "Use TLS 1.3.", citations, calculation: null, problems: [] }];
    backend({ answer: { status: "verified", sentences } });
    await open();
    await ask("Is TLS 1.2 fine?");
    const last = (await screen.findByRole("button", { name: "Quote 3, from TLS rules" })).parentElement!;
    expect(last).toHaveClass("nobr");
    expect(last).toHaveTextContent("1.3.123");
  });

  it("shows a quote from a table without the bars between its cells", async () => {
    const citations = [{ ...QUOTE, quote: "| RED | one year |" }];
    backend({
      answer: { status: "verified", sentences: [{ text: "A year.", citations, calculation: null, problems: [] }] },
    });
    await open();
    await ask("How long?");
    expect(await screen.findByText("RED · one year")).toBeInTheDocument();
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

  it("says so when Enter comes before there is a question", async () => {
    const { asked } = backend();
    await open();
    const box = screen.getByLabelText("Your question");
    fireEvent.change(box, { target: { value: "hi" } });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(screen.getByRole("alert")).toHaveTextContent("A question needs at least three letters.");
    expect(box).toHaveAccessibleDescription("A question needs at least three letters.");
    fireEvent.change(box, { target: { value: "hi?" } });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(asked).toEqual([]);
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

  it("says that the next question stopped it, when nobody pressed Stop", async () => {
    const { state, letGo } = backend();
    await open();
    state.hold = true;
    await ask("Is TLS 1.2 fine?");
    const box = screen.getByLabelText("Your question");
    fireEvent.change(box, { target: { value: "Is TLS 1.1 fine?" } });
    await act(async () => void fireEvent.keyDown(box, { key: "Enter" })); // the button says Stop now
    await letGo();
    expect(await screen.findByText("This one was stopped when you asked the next question.")).toBeInTheDocument();
    expect(await screen.findByText(claim(/Use TLS 1.3/))).toBeInTheDocument();
    expect(screen.queryByText("You stopped this one.")).not.toBeInTheDocument();
  });
});

describe("an answer that was not found", () => {
  it("may be on a closed page, except for someone who can open every page", async () => {
    backend({ answer: { status: "not_found", sentences: [], text: REFUSAL } });
    await open();
    await ask("Who won the cup?");
    expect(await screen.findByText("You can open every page, and none seems to cover it.")).toBeInTheDocument();
    pick(NOOR);
    await screen.findByPlaceholderText("What does Noor want to know?");
    await ask("Who won the cup?");
    expect(await screen.findByText(/or one does that you can't open/)).toBeInTheDocument();
    expect(screen.queryByText(/You can open every page/)).not.toBeInTheDocument();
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
    expect(document.body.style.overflow).toBe("hidden"); // what is behind it stays still
    fireEvent.popState(window);
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(document.body.style.overflow).toBe("");
    expect(screen.getByText(claim(/Use TLS 1.3/))).toBeInTheDocument();
  });
});

describe("the server", () => {
  it("is waited for with the shape of what will come", async () => {
    vi.stubGlobal("fetch", () => new Promise(() => {}));
    inApp(<AskPage />);
    expect(screen.getAllByRole("status").map((part) => part.textContent)).toEqual(["Loading", "Loading"]);
  });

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
