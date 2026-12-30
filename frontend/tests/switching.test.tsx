import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useApi } from "@/app/lib/useApi";
import AskPage from "@/app/page";
import { claim } from "./claim";
import { inApp } from "./handbook";

const route = vi.hoisted(() => ({ path: "/" }));
vi.mock("next/navigation", () => ({ usePathname: () => route.path, useRouter: () => ({ push: vi.fn() }) }));
beforeEach(() => {
  route.path = "/";
});

const PEOPLE = [
  {
    id: "new_hire",
    name: "Noor",
    title: "New hire",
    groups: ["everyone"],
    is_admin: false,
  },
  {
    id: "security_engineer",
    name: "Seo",
    title: "Security engineer",
    groups: ["everyone", "security"],
    is_admin: false,
  },
];
const PAGE = {
  id: "security/tls@2026-01-01",
  source: "security/tls",
  title: "TLS rules",
  url: null,
  groups: ["security"],
  effective_from: "2026-01-01",
  effective_to: null,
  current: true,
  chars: 20,
  body: "Use TLS 1.3 for new work.",
  passages: [],
  versions: [],
};
const CITATION = {
  chunk_id: "tls#1",
  quote: "Use TLS 1.3",
  document_id: PAGE.id,
  title: PAGE.title,
  heading: "",
  effective_from: PAGE.effective_from,
  current: true,
  start: 0,
  end: 11,
};
const ANSWER = {
  status: "verified",
  text: "",
  notes: [],
  run_id: "r1",
  sentences: [
    {
      text: "Only TLS 1.3.",
      citations: [CITATION],
      calculation: null,
      problems: [],
    },
  ],
  totals: {
    input_tokens: 1,
    output_tokens: 1,
    cost_usd: 0,
    latency_ms: 1,
    model: "m",
  },
};

const HOLIDAYS = { ...PAGE, id: "holidays@1", title: "Holidays", groups: ["everyone"], body: "Take them." };

