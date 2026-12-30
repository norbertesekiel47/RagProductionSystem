import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = { title: "Not found" };

export default function NotFound() {
  return (
    <div className="screen">
      <header className="screen-head">
        <div>
          <h1>There is nothing at this address</h1>
          <p>
            <Link href="/">Ask a question</Link> or <Link href="/pages">look through the pages</Link> instead.
          </p>
        </div>
      </header>
    </div>
  );
}
