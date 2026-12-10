import type { ReactNode } from "react";

/**
 * The job detail page's icons, drawn as in the Claude Design canvas "Job detail redesign":
 * a dark outline over a pastel fill (DuoIcon), and plain outline glyphs that take the text
 * colour (LineIcon). All are decorative: the words next to them carry the meaning.
 */

const INK = "#0F172A";

const DUO = {
  pin: (
    <>
      <path d="M12 21s-7-6.2-7-11.5a7 7 0 0 1 14 0C19 14.8 12 21 12 21z" fill="#C7CDFE" />
      <circle cx="12" cy="9.5" r="2.5" fill="#FFFFFF" />
    </>
  ),
  building: (
    <>
      <rect x="4" y="3" width="16" height="18" rx="2.5" fill="#A7E3D8" />
      <path d="M9 8h.01M15 8h.01M9 12h.01M15 12h.01M10 21v-4h4v4" />
    </>
  ),
  briefcase: (
    <>
      <rect x="3" y="7" width="18" height="13" rx="2.5" fill="#DDC8FF" />
      <path d="M9 7V5a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v2" />
      <path d="M3 12.5h18" />
    </>
  ),
  banknote: (
    <>
      <rect x="3" y="6" width="18" height="12" rx="2.5" fill="#FFD9A8" />
      <circle cx="12" cy="12" r="2.5" fill="#FFFFFF" />
    </>
  ),
  info: (
    <>
      <circle cx="12" cy="12" r="9" fill="#C7CDFE" />
      <path d="M12 11v5M12 7.5v.5" />
    </>
  ),
  layers: (
    <>
      <path d="M3 13l9 5 9-5" />
      <path d="M3 17l9 5 9-5" />
      <path d="M12 3l9 5-9 5-9-5 9-5z" fill="#A7E3D8" />
    </>
  ),
  personCheck: (
    <>
      <circle cx="9" cy="8" r="3.5" fill="#DDC8FF" />
      <path d="M2.5 20c0-3.3 2.9-5.5 6.5-5.5s6.5 2.2 6.5 5.5" />
      <path d="M16.5 11l2 2 3.5-4" />
    </>
  ),
  code: (
    <>
      <rect x="3" y="4" width="18" height="16" rx="2.5" fill="#A7E3D8" />
      <path d="M9.5 9.5L7 12l2.5 2.5M14.5 9.5L17 12l-2.5 2.5" />
    </>
  ),
  star: (
    <path
      d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9L12 3.5z"
      fill="#FFD9A8"
    />
  ),
  gift: (
    <>
      <rect x="3.5" y="8" width="17" height="4.5" rx="1.5" fill="#FBC5D6" />
      <path d="M5 12.5V19a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6.5" />
      <path d="M12 8v13" />
      <path d="M12 8S10.5 3.5 8 4.2C6 4.8 7 8 12 8zM12 8s1.5-4.5 4-3.8c2 .6 1 3.8-4 3.8z" />
    </>
  ),
  list: (
    <>
      <rect x="3" y="4" width="18" height="16" rx="2.5" fill="#BFDBFE" />
      <path d="M8 9h8M8 12.5h8M8 16h5" />
    </>
  ),
  document: (
    <>
      <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" fill="#E9EBF3" />
      <path d="M14 3v5h5" />
      <path d="M9 13h6M9 17h4" />
    </>
  ),
  strengths: (
    <>
      <circle cx="12" cy="12" r="9" fill="#BBE5C8" />
      <path d="M8 12.5l2.8 2.8L16 9.5" />
    </>
  ),
  gaps: (
    <>
      <path d="M12 4l9 16H3l9-16z" fill="#FFD9A8" />
      <path d="M12 10v4M12 17v.5" />
    </>
  ),
  target: (
    <>
      <circle cx="12" cy="12" r="9" fill="#BFDBFE" />
      <circle cx="12" cy="12" r="5" fill="#FFFFFF" />
      <circle cx="12" cy="12" r="1.2" fill={INK} />
    </>
  ),
} satisfies Record<string, ReactNode>;

export type DuoName = keyof typeof DUO;

export function DuoIcon({ name, size = 20, className }: { name: DuoName; size?: number; className?: string }) {
  return (
    <svg
      className={className}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke={INK}
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {DUO[name]}
    </svg>
  );
}

const LINE = {
  check: <path d="M5 12.5l4.5 4.5L19 7.5" />,
  minus: <path d="M6 12h12" />,
  back: <path d="M15 18l-6-6 6-6" />,
  close: (
    <>
      <path d="M18 6L6 18" />
      <path d="M6 6l12 12" />
    </>
  ),
  send: (
    <>
      <path d="M22 2L11 13" />
      <path d="M22 2l-7 20-4-9-9-4 20-7z" />
    </>
  ),
  external: (
    <>
      <path d="M7 17L17 7" />
      <path d="M8 7h9v9" />
    </>
  ),
  prohibit: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M5.6 5.6l12.8 12.8" />
    </>
  ),
  info: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 11v5M12 7.5v.5" />
    </>
  ),
} satisfies Record<string, ReactNode>;

export type LineName = keyof typeof LINE;

export function LineIcon({
  name,
  size = 16,
  strokeWidth = 2,
  className,
}: {
  name: LineName;
  size?: number;
  strokeWidth?: number;
  className?: string;
}) {
  return (
    <svg
      className={className}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {LINE[name]}
    </svg>
  );
}

/** A description section's icon, from the icon key the parser (client or server) gave it. */
const SECTION_ICONS: Record<string, DuoName> = {
  "info-circle": "info",
  "clipboard-list": "layers",
  "graduation-cap": "personCheck",
  star: "star",
  gift: "gift",
  building: "building",
  code: "code",
  list: "list",
};

export function sectionIcon(key: string | undefined): DuoName {
  return (key && SECTION_ICONS[key]) || "layers";
}
