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
  clock: (
    <>
      <circle cx="12" cy="12" r="9" fill="#BFDBFE" />
      <path d="M12 7v5l3 2" />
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
  lock: (
    <>
      <rect x="5" y="11" width="14" height="9" rx="2.5" fill="#C7CDFE" />
      <path d="M8 11V8a4 4 0 0 1 8 0v3" />
      <path d="M12 14.5v2" />
    </>
  ),
  eye: (
    <>
      <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z" />
      <circle cx="12" cy="12" r="3.2" fill="#FBC5D6" />
    </>
  ),
  card: (
    <>
      <rect x="3" y="5" width="18" height="14" rx="2.5" fill="#FFD9A8" />
      <path d="M3 10h18" />
      <path d="M7 15h3" />
    </>
  ),
  database: (
    <>
      <path d="M5 6v6c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12v6c0 1.7 3.1 3 7 3s7-1.3 7-3v-6" />
      <ellipse cx="12" cy="6" rx="7" ry="3" fill="#A7E3D8" />
    </>
  ),
  gradCap: (
    <>
      <path d="M6 11.5V16c0 1.2 2.7 2.5 6 2.5s6-1.3 6-2.5v-4.5" />
      <path d="M2 9l10-5 10 5-10 5-10-5z" fill="#BFDBFE" />
      <path d="M22 9v5" />
    </>
  ),
  cube: (
    <>
      <path d="M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3z" />
      <path d="M12 3l8 4.5-8 4.5-8-4.5L12 3z" fill="#FFD9A8" />
      <path d="M12 12v9" />
    </>
  ),
  code: (
    <>
      <rect x="3" y="4" width="18" height="16" rx="2.5" fill="#A7E3D8" />
      <path d="M9.5 9.5L7 12l2.5 2.5M14.5 9.5L17 12l-2.5 2.5" />
    </>
  ),
  bulb: (
    <>
      <path d="M8.5 14.5a6 6 0 1 1 7 0c-.6.5-1 1.2-1 2V17h-5v-.5c0-.8-.4-1.5-1-2z" fill="#DDC8FF" />
      <path d="M9.5 20.5h5" />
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
  people: (
    <>
      <circle cx="9" cy="8.5" r="3" fill="#DDC8FF" />
      <path d="M3.5 19c0-3 2.5-5 5.5-5s5.5 2 5.5 5" />
      <path d="M15.5 5.6a3 3 0 0 1 0 5.8M17 14.3c2 .6 3.5 2.3 3.5 4.7" />
    </>
  ),
  list: (
    <>
      <rect x="3" y="4" width="18" height="16" rx="2.5" fill="#BFDBFE" />
      <path d="M8 9h8M8 12.5h8M8 16h5" />
    </>
  ),
  checkBadge: (
    <>
      <circle cx="12" cy="12" r="9" fill="#C7CDFE" />
      <path d="M8 12.5l2.8 2.8L16 9.5" />
    </>
  ),
  sparkle: (
    <>
      <path d="M11 4l1.9 5.1L18 11l-5.1 1.9L11 18l-1.9-5.1L4 11l5.1-1.9L11 4z" fill="#C7CDFE" />
      <path d="M18.5 15.5l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7.7-1.8z" />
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

/**
 * An icon for a labelled row ("Education", "Required", "Authentication & cloud sync"),
 * picked from the words in its label. A label leads with what it is about, so the rule
 * that matches earliest in it wins ("Database architecture & security" is a database);
 * a tie goes to the rule listed first.
 */
const ROW_ICON_RULES: ReadonlyArray<[RegExp, DuoName]> = [
  [/\b(prefer|nice to have|bonus|plus)/i, "star"],
  [/\b(required|requirement|must|minimum|basic)/i, "checkBadge"],
  [/\b(educat|degree|school|universit|college|gpa|graduat|student|certif)/i, "gradCap"],
  [/\b(secur|auth|privacy|complian|permission)/i, "lock"],
  [/\b(data|database|sql|storage|warehouse|analytic)/i, "database"],
  [/\b(ai|ml|llm)\b|\b(machine learning|vision|model)/i, "eye"],
  [/\b(pay|salary|compensat|billing|payment|subscription|equity)/i, "card"],
  [/\b(benefit|perk|health|insurance|vacation|pto|leave)/i, "gift"],
  [/\b(team|collaborat|people|mentor|leadership|communicat)/i, "people"],
  [/\b(mindset|attitude|curio|passion|culture|values|personal|soft skill)/i, "bulb"],
  [/\b(experience|background|track record|portfolio|project)/i, "cube"],
  [/\b(technical|skill|stack|language|programming|cod|software|engineer|tool|framework|api|infrastructure|cloud)/i, "code"],
  [/\b(location|office|remote|hybrid|on-?site|travel|relocat)/i, "pin"],
  [/\b(schedule|hours|time|shift|availability)/i, "clock"],
];

export function rowIcon(label: string): DuoName {
  let best: { at: number; icon: DuoName } | null = null;
  for (const [pattern, icon] of ROW_ICON_RULES) {
    const match = pattern.exec(label);
    if (match && (best === null || match.index < best.at)) best = { at: match.index, icon };
  }
  return best?.icon ?? "sparkle";
}