/** A backend whose replies to one person for one address wait until they are let go. */
function backend(slow: string, to = "security_engineer") {
  let user = "security_engineer";
  const waiting: (() => void)[] = [];
  const answers: Record<string, () => unknown> = {
    "/api/session": () => ({
      user: PEOPLE.find((person) => person.id === user),
      people: PEOPLE,
      live: true,
      budget: { spent_usd: 0, cap_usd: 2 },
      public: true,
      library: [
        { name: "everyone", pages: 1 },
        { name: "security", pages: 1 },
      ],
    }),
    "/api/suggested": () => ({ questions: [`A question for ${user}?`], contrast: null }),
    "/api/documents": () => ({
      documents: [{ ...HOLIDAYS, passages: 1 }, ...(user === "security_engineer" ? [{ ...PAGE, passages: 1 }] : [])],
    }),
    [`/api/documents/security/tls%402026-01-01`]: () => PAGE,
    "/api/documents/holidays%401": () => HOLIDAYS,
  };
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (url === "/api/session" && init?.method === "POST") {
      user = (JSON.parse(String(init.body)) as { user_id: string }).user_id;
      return Response.json({});
    }
    if (url === "/api/ask") {
      const events = [
        ["run", { id: "r1", recorded: false, mode: "agent" }],
        ["answer", ANSWER],
      ] as const;
      return new Response(events.map(([name, data]) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`).join(""));
    }
    const reply = Response.json(answers[url]());
    if (url === slow && user === to) await new Promise<void>((go) => waiting.push(go));
    return reply;
  });
  return {
    asked: () => waitFor(() => expect(waiting.length).toBeGreaterThan(0)),
    letGo: () => act(async () => waiting.splice(0).forEach((go) => go())),
  };
}

async function open(page: React.ReactNode) {
  inApp(page);
  await screen.findByRole("button", { name: /Noor\s*New hire/ });
}

async function switchToNoor() {
  fireEvent.click(screen.getByRole("button", { name: /Noor\s*New hire/ }));
  await waitFor(() =>
    expect(screen.getByRole("button", { name: /Noor\s*New hire/ })).toHaveAttribute("aria-pressed", "true"),
  );
}

describe("a reply for the last person that comes after the next one signed in", () => {
  it("does not open a page of the library", async () => {
    const { asked, letGo } = backend("/api/documents/security/tls%402026-01-01");
    await open(<AskPage />);
    fireEvent.click(await screen.findByRole("button", { name: "TLS rules" }));
    await asked();
    await switchToNoor();
    await letGo();
    expect(screen.queryByText(PAGE.body)).not.toBeInTheDocument();
  });

  it("does not close the page the next person opened", async () => {
    const { asked, letGo } = backend("/api/documents/security/tls%402026-01-01");
    await open(<AskPage />);
    fireEvent.click(await screen.findByRole("button", { name: "TLS rules" }));
    await asked();
    await switchToNoor();
    fireEvent.click(await screen.findByRole("button", { name: "Holidays" }));
    await screen.findByText(HOLIDAYS.body);
    await letGo();
    expect(screen.getByText(HOLIDAYS.body)).toBeInTheDocument();
  });

  it("does not bring back their suggested questions", async () => {
    const { asked, letGo } = backend("/api/suggested");
    await open(<AskPage />);
    await asked();
    await switchToNoor();
    await screen.findByText("A question for new_hire?");
    await letGo();
    expect(screen.queryByText("A question for security_engineer?")).not.toBeInTheDocument();
    expect(screen.getByText("A question for new_hire?")).toBeInTheDocument();
  });

  it("does not show their suggested questions while the next person's load", async () => {
    const { asked } = backend("/api/suggested", "new_hire");
    await open(<AskPage />);
    await screen.findByText("A question for security_engineer?");
    await switchToNoor();
    await asked();
    expect(screen.queryByText("A question for security_engineer?")).not.toBeInTheDocument();
  });

  it("does not finish an answer they left", async () => {
    const { asked, letGo } = backend("/api/documents/security/tls%402026-01-01");
    route.path = "/runs"; // picking someone on the Ask screen asks as them instead
    await open(<AskPage />);
    fireEvent.change(screen.getByLabelText("Your question"), {
      target: { value: "Which TLS?" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await asked();
    await switchToNoor();
    await letGo();
    expect(screen.queryByText(claim(/Only TLS 1.3/))).not.toBeInTheDocument();
  });

  it("does not finish an answer they left to ask the same as someone else", async () => {
    const { asked, letGo } = backend("/api/documents/security/tls%402026-01-01");
    await open(<AskPage />);
    fireEvent.change(screen.getByLabelText("Your question"), { target: { value: "Which TLS?" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await asked();
    await switchToNoor();
    await letGo();
    expect(screen.getByRole("region", { name: "Asked as Seo" })).toHaveTextContent("You stopped this one.");
  });

  it("does not finish an answer that was stopped", async () => {
    const { asked, letGo } = backend("/api/documents/security/tls%402026-01-01");
    await open(<AskPage />);
    fireEvent.change(screen.getByLabelText("Your question"), {
      target: { value: "Which TLS?" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await asked();
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    await letGo();
    expect(screen.getByText("You stopped this one.")).toBeInTheDocument();
    expect(screen.queryByText(claim(/Only TLS 1.3/))).not.toBeInTheDocument();
  });

  function Titles() {
    const { data } = useApi<{ documents: { title: string }[] }>("/documents");
    return <p>{data ? `Pages: ${data.documents.map((page) => page.title).join(", ")}.` : "Loading"}</p>;
  }

  it("hides what was read for them while the next person's copy loads", async () => {
    const { asked, letGo } = backend("/api/documents", "new_hire");
    await open(<Titles />);
    await screen.findByText("Pages: Holidays, TLS rules.");
    await switchToNoor();
    await asked();
    expect(screen.getByText("Loading")).toBeInTheDocument();
    await letGo();
    expect(await screen.findByText("Pages: Holidays.")).toBeInTheDocument();
  });

  it("shows nothing that was read for them", async () => {
    const { asked, letGo } = backend("/api/documents");
    await open(<Titles />);
    await asked();
    await switchToNoor();
    expect(await screen.findByText("Pages: Holidays.")).toBeInTheDocument();
    await letGo();
    expect(screen.getByText("Pages: Holidays.")).toBeInTheDocument();
  });
});

describe("what is open when the next person signs in", () => {
  it("is put away", async () => {
    backend("");
    await open(<AskPage />);
    fireEvent.click(await screen.findByRole("button", { name: "TLS rules" }));
    await screen.findByText(PAGE.body);
    await switchToNoor();
    expect(screen.queryByText(PAGE.body)).not.toBeInTheDocument();
  });

  it("does not name a page that could not be opened for the last one", async () => {
    backend("");
    await open(<AskPage />);
    const sheet = await screen.findByRole("button", { name: "TLS rules" });
    const reply = globalThis.fetch;
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) =>
      url.includes("tls") ? new Response("{}", { status: 503 }) : reply(url, init),
    );
    fireEvent.click(sheet);
    await screen.findByText(/“TLS rules” could not be opened/);
    await switchToNoor();
    expect(screen.queryByText(/TLS rules/)).not.toBeInTheDocument();
  });
});
