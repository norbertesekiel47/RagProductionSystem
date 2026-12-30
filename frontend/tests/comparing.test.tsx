import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { gaps, partner, type Turn } from "@/app/lib/turns";
import AskPage from "@/app/page";
import { claim } from "./claim";
import { ask, backend, inApp, openAsk, PAGE, PEOPLE, pickNoor, REFUSAL } from "./handbook";

const route = vi.hoisted(() => ({ router: { push: vi.fn() } }));
vi.mock("next/navigation", () => ({ usePathname: () => "/", useRouter: () => route.router }));

const QUESTION = "Is TLS 1.2 fine?";
const CONTRAST = { question: QUESTION, other: "new_hire" };
const answerOf = (name: string) => within(screen.getByRole("region", { name: `Asked as ${name}` }));

async function compared() {
  const app = backend({ contrast: CONTRAST });
  await openAsk();
  fireEvent.click(await screen.findByRole("button", { name: "Ask as both" }));
  await screen.findByText("What made the difference");
  return app;
}

describe("one question as two people", () => {
  it("asks as one and then as the other, and shows both the whole time", async () => {
    const { asked, state, letGo } = backend({ contrast: CONTRAST });
    await openAsk();
    state.hold = true;
    fireEvent.click(await screen.findByRole("button", { name: "Ask as both" }));
    expect(await screen.findByText("Next, when Seo has an answer.")).toBeInTheDocument();
    await waitFor(() => expect(asked).toEqual(["security_engineer"]));
    await letGo();
    await waitFor(() => expect(asked).toEqual(["security_engineer", "new_hire"]));
    expect(answerOf("Seo").getByText(claim(/Use TLS 1.3/))).toBeInTheDocument();
    await letGo();
    expect(await screen.findByText(REFUSAL)).toBeInTheDocument();
    expect(answerOf("Seo").getByText(claim(/Use TLS 1.3/))).toBeInTheDocument();
    expect(answerOf("Seo").getByText("Seo, security engineer. Can open 2 of 2 pages.")).toBeInTheDocument();
    expect(answerOf("Noor").getByText("Noor, new hire. Can open 1 of 2 pages.")).toBeInTheDocument();
    expect(screen.getByPlaceholderText("What does Noor want to know?")).toBeInTheDocument();
  });

  it("doesn't ask as the second person when the first one is stopped", async () => {
    const { asked, state, letGo } = backend({ contrast: CONTRAST });
    await openAsk();
    state.hold = true;
    fireEvent.click(await screen.findByRole("button", { name: "Ask as both" }));
    await waitFor(() => expect(asked).toHaveLength(1));
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    await letGo();
    expect(await screen.findByText("You stopped this one.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Asked as Noor" })).not.toBeInTheDocument();
    expect(asked).toEqual(["security_engineer"]);
  });

  it("says which page made the difference, outside both answers", async () => {
    await compared();
    const difference = screen.getByText("What made the difference").parentElement!;
    expect(difference).toHaveTextContent(
      "Noor can't open TLS rules, a page for Security. The database hid it from the agent too, so Noor is told only that nothing was found.",
    );
    expect(screen.getByRole("region", { name: "Asked as Noor" })).not.toHaveTextContent("TLS rules");
  });

  it("opens the run of the first person as that person", async () => {
    await compared();
    route.router.push.mockClear();
    fireEvent.click(answerOf("Seo").getByRole("link", { name: "See every step" }));
    await waitFor(() => expect(route.router.push).toHaveBeenCalledWith("/runs/run-of-security_engineer"));
    expect(screen.getByPlaceholderText("What does Seo want to know?")).toBeInTheDocument();
    expect(screen.getByText(REFUSAL)).toBeInTheDocument(); // both answers are still there to come back to
  });

  it("asks as whoever is picked after an answer, and keeps the answer", async () => {
    const { asked } = backend();
    await openAsk();
    await ask(QUESTION);
    await screen.findByText(claim(/Use TLS 1.3/));
    pickNoor();
    expect(await screen.findByText(REFUSAL)).toBeInTheDocument();
    expect(screen.getByText(claim(/Use TLS 1.3/))).toBeInTheDocument();
    expect(asked).toEqual(["security_engineer", "new_hire"]);
  });

  it("offers someone who can't open the quoted page", async () => {
    const { asked } = backend();
    await openAsk();
    await ask(QUESTION);
    fireEvent.click(await screen.findByRole("button", { name: "Ask as Noor, a new hire who can open 1 of 2 pages" }));
    expect(await screen.findByText(REFUSAL)).toBeInTheDocument();
    expect(asked).toEqual(["security_engineer", "new_hire"]);
  });

  it("puts a repeated question in the place of the first one", async () => {
    const { asked } = backend();
    await openAsk();
    await ask(QUESTION);
    await screen.findByText(claim(/Use TLS 1.3/));
    await ask(QUESTION);
    await waitFor(() => expect(asked).toHaveLength(2));
    await screen.findByText(claim(/Use TLS 1.3/));
    expect(screen.getAllByRole("heading", { name: QUESTION })).toHaveLength(1);
    expect(screen.getAllByRole("region", { name: "Asked as Seo" })).toHaveLength(1);
  });
});

