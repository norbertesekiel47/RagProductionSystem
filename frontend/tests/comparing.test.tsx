import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Difference } from "@/app/components/Difference";
import { exchanges, gaps, partner, withTurn, type Turn } from "@/app/lib/turns";
import AskPage from "@/app/page";
import { claim } from "./claim";
import { ask, backend, inApp, NOOR, openAsk, PAGE, PEOPLE, pick, REFUSAL, SEO } from "./handbook";

vi.mock("next/navigation", () => ({ usePathname: () => "/" }));

const QUESTION = "Is TLS 1.2 fine?";
const CONTRAST = { question: QUESTION, other: "new_hire" };
const BOTH = ["security_engineer", "new_hire"];
const answerOf = (name: string) => within(screen.getByRole("region", { name: `Asked as ${name}` }));
const askBoth = async () => fireEvent.click(await screen.findByRole("button", { name: "Ask as both" }));

async function compared() {
  const app = backend({ contrast: CONTRAST });
  await openAsk();
  await askBoth();
  await screen.findByText("What made the difference");
  return app;
}

describe("one question as two people", () => {
  it("asks as both at the same moment, and changes nothing about who is signed in", async () => {
    const { asked, state, letGo, signedIn } = backend({ contrast: CONTRAST });
    await openAsk();
    state.hold = true;
    await askBoth();
    await waitFor(() => expect(asked).toHaveLength(2)); // neither has an answer yet
    expect([...asked].sort()).toEqual([...BOTH].sort());
    expect(screen.getAllByText("Searching…")).toHaveLength(2);
    await letGo();
    expect(await answerOf("Noor").findByText(REFUSAL)).toBeInTheDocument();
    expect(answerOf("Seo").getByText(claim(/Use TLS 1.3/))).toBeInTheDocument();
    expect(answerOf("Seo").getByText("Seo, security engineer. Can open 2 of 2 pages.")).toBeInTheDocument();
    expect(answerOf("Noor").getByText("Noor, new hire. Can open 1 of 2 pages.")).toBeInTheDocument();
    expect(signedIn()).toBe("security_engineer");
    expect(screen.getByRole("button", { name: SEO })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByPlaceholderText("What does Seo want to know?")).toBeInTheDocument();
  });

  it("stops both", async () => {
    const { asked, state, letGo } = backend({ contrast: CONTRAST });
    await openAsk();
    state.hold = true;
    await askBoth();
    await waitFor(() => expect(asked).toHaveLength(2));
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    await letGo();
    expect(await screen.findAllByText("You stopped this one.")).toHaveLength(2);
    expect(screen.queryByText(REFUSAL)).not.toBeInTheDocument();
    expect(screen.queryByText(claim(/Use TLS 1.3/))).not.toBeInTheDocument();
  });

  it("says which page made the difference, above both answers and in neither", async () => {
    await compared();
    const difference = screen.getByText("What made the difference").parentElement!;
    expect(difference).toHaveTextContent(
      "Noor can't open TLS rules, a page for Security. The database hid it from the agent too, so Noor is told only that nothing was found.",
    );
    const noor = screen.getByRole("region", { name: "Asked as Noor" });
    expect(noor).not.toHaveTextContent("TLS rules");
    expect(noor).toHaveTextContent("This answer never says that such a page exists.");
    for (const name of ["Seo", "Noor"])
      expect(difference.compareDocumentPosition(screen.getByRole("region", { name: `Asked as ${name}` }))).toBe(
        Node.DOCUMENT_POSITION_FOLLOWING,
      );
  });

  it("says how each one ended, with a way to the answer", async () => {
    await compared();
    expect(screen.getByRole("button", { name: /^Seo\s*Verified\s*1 quote$/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Noor\s*Nothing found$/ }));
    expect(screen.getByRole("region", { name: "Asked as Noor" })).toHaveFocus();
  });

  it("opens each run as the person it belongs to", async () => {
    await compared();
    const steps = (name: string) => answerOf(name).getByRole("link", { name: "See every step" });
    expect(steps("Seo")).toHaveAttribute("href", "/runs/run-of-security_engineer");
    expect(steps("Noor")).toHaveAttribute("href", "/runs/run-of-new_hire?as=new_hire");
  });

  it("says whose page it is when it is not one of the person who is signed in", async () => {
    sessionStorage.setItem("person", "new_hire");
    backend({ contrast: { question: QUESTION, other: "security_engineer" } });
    await openAsk();
    await askBoth();
    fireEvent.click(await screen.findByRole("button", { name: "Quote 1, from TLS rules" }));
    const page = await screen.findByRole("complementary", { name: "Source page" });
    expect(page).toHaveTextContent("Opened as Seo");
    cleanup();
    sessionStorage.setItem("person", "security_engineer");
    await compared();
    fireEvent.click(await screen.findByRole("button", { name: "Quote 1, from TLS rules" }));
    expect(await screen.findByRole("complementary", { name: "Source page" })).not.toHaveTextContent("Opened as");
  });

  it("offers someone who can't open the quoted page, and nobody once that is everyone", async () => {
    const { asked, signedIn } = backend();
    await openAsk();
    await ask(QUESTION);
    fireEvent.click(await screen.findByRole("button", { name: "Ask as Noor (new hire, 1 of 2 pages)" }));
    expect(await screen.findByText(REFUSAL)).toBeInTheDocument();
    expect(asked).toEqual(BOTH);
    expect(signedIn()).toBe("security_engineer");
    expect(screen.queryByText(/someone else/i)).not.toBeInTheDocument();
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

describe("the limit on questions", () => {
  it("counts down for the one who reached it, and asking again lets the other one finish", async () => {
    const { asked, state, letGo } = backend({ contrast: CONTRAST });
    await openAsk();
    state.hold = true;
    state.limited = { new_hire: 1 };
    await askBoth();
    expect(await screen.findByText("6 questions a minute is the limit.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ask again in 1 s" })).toBeDisabled();
    state.limited = {};
    fireEvent.click(await screen.findByRole("button", { name: "Ask again" }, { timeout: 3000 }));
    await waitFor(() => expect(asked).toEqual(BOTH));
    await letGo();
    expect(await screen.findByText(REFUSAL)).toBeInTheDocument();
    expect(screen.getByText(claim(/Use TLS 1.3/))).toBeInTheDocument();
    const names = screen.getAllByRole("region", { name: /^Asked as/ }).map((card) => card.getAttribute("aria-label"));
    expect(names).toEqual(["Asked as Seo", "Asked as Noor"]); // each kept its side
  });

  it("offers no button when it lasts for hours", async () => {
    const { state } = backend();
    await openAsk();
    state.limited = { security_engineer: 7200 };
    await ask(QUESTION);
    expect(await screen.findByText(/is the limit/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Ask again/ })).not.toBeInTheDocument();
  });
});

describe("another person at the same desk", () => {
  it("finds none of the last one's answers, and they are back when that one is", async () => {
    const { asked } = backend();
    await openAsk();
    await ask(QUESTION);
    await screen.findByText(claim(/Use TLS 1.3/));
    pick(NOOR);
    await screen.findByPlaceholderText("What does Noor want to know?");
    expect(screen.queryByText(claim(/Use TLS 1.3/))).not.toBeInTheDocument();
    pick(SEO);
    expect(await screen.findByText(claim(/Use TLS 1.3/))).toBeInTheDocument();
    expect(asked).toEqual(["security_engineer"]); // changing person asks nothing by itself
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

  it("don't come back for someone else", async () => {
    await compared();
    cleanup();
    sessionStorage.setItem("person", "new_hire");
    backend();
    await openAsk();
    expect(screen.getByPlaceholderText("What does Noor want to know?")).toBeInTheDocument();
    expect(screen.queryByText(claim(/Use TLS 1.3/))).not.toBeInTheDocument();
    expect(screen.queryByText(REFUSAL)).not.toBeInTheDocument();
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

const [noor, seo] = PEOPLE;
const ada = { ...seo, id: "admin", name: "Ada", groups: ["everyone", "security", "people"] };
const sam = { ...seo, id: "support", name: "Sam", groups: ["everyone", "people"] };
const turn = (person: typeof seo, over: Partial<Turn> = {}) =>
  ({ key: 0, question: QUESTION, mode: "agent", person, pages: {}, answer: null, state: "done", ...over }) as Turn;
const pages = { [PAGE.id]: PAGE } as unknown as Turn["pages"];

describe("whom to ask next", () => {
  const library = [
    { name: "everyone", pages: 5 },
    { name: "security", pages: 2 },
    { name: "people", pages: 1 },
  ];
  const people = [ada, seo, sam, noor];

  it("is someone who can't open a quoted page", () => {
    expect(partner([turn(seo, { pages })], people, library)?.name).toBe("Noor");
  });

  it("is nobody when everyone who is left can open the same quoted pages as someone who was asked", () => {
    expect(partner([turn(noor), turn(seo, { pages })], people, library)).toBeUndefined();
  });

  it("is whoever can open most when nothing was found, unless that was everything", () => {
    expect(partner([turn(noor)], people, library)?.name).toBe("Ada");
    expect(partner([turn(ada)], people, library)).toBeUndefined();
  });

  it("is nobody when everyone was asked", () => {
    expect(partner([turn(noor), turn(seo)], [noor, seo], library)).toBeUndefined();
  });
});

describe("what made the difference", () => {
  it("counts a page as closed only for those who can't open any of its groups", () => {
    const shared = { [PAGE.id]: { ...PAGE, groups: ["security", "people"] } } as unknown as Turn["pages"];
    const found = gaps([turn(seo, { pages: shared }), turn(sam), turn(noor), turn(ada, { state: "running" })]);
    expect(found.map(({ person, pages: closed }) => [person.name, closed.length])).toEqual([
      ["Seo", 0],
      ["Sam", 0],
      ["Noor", 1],
    ]);
  });

  it("names people together when the same page is closed to them, and one title once", () => {
    const older = { ...PAGE, id: "security/tls@2024-01-01" };
    const versions = { ...pages, [older.id]: older } as unknown as Turn["pages"];
    const refused = { answer: { status: "not_found", sentences: [] } as unknown as Turn["answer"] };
    render(
      <Difference
        turns={[turn(seo, { pages: versions }), turn(noor, { key: 1, ...refused }), turn(sam, { key: 2, ...refused })]}
      />,
    );
    expect(screen.getByText("What made the difference").parentElement).toHaveTextContent(
      "Noor and Sam can't open TLS rules, a page for Security. The database hid it from the agent too, so they are told only that nothing was found.",
    );
  });

  it("says for each one what they miss, when that is not the same", () => {
    const pay = { ...PAGE, id: "people/pay@1", title: "Pay", groups: ["people"] };
    const paid = { [pay.id]: pay } as unknown as Turn["pages"];
    render(<Difference turns={[turn(seo, { pages }), turn(sam, { key: 1, pages: paid })]} />);
    const reasons = screen.getByText("What made the difference").parentElement;
    expect(reasons).toHaveTextContent("Seo can't open Pay, a page for People.");
    expect(reasons).toHaveTextContent("Sam can't open TLS rules, a page for Security.");
  });

  it("does not blame access when everyone can open what was quoted", () => {
    render(<Difference turns={[turn(seo, { pages }), turn(ada, { key: 1 })]} />);
    expect(screen.getByText(/^Not access\./)).toBeInTheDocument();
  });
});

describe("the order of the answers", () => {
  it("brings a question that is asked again to the top, and everyone keeps their side", () => {
    const first = [turn(seo, { key: 1 }), turn(noor, { key: 2 })].reduce(withTurn, [] as Turn[]);
    const all = withTurn(first, turn(seo, { key: 3, question: "Another?" }));
    const again = exchanges(withTurn(all, turn(seo, { key: 4 })));
    expect(again.map(({ question, turns }) => [question, turns.map(({ key }) => key)])).toEqual([
      [QUESTION, [4, 2]],
      ["Another?", [3]],
    ]);
  });
});
