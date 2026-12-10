import { bandTone, cardFit, fitSummary, impactViews, type FitFields, type ImpactView } from "../../lib/fit";
import { DuoIcon, LineIcon } from "./icons";

export interface MatchItem {
  label: string;
  impact?: string;
  note?: string;
  code?: string;
}

/** POST /ai/match-breakdown: the deterministic fit engine's result (backend/schemas/match.py). */
export interface MatchBreakdown {
  outcome: string; // SCORED | SCORED_LOW_CONFIDENCE | NEEDS_REVIEW | GATE_FAIL
  band?: string | null;
  display_score?: number | null; // set only for SCORED
  headline?: string;
  basis?: string;
  strength_items?: MatchItem[];
  gaps?: MatchItem[];
  to_improve?: string[];
  notes?: string[];
  interval?: { low: number; high: number; display: boolean } | null;
}

interface Props {
  /** The job card's fields: its result shows until the breakdown answers. */
  job: FitFields;
  breakdown: MatchBreakdown | null;
  loading: boolean;
  error: string;
}

function Impact({ view }: { view: ImpactView }) {
  const tone = view.word.toLowerCase().includes("plus") ? "plus" : "gap";
  return (
    <span className={`fit-impact fit-impact-${tone}`} title={view.raw} aria-label={`${view.word} (${view.raw})`}>
      <span className="fit-impact-bar" aria-hidden="true">
        <span className="fit-impact-fill" style={{ width: `${view.width}%` }} />
      </span>
      <span aria-hidden="true">{view.word}</span>
    </span>
  );
}

const REQUIRED_SKILLS = /^(\d+) of (\d+) required skills?$/i;

/** The engine's "k of n required skills" line (DECISIONS D-55), drawn as n segments. */
function requiredSkills(label: string): { have: number; of: number } | null {
  const match = REQUIRED_SKILLS.exec(label.trim());
  if (!match) return null;
  const have = Number(match[1]);
  const of = Number(match[2]);
  return of > 0 && of <= 20 && have <= of ? { have, of } : null;
}

function SkillSegments({ have, of }: { have: number; of: number }) {
  return (
    <span className="jd-segments" aria-hidden="true" style={{ gridTemplateColumns: `repeat(${of}, minmax(0, 1fr))` }}>
      {Array.from({ length: of }, (_, i) => (
        <span key={i} className={`jd-segment${i < have ? " is-on" : ""}`} />
      ))}
    </span>
  );
}

