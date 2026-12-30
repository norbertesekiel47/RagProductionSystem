const GROUP_NAMES: Record<string, string> = {
  everyone: "Everyone",
  engineering: "Engineering",
  security: "Security",
  people: "People",
  support: "Support",
  finance: "Finance",
  admin: "Admin only",
};

export const groupName = (group: string) => GROUP_NAMES[group] ?? group;

/** "37 of 78 pages": how much of the library someone in these groups can open. */
export function reach(groups: string[], library: { name: string; pages: number }[]): string {
  const count = (shelves: typeof library) => shelves.reduce((sum, shelf) => sum + shelf.pages, 0);
  return `${count(library.filter((shelf) => groups.includes(shelf.name)))} of ${count(library)} pages`;
}

export const seconds = (ms: number) => (ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`);

/** Small amounts need more digits: $0.0007 says something and $0.00 does not. */
export function dollars(amount: number): string {
  if (amount === 0) return "$0";
  return `$${amount.toFixed(amount < 0.01 ? 4 : amount < 1 ? 3 : 2)}`;
}

export const percent = (share: number) => `${Math.round(share * 100)}%`;

export const plural = (n: number, one: string, many = `${one}s`) =>
  `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;

const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

/** "2026-09-11" as "11 Sept 2026". Dates have no time zone, so none is applied. */
export const day = (iso: string) => DAY.format(new Date(`${iso.slice(0, 10)}T00:00:00Z`));

export function ago(iso: string, now = Date.now()): string {
  const minutes = Math.round((now - new Date(iso).getTime()) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 48 * 60) return `${Math.round(minutes / 60)} h ago`;
  return `${Math.round(minutes / 1440)} days ago`;
}

/** The start of a passage, cut between two words. */
export function opening(text: string, most = 200): string {
  if (text.length <= most) return text;
  return `${text.slice(0, text.lastIndexOf(" ", most) || most).trimEnd()}…`;
}

export const withArticle = (words: string) => `${/^[aeiou]/i.test(words) ? "an" : "a"} ${words}`;
