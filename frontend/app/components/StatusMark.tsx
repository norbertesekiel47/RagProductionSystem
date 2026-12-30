import type { Status } from "../lib/types";
import { CheckIcon, NothingIcon, WarnIcon } from "./icons";

const LOOK: Record<Status, { tone: string; label: string; Icon: () => React.JSX.Element }> = {
  verified: { tone: "good", label: "Verified", Icon: CheckIcon },
  unverified: { tone: "warn", label: "Not verified", Icon: WarnIcon },
  not_found: { tone: "quiet", label: "Nothing found", Icon: NothingIcon },
  stopped: { tone: "warn", label: "Ran out of time", Icon: WarnIcon },
  cut_off: { tone: "quiet", label: "Cut off", Icon: NothingIcon },
  search_only: { tone: "quiet", label: "Search only", Icon: NothingIcon },
};

export function StatusMark({ status }: { status: Status }) {
  const { tone, label, Icon } = LOOK[status] ?? LOOK.stopped;
  return (
    <span className={`status ${tone}`}>
      <Icon />
      {label}
    </span>
  );
}