function FitList({
  kind,
  items,
  impacts,
}: {
  kind: "strengths" | "gaps";
  items: MatchItem[];
  impacts: Array<ImpactView | null> | null;
}) {
  if (items.length === 0) return null;
  const strengths = kind === "strengths";
  return (
    <section className={`jd-card jd-fit-list jd-fit-${kind}`}>
      <div className="jd-fit-list-head">
        <DuoIcon name={strengths ? "strengths" : "gaps"} size={24} />
        <h2 className="fit-section-title">{strengths ? "Strengths" : "Gaps"}</h2>
      </div>
      <ul className="fit-items">
        {items.map((item, i) => {
          const skills = requiredSkills(item.label);
          return (
            <li key={`${item.code || item.label}-${i}`} className={`fit-item${skills ? " jd-fit-skills" : ""}`}>
              <span className="fit-item-row">
                <LineIcon name={strengths ? "check" : "minus"} size={18} strokeWidth={2.2} className="jd-fit-mark" />
                <span className="fit-item-label">{item.label}</span>
                {impacts?.[i] && <Impact view={impacts[i]!} />}
              </span>
              {skills && <SkillSegments {...skills} />}
              {item.note && <span className="fit-item-note">{item.note}</span>}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

// matcher/explain/counterfactual.py: "Adding demonstrated Terraform experience would move this
// to roughly 84", with the new band in parentheses when it changes.
const IMPROVE = /^Adding (demonstrated )?(.+?)( experience)? would move this to roughly (\d+)(?: \(([^)]+)\))?\.?$/;

function ImproveItem({ text }: { text: string }) {
  const match = IMPROVE.exec(text.trim());
  if (!match) {
    return (
      <li className="jd-improve">
        <p className="jd-improve-text">{text}</p>
      </li>
    );
  }
  const [, demonstrated = "", what, experience = "", score, band] = match;
  return (
    <li className="jd-improve">
      <p className="jd-improve-text">
        Adding {demonstrated}
        <strong>{what}</strong>
        {experience} would move this to roughly
      </p>
      <span className="jd-improve-score">
        <span className="jd-improve-number">{score}</span>
        {band && <span className="jd-improve-band">{band}</span>}
      </span>
    </li>
  );
}

function ImproveList({ items }: { items: string[] }) {
  if (items.length === 0) return null;
  return (
    <section className="jd-card jd-fit-list jd-fit-improve">
      <div className="jd-fit-list-head">
        <DuoIcon name="target" size={24} />
        <h2 className="fit-section-title">To improve</h2>
      </div>
      <ul className="fit-texts jd-improve-list">
        {items.map((text, i) => (
          <ImproveItem key={i} text={text} />
        ))}
      </ul>
    </section>
  );
}

function NotesCard({ notes }: { notes: string[] }) {
  if (notes.length === 0) return null;
  return (
    <section className="jd-card jd-note fit-notes">
      <LineIcon name="info" size={20} className="jd-note-icon" />
      <div className="jd-note-body">
        <h2 className="jd-note-title">{notes.length > 1 ? "Notes" : "Note"}</h2>
        {notes.length > 1 ? (
          <ul className="fit-texts">
            {notes.map((text, i) => (
              <li key={i}>{text}</li>
            ))}
          </ul>
        ) : (
          <p>{notes[0]}</p>
        )}
      </div>
    </section>
  );
}

/**
 * The number, or the range when the interval is displayed (D-54), on a 0-100 track. The
 * engine's headline ("Fit score 64 · Partial match") is what assistive tech reads; the drawn
 * number, track and band pill say the same thing to the eye.
 */
function ScoreMeter({
  score,
  interval,
  headline,
}: {
  score: number;
  interval: { low: number; high: number } | null;
  headline: string;
}) {
  const clamp = (n: number) => Math.max(0, Math.min(100, n));
  const start = interval ? clamp(interval.low) : 0;
  const end = interval ? clamp(interval.high) : clamp(score);
  const width = interval ? Math.max(1.5, end - start) : end;
  return (
    <>
      <p className="fit-headline jd-sr-only">{headline}</p>
      <div className="jd-score" aria-hidden="true">
        <span className="match-number-large">{interval ? `${interval.low}–${interval.high}` : score}</span>
        <span className="jd-score-of">out of 100</span>
      </div>
      <div className="jd-meter" aria-hidden="true">
        <span className="jd-meter-track">
          <span className="jd-meter-fill" style={{ left: `${start}%`, width: `${width}%` }} />
        </span>
        <span className="jd-meter-scale">
          <span>0</span>
          <span>50</span>
          <span>100</span>
        </span>
      </div>
    </>
  );
}

/**
 * The detail page's fit column (display rules: lib/fit.ts and DECISIONS D-52 / D-54). Only a
 * SCORED breakdown shows a number; until the breakdown answers, the card's band or outcome
 * words stand in, never its number.
 */
export default function FitPanel({ job, breakdown, loading, error }: Props) {
  // The full result once the breakdown answers; until then, the card's.
  const cardResult = cardFit(job);
  const scored = !!breakdown && breakdown.outcome === "SCORED" && typeof breakdown.display_score === "number";
  const score = scored ? breakdown!.display_score! : 0;
  const showScore = scored && score > 0;
  const headline = breakdown ? breakdown.headline || "" : cardResult ? fitSummary(cardResult) : "";
  const band = breakdown ? breakdown.band : cardResult?.kind === "band" ? cardResult.band : null;
  // A displayed interval replaces the number everywhere (D-54).
  const interval = scored && breakdown?.interval?.display ? breakdown.interval : null;
  const strengthItems = breakdown?.strength_items ?? [];
  const gapItems = breakdown?.gaps ?? [];
  // Impacts are shown on SCORED results only, as words sized against the largest one.
  const impacts = scored ? impactViews([...strengthItems, ...gapItems].map((item) => item.impact)) : null;
  const done = !!breakdown && !loading;

  return (
    <aside className="jd-aside job-detail-sidebar" aria-label="Your fit">
      {/* The card's result stays up while the breakdown loads. */}
      {(headline || loading || error) && (
        <section className={`jd-card jd-fit fit-card jd-tone-${bandTone(band)}`} data-tour="fit-breakdown">
          <div className="jd-fit-top">
            <h2 className="jd-eyebrow">Your fit score</h2>
            {showScore && band && <span className="jd-band">{band}</span>}
          </div>
          {showScore ? (
            <ScoreMeter score={score} interval={interval} headline={headline} />
          ) : (
            headline && (
              <p className={`fit-headline${headline.length > 32 ? " jd-fit-headline-long" : ""}`}>{headline}</p>
            )
          )}
          {/* The basis names the point score ("Better fit than 76% ..."), so a displayed
              interval hides it too. */}
          {showScore && !interval && breakdown?.basis && <p className="fit-basis">{breakdown.basis}</p>}
          {done && breakdown!.outcome === "GATE_FAIL" && (
            // Compliance section 2: the candidate can correct the facts and recompute.
            <a className="fit-profile-link" href="/app/profile">
              Update your application answers
            </a>
          )}
          {loading && (
            <p className="jd-fit-loading" role="status">
              <span className="spinner" aria-hidden="true" />
              Scoring your fit...
            </p>
          )}
          {error && <p className="match-error-card">{error}</p>}
        </section>
      )}

      {done && (
        <>
          <FitList kind="strengths" items={strengthItems} impacts={impacts && impacts.slice(0, strengthItems.length)} />
          <FitList kind="gaps" items={gapItems} impacts={impacts && impacts.slice(strengthItems.length)} />
          <ImproveList items={breakdown!.to_improve ?? []} />
          <NotesCard notes={breakdown!.notes ?? []} />
        </>
      )}
    </aside>
  );
}
