// One icon family: 24-unit grid, 1.75 stroke, round ends.

function Icon({ children }: { children: React.ReactNode }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width="18"
      height="18"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {children}
    </svg>
  );
}

export const AskIcon = () => (
  <Icon>
    <circle cx="10.5" cy="10.5" r="6" />
    <path d="m15 15 5 5M8.5 9.5h4M8.5 12h2.5" />
  </Icon>
);
export const PagesIcon = () => (
  <Icon>
    <path d="M7 3.5h7l4.5 4.5v12.5H7zM14 3.5V8h4.5M4 6.5v14" />
  </Icon>
);
export const RunsIcon = () => (
  <Icon>
    <path d="M4 6h7M8 12h9M13 18h7" />
  </Icon>
);
export const EvaluationIcon = () => (
  <Icon>
    <path d="M4 20.5h16M7 16.5v-5M12 16.5v-9M17 16.5v-12" />
  </Icon>
);
export const RedTeamIcon = () => (
  <Icon>
    <path d="M12 3.5 5.5 6v5c0 4.2 2.8 7.4 6.5 9 3.7-1.6 6.5-4.8 6.5-9V6zM12 8.5v4M12 15.75v.01" />
  </Icon>
);
export const MenuIcon = () => (
  <Icon>
    <path d="M4 7h16M4 12h16M4 17h16" />
  </Icon>
);
export const CloseIcon = () => (
  <Icon>
    <path d="m6 6 12 12M18 6 6 18" />
  </Icon>
);
export const BackIcon = () => (
  <Icon>
    <path d="M19 12H5M11 6l-6 6 6 6" />
  </Icon>
);
export const MoonIcon = () => (
  <Icon>
    <path d="M20 13.4A8 8 0 1 1 10.6 4a6.4 6.4 0 0 0 9.4 9.4Z" />
  </Icon>
);
export const SunIcon = () => (
  <Icon>
    <circle cx="12" cy="12" r="4" />
    <path d="M12 3v1.8M12 19.2V21M21 12h-1.8M4.8 12H3M18.4 5.6l-1.3 1.3M6.9 17.1l-1.3 1.3M18.4 18.4l-1.3-1.3M6.9 6.9 5.6 5.6" />
  </Icon>
);
export const CheckIcon = () => (
  <Icon>
    <circle cx="12" cy="12" r="8.5" />
    <path d="m8.25 12.25 2.6 2.6 5-5.35" />
  </Icon>
);
export const WarnIcon = () => (
  <Icon>
    <path d="M12 4 3.5 19h17zM12 10v4M12 16.6v.01" />
  </Icon>
);
export const NothingIcon = () => (
  <Icon>
    <circle cx="12" cy="12" r="8.5" />
    <path d="M8.5 12h7" />
  </Icon>
);
export const LockIcon = () => (
  <Icon>
    <path d="M6.5 11h11v9h-11zM9 11V8a3 3 0 0 1 6 0v3" />
  </Icon>
);
