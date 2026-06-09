import Link from "next/link";

const LINKS = [
  { href: "/", label: "Chat" },
  { href: "/ingest", label: "Ingest" },
  { href: "/metrics", label: "Metrics" },
  { href: "/redteam", label: "Red Team" },
];

export default function Nav() {
  return (
    <nav aria-label="Primary" className="nav">
      <Link href="/" className="nav-brand">
        RAG System
      </Link>
      <ul className="nav-links">
        {LINKS.map((link) => (
          <li key={link.href}>
            <Link href={link.href}>{link.label}</Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
