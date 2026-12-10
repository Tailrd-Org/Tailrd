import type { ReactNode } from "react";
import { DuoIcon, LineIcon, rowIcon, sectionIcon, type DuoName } from "./icons";

/** One section of a structured posting: the client-side parse or the cached server parse. */
export interface DescriptionSectionData {
  title: string;
  icon?: string;
  items?: string[];
  subsections?: { title: string; items: string[] }[];
}

/** Sections whose lines read as paragraphs, not as a list. */
const PROSE_ICONS = new Set(["info-circle", "building"]);
/** Sections listing what the role asks for or offers: a check per line, as in the design. */
const CHECK_ICONS = new Set(["graduation-cap", "star", "code", "gift"]);

type Marker = "check" | "dot";

const LEAD = /^([^:]{2,60}):\s+(\S[\s\S]*)$/;

/**
 * "Authentication & cloud data sync: Build, optimize…" splits into a label and its text. A
 * sentence that happens to hold a colon does not: its "label" is too long or holds a sentence end.
 */
export function splitLead(item: string): { lead: string; rest: string } | null {
  const match = LEAD.exec(item.trim());
  if (!match) return null;
  const lead = match[1].trim();
  const rest = match[2].trim();
  if (lead.split(/\s+/).length > 8 || /[.!?](\s|$)/.test(lead) || rest.length < 3) return null;
  return { lead, rest };
}

function strings(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string" && item.trim().length > 0)
    : [];
}

function subsectionsOf(section: DescriptionSectionData): { title: string; items: string[] }[] {
  if (!Array.isArray(section.subsections)) return [];
  return section.subsections
    .map((sub) => ({ title: typeof sub?.title === "string" ? sub.title.trim() : "", items: strings(sub?.items) }))
    .filter((sub) => sub.items.length > 0);
}

/** Whether a section has anything to show (a server parse can hold empty ones). */
export function hasContent(section: DescriptionSectionData): boolean {
  return strings(section.items).length > 0 || subsectionsOf(section).length > 0;
}

export function SectionCard({
  icon,
  title,
  className = "",
  children,
}: {
  icon: DuoName;
  title: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section className={`jd-card jd-section${className ? ` ${className}` : ""}`}>
      <div className="jd-section-head">
        <span className="jd-section-icon">
          <DuoIcon name={icon} size={28} />
        </span>
        <h2 className="detail-section-title">{title}</h2>
      </div>
      {children}
    </section>
  );
}

function Checklist({ items, marker }: { items: string[]; marker: Marker }) {
  return (
    <ul className="jd-checklist">
      {items.map((item, i) => (
        <li key={i}>
          {marker === "check" ? (
            <LineIcon name="check" size={18} strokeWidth={2.2} className="jd-check" />
          ) : (
            <span className="jd-dot" aria-hidden="true" />
          )}
          <span>{item}</span>
        </li>
      ))}
    </ul>
  );
}

function Row({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="jd-row">
      <div className="jd-row-head">
        <span className="jd-row-icon">
          <DuoIcon name={rowIcon(title)} size={26} />
        </span>
        <h3 className="jd-row-title">{title}</h3>
      </div>
      <div className="jd-row-body">{children}</div>
    </div>
  );
}

type Block = { kind: "row"; lead: string; rest: string } | { kind: "plain"; items: string[] };

/** Labelled lines become rows; the unlabelled lines between them stay together as one list. */
function toBlocks(items: string[]): Block[] {
  const blocks: Block[] = [];
  for (const item of items) {
    const lead = splitLead(item);
    const last = blocks[blocks.length - 1];
    if (lead) blocks.push({ kind: "row", ...lead });
    else if (last?.kind === "plain") last.items.push(item);
    else blocks.push({ kind: "plain", items: [item] });
  }
  return blocks;
}

/**
 * A posting section as a card: paragraphs for an overview, labelled rows where most lines
 * carry a label (or the parse split the section into Required / Preferred), else a list.
 */
export default function DescriptionSection({ section }: { section: DescriptionSectionData }) {
  const items = strings(section.items);
  const subsections = subsectionsOf(section);
  if (items.length === 0 && subsections.length === 0) return null;

  const title = typeof section.title === "string" && section.title.trim() ? section.title : "Details";
  const icon = sectionIcon(section.icon);
  const prose = PROSE_ICONS.has(section.icon ?? "");
  const marker: Marker = CHECK_ICONS.has(section.icon ?? "") ? "check" : "dot";
  const labelled = prose ? 0 : items.filter((item) => splitLead(item)).length;
  const leadRows = labelled >= 2 && labelled * 2 >= items.length;

  if (prose) {
    return (
      <SectionCard icon={icon} title={title}>
        <div className="jd-prose">
          {items.map((item, i) => (
            <p key={i}>{item}</p>
          ))}
        </div>
      </SectionCard>
    );
  }

  if (!leadRows && subsections.length === 0) {
    return (
      <SectionCard icon={icon} title={title}>
        <Checklist items={items} marker={marker} />
      </SectionCard>
    );
  }

  const blocks: Block[] = leadRows ? toBlocks(items) : items.length > 0 ? [{ kind: "plain", items }] : [];
  return (
    <SectionCard icon={icon} title={title} className="jd-section-rows">
      <div className="jd-rows">
        {blocks.map((block, i) =>
          block.kind === "row" ? (
            <Row key={i} title={block.lead}>
              <p>{block.rest}</p>
            </Row>
          ) : (
            <div key={i} className="jd-row jd-row-plain">
              <Checklist items={block.items} marker={marker} />
            </div>
          ),
        )}
        {subsections.map((sub, i) =>
          sub.title ? (
            <Row key={`sub-${i}`} title={sub.title}>
              <Checklist items={sub.items} marker="check" />
            </Row>
          ) : (
            <div key={`sub-${i}`} className="jd-row jd-row-plain">
              <Checklist items={sub.items} marker="check" />
            </div>
          ),
        )}
      </div>
    </SectionCard>
  );
}
