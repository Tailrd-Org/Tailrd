import type { ReactNode } from "react";
import { DuoIcon, sectionIcon, type DuoName } from "./icons";

/** One section of a structured posting: the client-side parse or the cached server parse. */
export interface DescriptionSectionData {
  title: string;
  icon?: string;
  items?: string[];
  subsections?: { title: string; items: string[] }[];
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

/**
 * A posting section as it read before the redesign: its icon and heading, then its lines as
 * plain bullets (a labelled line stays whole), then each subsection under a small heading.
 * `heading={false}` leaves the heading out when the one right above already says it.
 */
export default function DescriptionSection({
  section,
  heading = true,
}: {
  section: DescriptionSectionData;
  heading?: boolean;
}) {
  const items = strings(section.items);
  const subsections = subsectionsOf(section);
  if (items.length === 0 && subsections.length === 0) return null;

  const title = typeof section.title === "string" && section.title.trim() ? section.title : "Details";
  return (
    <div className="desc-section">
      {heading && (
        <h3 className="desc-section-title">
          <DuoIcon name={sectionIcon(section.icon)} size={20} />
          {title}
        </h3>
      )}
      {items.length > 0 && (
        <ul className="desc-section-list">
          {items.map((item, i) => (
            <li key={i}>{item}</li>
          ))}
        </ul>
      )}
      {subsections.map((sub, k) => (
        <div key={k} className="desc-subsection">
          {sub.title && <h4 className="desc-subsection-title">{sub.title}</h4>}
          <ul className="desc-section-list">
            {sub.items.map((item, j) => (
              <li key={j}>{item}</li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}
