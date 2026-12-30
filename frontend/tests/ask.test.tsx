import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import Nav from "@/app/components/Nav";
import AskPage from "@/app/page";
import { SessionProvider } from "@/app/lib/session";
import { claim } from "./claim";

vi.mock("next/navigation", () => ({ usePathname: () => "/" }));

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
  body: "## Versions\n\nOld text. TLS 1.3 must be used for new work. More text.",
  passages: [
    {
      id: "tls#1",
      heading: "TLS rules",
      kind: "text",
      start_char: 13,
      end_char: 70,
    },
  ],
  versions: [
    {
      id: "security/tls@2026-01-01",
      current: true,
      effective_from: "2026-01-01",
      effective_to: null,
    },
  ],
};
const QUOTE = {
  chunk_id: "tls#1",
  quote: "TLS 1.3 must be used for new work",
  document_id: PAGE.id,
  title: PAGE.title,
  heading: PAGE.title,
  effective_from: "2026-01-01",
  current: true,
  start: 10,
  end: 43,
};
const TOTALS = {
  input_tokens: 1,
  output_tokens: 1,
  cost_usd: 0.0006,
  latency_ms: 3700,
  model: "m",
};

const event = (name: string, data: unknown) =>
  `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;

/** A pretend backend: it remembers who is signed in, and only the security engineer gets an answer. */
function backend(over: { live?: boolean; answer?: object } = {}) {
  let user = "security_engineer";
  const asked: string[] = [];
  const reply = (body: unknown) => Response.json(body);
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (url === "/api/session" && init?.method === "POST") {
      user = (JSON.parse(String(init.body)) as { user_id: string }).user_id;
      return reply({});
    }
    if (url === "/api/session")
      return reply({
        user: PEOPLE.find((person) => person.id === user),
        people: PEOPLE,
        live: over.live ?? true,
        budget: { spent_usd: 0, cap_usd: 2 },
        public: true,
        library: [
          { name: "everyone", pages: 1 },
          { name: "security", pages: 1 },
        ],
      });
    if (url === "/api/suggested")
      return reply({ questions: user ? ["Suggested first?"] : [] });
    if (url === "/api/documents") return reply({ documents: [] });
    if (url.startsWith("/api/documents/"))
      return user === "security_engineer"
        ? reply(PAGE)
        : new Response('{"error":"no"}', { status: 404 });
    asked.push(user);
    const found = {
      status: "verified",
      sentences: [
        {
          text: "Use TLS 1.3.",
          citations: [QUOTE],
          calculation: null,
          problems: [],
        },
      ],
    };
    const refused = {
      status: "not_found",
      sentences: [],
      text: "I can't find this in the documents you can open.",
    };
    const answer =
      over.answer ?? (user === "security_engineer" ? found : refused);
    return new Response(
      event("run", { id: "r1", recorded: false, mode: "agent" }) +
        event("answer", {
          text: "",
          notes: [],
          run_id: "r1",
          totals: TOTALS,
          ...answer,
        }),
    );
  });
  return asked;
}

async function open() {
  render(
    <SessionProvider>
      <Nav />
      <AskPage />
    </SessionProvider>,
  );
  await screen.findByPlaceholderText(/know\?/);
}

async function ask(question: string) {
  fireEvent.change(screen.getByLabelText("Your question"), {
    target: { value: question },
  });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
  });
}

describe("asking", () => {
  it("lights up the quoted words in the page when a claim is opened", async () => {
    backend();
    await open();
    await ask("Is TLS 1.2 fine?");
    fireEvent.click(
      await screen.findByRole("button", { name: "Quote 1, from TLS rules" }),
    );
    const page = await screen.findByRole("complementary", {
      name: "Source page",
    });
    expect(within(page).getByText(QUOTE.quote).tagName).toBe("MARK");
    expect(page).toHaveTextContent("Old text. TLS 1.3 must be used");
    expect(screen.getByText("Verified")).toBeInTheDocument();
  });

  const wide = () =>
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query.startsWith("(min-width: 1101px)"),
    }));

  it("opens the first quoted page by itself on a wide screen, after showing it on the shelf", async () => {
    wide();
    backend();
    await open();
    await ask("Is TLS 1.2 fine?");
    await screen.findByText(claim(/Use TLS 1.3/));
    expect(
      screen.getByRole("complementary", { name: "Library" }),
    ).toBeInTheDocument();
    const page = await screen.findByRole(
      "complementary",
      { name: "Source page" },
      { timeout: 2000 },
    );
    expect(within(page).getByText(QUOTE.quote).tagName).toBe("MARK");
  });

  it("does not open the last person's page when someone else signs in first", async () => {
    wide();
    backend();
    await open();
    await ask("Is TLS 1.2 fine?");
    await screen.findByText(claim(/Use TLS 1.3/));
    fireEvent.click(screen.getByRole("button", { name: /Noor\s*New hire/ }));
    await waitFor(() =>
      expect(screen.queryByText(claim(/Use TLS 1.3/))).not.toBeInTheDocument(),
    );
    await act(() => new Promise((done) => setTimeout(done, 800)));
    expect(
      screen.queryByRole("complementary", { name: "Source page" }),
    ).not.toBeInTheDocument();
  });

  it("is not stopped by the second click of a double click", async () => {
    backend();
    await open();
    fireEvent.change(screen.getByLabelText("Your question"), {
      target: { value: "Is TLS 1.2 fine?" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }), { detail: 1 });
    fireEvent.click(screen.getByRole("button", { name: "Stop" }), {
      detail: 2,
    });
    expect(await screen.findByText(claim(/Use TLS 1.3/))).toBeInTheDocument();
    expect(screen.queryByText("You stopped this one.")).not.toBeInTheDocument();
  });

  it("is still the same person after the tab is loaded again", async () => {
    backend();
    await open();
    fireEvent.click(screen.getByRole("button", { name: /Noor\s*New hire/ }));
    await screen.findByPlaceholderText("What does Noor want to know?");
    cleanup();
    backend(); // signed in as Seo, as another tab left it
    await open();
    expect(
      screen.getByPlaceholderText("What does Noor want to know?"),
    ).toBeInTheDocument();
  });

  it("asks the same question as someone else and keeps both answers", async () => {
    const asked = backend();
    await open();
    await ask("Is TLS 1.2 fine?");
    fireEvent.click(await screen.findByRole("button", { name: "Noor" }));
    expect(
      await screen.findByText(
        "I can't find this in the documents you can open.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(claim(/Use TLS 1.3/))).toBeInTheDocument();
    expect(asked).toEqual(["security_engineer", "new_hire"]);
    expect(
      screen.getByText("Seo, security engineer. Can open 2 of 2 pages."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Noor, new hire. Can open 1 of 2 pages."),
    ).toBeInTheDocument();
  });

  it("clears the last person's answers when someone else signs in", async () => {
    backend();
    await open();
    await ask("Is TLS 1.2 fine?");
    await screen.findByText(claim(/Use TLS 1.3/));
    fireEvent.click(screen.getByRole("button", { name: /Noor\s*New hire/ }));
    await waitFor(() =>
      expect(screen.queryByText(claim(/Use TLS 1.3/))).not.toBeInTheDocument(),
    );
  });

  it("says plainly when an answer isn't verified, and why", async () => {
    const sentences = [
      {
        text: "It is 30 days.",
        citations: [],
        calculation: null,
        problems: ["30 is not in the quoted text"],
      },
    ];
    backend({
      answer: {
        status: "unverified",
        sentences,
        notes: ["It may be incomplete."],
      },
    });
    await open();
    await ask("How long is it?");
    expect(await screen.findByText("Not verified")).toBeInTheDocument();
    expect(
      screen.getByText("Sentence 1: 30 is not in the quoted text"),
    ).toBeInTheDocument();
    expect(screen.queryByText("Verified")).not.toBeInTheDocument();
  });

  it("says there is no API key, and still offers questions to try", async () => {
    backend({ live: false });
    await open();
    expect(
      await screen.findByRole("button", { name: "Suggested first?" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/No API key is set/)).toBeInTheDocument();
  });

  it("says so when the backend is down", async () => {
    vi.stubGlobal("fetch", async () => {
      throw new TypeError("failed to fetch");
    });
    render(
      <SessionProvider>
        <AskPage />
      </SessionProvider>,
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The backend is not answering",
    );
  });
});