describe("answers over a reload", () => {
  it("come back for the same person", async () => {
    await compared();
    cleanup();
    backend();
    await openAsk();
    expect(await screen.findByText(REFUSAL)).toBeInTheDocument();
    expect(screen.getByText(claim(/Use TLS 1.3/))).toBeInTheDocument();
  });

  it("come back after a look into the run of the first person", async () => {
    await compared();
    fireEvent.click(answerOf("Seo").getByRole("link", { name: "See every step" }));
    await screen.findByPlaceholderText("What does Seo want to know?");
    cleanup();
    backend();
    await openAsk();
    expect(await screen.findByText(REFUSAL)).toBeInTheDocument();
    expect(screen.getByText(claim(/Use TLS 1.3/))).toBeInTheDocument();
  });

  it("don't come back for someone else", async () => {
    backend();
    await openAsk();
    await ask(QUESTION);
    await screen.findByText(claim(/Use TLS 1.3/));
    cleanup();
    sessionStorage.setItem("person", "new_hire");
    backend();
    await openAsk();
    expect(screen.getByPlaceholderText("What does Noor want to know?")).toBeInTheDocument();
    expect(screen.queryByText(claim(/Use TLS 1.3/))).not.toBeInTheDocument();
  });

  it("say so when the reload came before the end", async () => {
    const { state } = backend();
    await openAsk();
    state.hold = true;
    await ask(QUESTION);
    await screen.findByRole("region", { name: "Asked as Seo" });
    cleanup();
    backend();
    inApp(<AskPage />);
    expect(await screen.findByText(/loaded again before the answer was finished/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ask again" })).toBeInTheDocument();
  });

  it("are gone after they are cleared", async () => {
    await compared();
    fireEvent.click(screen.getByRole("button", { name: "Clear these answers" }));
    expect(screen.queryByText(REFUSAL)).not.toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Ask as both" })).toBeInTheDocument();
    cleanup();
    backend();
    await openAsk();
    expect(screen.queryByText(REFUSAL)).not.toBeInTheDocument();
  });
});

describe("whom to ask next", () => {
  const [noor, seo] = PEOPLE;
  const ada = { ...seo, id: "admin", name: "Ada", groups: ["everyone", "security", "people"] };
  const sam = { ...seo, id: "support", name: "Sam", groups: ["everyone", "people"] };
  const library = [
    { name: "everyone", pages: 5 },
    { name: "security", pages: 2 },
    { name: "people", pages: 1 },
  ];
  const turn = (person: typeof seo, over: Partial<Turn>) => ({ person, pages: {}, answer: null, ...over }) as Turn;

  it("is someone who can't open a quoted page", () => {
    const pages = { [PAGE.id]: PAGE } as unknown as Turn["pages"];
    expect(partner([turn(seo, { pages })], [ada, seo, sam, noor], library)?.name).toBe("Noor");
    expect(partner([turn(noor, {}), turn(seo, { pages })], [ada, seo, sam, noor], library)?.name).toBe("Sam");
  });

  it("is whoever can open most when nothing was found", () => {
    expect(partner([turn(noor, {})], [noor, sam, ada, seo], library)?.name).toBe("Ada");
  });

  it("is nobody when everyone was asked", () => {
    expect(partner([turn(noor, {}), turn(seo, {})], [noor, seo], library)).toBeUndefined();
  });

  it("counts a page as closed only for those who can't open any of its groups", () => {
    const pages = { [PAGE.id]: { ...PAGE, groups: ["security", "people"] } } as unknown as Turn["pages"];
    const found = gaps([
      turn(seo, { pages, state: "done" }),
      turn(sam, { state: "done" }),
      turn(noor, { state: "done" }),
      turn(ada, { state: "running" }),
    ]);
    expect(found.map(({ person, pages: closed }) => [person.name, closed.length])).toEqual([
      ["Seo", 0],
      ["Sam", 0],
      ["Noor", 1],
    ]);
  });
});
