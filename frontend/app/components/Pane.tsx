import type { Ref } from "react";
import { day, groupName } from "../lib/format";
import type { Citation, HandbookPage, Person } from "../lib/types";
import { CloseIcon } from "./icons";
import { Reader } from "./Reader";

interface Props {
  page: HandbookPage;
  quotes: Citation[];
  /** Whose answer it was opened from, when that is not the person who is signed in. */
  as?: Person;
  /** It covers the screen, so nothing behind it can be used. */
  sheet: boolean;
  overFirst: boolean;
  title: Ref<HTMLHeadingElement>;
  onClose: () => void;
}

/** A page beside the answers, or over them on a small screen. */
export function Pane({ page, quotes, as, sheet, overFirst, title, onClose }: Props) {
  return (
    <aside
      className={`desk has-page${overFirst ? " over-first" : ""}`}
      aria-label="Source page"
      {...(sheet && { role: "dialog", "aria-modal": true })}
    >
      <div className="desk-bar">
        <div>
          <h2 ref={title} tabIndex={-1}>
            {page.title}
          </h2>
          <p className="note">
            {as && <span className="tag">Opened as {as.name}</span>}
            {page.groups.map(groupName).join(", ")}, in force from {day(page.effective_from)}
          </p>
        </div>
        <button type="button" className="icon-button desk-close" aria-label="Close the page" onClick={onClose}>
          <CloseIcon />
        </button>
      </div>
      <Reader page={page} quotes={quotes} />
    </aside>
  );
}
