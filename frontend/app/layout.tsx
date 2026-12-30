import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono, Source_Serif_4 } from "next/font/google";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/shell.css";
import "./styles/ask.css";
import "./styles/turn.css";
import "./styles/answer.css";
import "./styles/desk.css";
import "./styles/page.css";
import "./styles/data.css";
import "./styles/results.css";
import "./styles/touch.css";
import Nav from "./components/Nav";
import { Connection } from "./components/Waiting";
import { AskingProvider } from "./lib/asking";
import { SessionProvider } from "./lib/session";

const sans = Geist({ subsets: ["latin"], variable: "--font-sans", display: "swap" });
const mono = Geist_Mono({ subsets: ["latin"], variable: "--font-mono", display: "swap" });
// The handbook's own words are set in a serif, so a page never looks like something the app wrote.
const serif = Source_Serif_4({ subsets: ["latin"], variable: "--font-serif", display: "swap" });

export const metadata: Metadata = {
  title: { default: "Handbook", template: "%s · Handbook" },
  description: "Ask a company handbook. Every sentence of an answer points to the words it rests on.",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f2f5f7" },
    { media: "(prefers-color-scheme: dark)", color: "#080c0f" },
  ],
};

// Runs before the first paint, so a saved theme never flashes.
const savedTheme = `try{var t=localStorage.getItem("theme");if(t==="light"||t==="dark")document.documentElement.dataset.theme=t}catch(e){}`;

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable} ${serif.variable}`} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: savedTheme }} />
      </head>
      <body>
        <a className="skip" href="#main">
          Skip to the page
        </a>
        <SessionProvider>
          <AskingProvider>
            <Nav />
            <main className="main" id="main" tabIndex={-1}>
              <Connection />
              {children}
            </main>
          </AskingProvider>
        </SessionProvider>
      </body>
    </html>
  );
}
