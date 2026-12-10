import { useState, useEffect, useRef } from "react";
import CompanyLogo from "./CompanyLogo";
import { careerFamilyLabel, experienceLevelLabel } from "../lib/jobFilterOptions";
import { displayLocation } from "../lib/jobLocation";
import {
  checkListingLive,
  handleApplyLinkClick,
  isListingClosed,
  listingStatusFromLiveCheck,
  postedAgo,
  sourceLabel,
} from "../lib/jobListing";
import api from "../auth/api";
import { useApplyTracking } from "../context/ApplyTracking";
import DescriptionSection, { SectionCard, hasContent, type DescriptionSectionData } from "./job-detail/DescriptionSection";
import FitPanel, { type MatchBreakdown } from "./job-detail/FitPanel";
import { DuoIcon, LineIcon, type DuoName } from "./job-detail/icons";
import "./job-detail/job-detail.css";

interface Job {
  id: number;
  title: string;
  company: string;
  location: string;
  url: string;
  description: string;
  // The engine's result on the card: a number only when match_outcome is SCORED.
  match_score: number;
  match_band?: string | null;
  match_outcome?: string | null;
  match_label: string;
  experience_score: number;
  skill_score: number;
  industry_score: number;
  applicant_count: number | null;
  source_platform: string;
  ats_type?: string;
  scraped_at: string;
  salary_range: string;
  status: string;
  listing_status?: string | null;
  company_logo?: string;
  company_domain?: string;
  company_url?: string;
  work_type?: string;
  role_category?: string;
  career_family?: string | null;
  country?: string;
  experience_level?: string;
  posted_date?: string | null;
  locations_json?: { city?: string; region?: string; region_name?: string; country?: string }[] | null;
}

interface StructuredDescription {
  sections: DescriptionSectionData[];
}

/** What the page needs to update the job's card after a breakdown (Jobs.tsx). */
export interface FitChange {
  match_outcome: string;
  match_band: string | null;
  match_score: number;
}

function formatWorkType(wt: string): string {
  if (wt === "remote") return "Remote";
  if (wt === "hybrid") return "Hybrid";
  if (wt === "onsite") return "On-site";
  return wt;
}

function formatCountry(c: string): string {
  if (c === "US") return "USA";
  if (c === "CA") return "Canada";
  return c;
}

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** The place, with its country when the place does not already name it ("San Francisco, CA, USA"). */
function withCountry(place: string, country?: string | null): string {
  const code = (country || "").trim();
  if (!code) return place;
  const upper = /^[a-z]{2}$/i.test(code) ? code.toUpperCase() : code;
  const name = formatCountry(upper);
  if (!place) return name;
  const lower = place.toLowerCase();
  const names = [name, upper, upper === "US" ? "United States" : ""].filter(Boolean);
  const named = names.some((n) => new RegExp(`(^|[^a-z])${escapeRegExp(n.toLowerCase())}($|[^a-z])`).test(lower));
  return named ? place : `${place}, ${name}`;
}

/** The salary text, unless the row holds an unparsed JSON blob there. */
function payLabel(salary: string | null | undefined): string {
  const text = (salary || "").trim();
  return text && !text.startsWith("{") ? text : "";
}

/** The description card's title. */
const OVERVIEW = "Overview";

/**
 * Whether a section is titled like the card it sits in. A posting that opens with intro lines
 * parses into an "Overview" section first, which right under the card's own Overview title
 * would read as the same heading twice.
 */
function repeatsCardTitle(section: DescriptionSectionData): boolean {
  return typeof section.title === "string" && section.title.trim().toLowerCase() === OVERVIEW.toLowerCase();
}

interface Fact {
  key: string;
  icon: DuoName;
  label: string;
  value: string;
  title?: string;
}

interface Props {
  job: Job;
  onClose?: () => void;
  /** Called when the click-time live check changes the listing's status. */
  onListingStatusChange?: (jobId: number, listingStatus: string) => void;
  /** Called with the engine's result once the breakdown answers, so the card can match it. */
  onFitChange?: (jobId: number, fit: FitChange) => void;
}

/**
 * Fast client-side parser that structures job descriptions into sections
 * using regex/heuristics. No AI call needed, instant results.
 */
function parseDescriptionClientSide(rawDesc: string): StructuredDescription | null {
  // Clean HTML tags and decode entities
  let text = rawDesc
    .replace(/<br\s*\/?>/gi, "\n")
    .replace(/<\/?(p|div|li|ul|ol|h[1-6])[^>]*>/gi, "\n")
    .replace(/<[^>]+>/g, "")
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&nbsp;/g, " ")
    .replace(/\r\n/g, "\n")
    .replace(/\r/g, "\n");

  // Section header patterns
  const sectionPatterns = [
    { regex: /(?:^|\n)\s*(?:key\s+)?responsibilities?\s*[:\-]?\s*\n/i, title: "Responsibilities", icon: "clipboard-list" },
    { regex: /(?:^|\n)\s*(?:what you(?:'ll| will) do|your role|the role|about the role|job duties|duties)\s*[:\-]?\s*\n/i, title: "Responsibilities", icon: "clipboard-list" },
    { regex: /(?:^|\n)\s*(?:requirements?|qualifications?|what we(?:'re| are) looking for|who you are|must have|minimum qualifications?)\s*[:\-]?\s*\n/i, title: "Qualifications", icon: "graduation-cap" },
    { regex: /(?:^|\n)\s*(?:required skills?|required experience|basic qualifications?)\s*[:\-]?\s*\n/i, title: "Required Qualifications", icon: "graduation-cap" },
    { regex: /(?:^|\n)\s*(?:preferred|nice to have|bonus|preferred qualifications?|desired)\s*[:\-]?\s*\n/i, title: "Preferred Qualifications", icon: "star" },
    { regex: /(?:^|\n)\s*(?:benefits?|perks?|what we offer|compensation|why join us|why work here)\s*[:\-]?\s*\n/i, title: "Benefits", icon: "gift" },
    { regex: /(?:^|\n)\s*(?:about (?:us|the (?:company|team))|who we are|company overview)\s*[:\-]?\s*\n/i, title: "About the Company", icon: "building" },
    { regex: /(?:^|\n)\s*(?:tech(?:nology)? stack|technologies|tools)\s*[:\-]?\s*\n/i, title: "Tech Stack", icon: "code" },
  ];

  // Find all section boundaries
  const sections: { title: string; icon: string; start: number; end?: number }[] = [];

  for (const pattern of sectionPatterns) {
    const match = text.match(pattern.regex);
    if (match && match.index !== undefined) {
      const start = match.index + match[0].length;
      // Avoid duplicate section titles
      if (!sections.find(s => s.title === pattern.title && Math.abs(s.start - start) < 50)) {
        sections.push({ title: pattern.title, icon: pattern.icon, start });
      }
    }
  }

  // If we found fewer than 2 sections, try a simpler bullet-point based approach
  if (sections.length < 2) {
    // Try to split by bullet points into a single "Description" section
    const bullets = text.split("\n")
      .map(l => l.replace(/^[\s•\-\*·▪►●○◦‣⁃]+/, "").trim())
      .filter(l => l.length > 10 && l.length < 300);

    if (bullets.length >= 3) {
      return {
        sections: [{ title: "Job Description", icon: "list", items: bullets.slice(0, 20) }],
      };
    }
    return null; // Can't parse, show raw
  }

  // Sort sections by position
  sections.sort((a, b) => a.start - b.start);

  // Set end boundaries
  for (let i = 0; i < sections.length; i++) {
    sections[i].end = i < sections.length - 1 ? sections[i + 1].start : text.length;
  }

  // Extract items from each section
  const result: DescriptionSectionData[] = [];
  for (const section of sections) {
    const sectionText = text.slice(section.start, section.end);
    const items = sectionText.split("\n")
      .map(l => l.replace(/^[\s•\-\*·▪►●○◦‣⁃\d.)+]+/, "").trim())
      .filter(l => l.length > 5 && l.length < 500);

    if (items.length > 0) {
      result.push({ title: section.title, icon: section.icon, items: items.slice(0, 15) });
    }
  }

  if (result.length === 0) return null;

  // Also add intro text (before first section) if meaningful
  const introEnd = sections[0].start;
  if (introEnd > 50) {
    const introText = text.slice(0, introEnd).trim();
    const introLines = introText.split("\n").map(l => l.trim()).filter(l => l.length > 10);
    if (introLines.length > 0 && introLines.length <= 5) {
      result.unshift({ title: "Overview", icon: "info-circle", items: introLines });
    }
  }

  return { sections: result };
}

export default function JobDetailView({ job, onClose, onListingStatusChange, onFitChange }: Props) {
  const [breakdown, setBreakdown] = useState<MatchBreakdown | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [applyUrl, setApplyUrl] = useState(job.url);
  const [description, setDescription] = useState(job.description || "");
  const [companyLogo, setCompanyLogo] = useState(job.company_logo || "");
  const [fetchingDetails, setFetchingDetails] = useState(false);
  const [structured, setStructured] = useState<StructuredDescription | null>(null);
  // listing_status from the click-time live check; null until it answers.
  const [liveStatus, setLiveStatus] = useState<string | null>(null);
  const { registerApplyClick } = useApplyTracking();
  // The job on screen. The parent reuses this panel across jobs, so a request
  // started for an earlier job must not write its answer onto this one.
  const activeJobIdRef = useRef(job.id);
  activeJobIdRef.current = job.id;

  useEffect(() => {
    let cancelled = false;

    setApplyUrl(job.url);
    setDescription(job.description || "");
    setCompanyLogo(job.company_logo || "");
    setBreakdown(null);
    setError("");
    setStructured(null);
    // A previous job's fetch or analysis may still be running; its spinner
    // is not this job's.
    setFetchingDetails(false);
    setLoading(false);

    if (job.description && job.description.length > 50) {
      const parsed = parseDescriptionClientSide(job.description);
      if (parsed) setStructured(parsed);
    }

    async function fetchStructured(effectiveDescription: string) {
      if (effectiveDescription.length <= 50) return;
      try {
        const { data } = await api.post(`/jobs/${job.id}/structure-description`);
        if (cancelled) return;
        if (data && Array.isArray(data.sections) && data.sections.length > 0) {
          setStructured(data);
        }
      } catch {
        // keep the instant client-side parse
      }
    }

    (async () => {
      // Details first: fetch-details backfills an empty description, and the
      // engine reads the posting from it. Asked before, an empty posting
      // would always read "We couldn't score this".
      const fetchedDescription = await fetchJobDetails();
      if (cancelled) return;

      const effectiveDescription = fetchedDescription || job.description || "";
      if (effectiveDescription.length > 50) {
        const parsed = parseDescriptionClientSide(effectiveDescription);
        if (parsed) setStructured(parsed);
      }

      // Upgrade to the cached server-side structured parse (Responsibilities /
      // Required / Preferred) once it's available. Layout only: no skill list is
      // shown, so the engine's breakdown is the only match signal here (I-4).
      fetchStructured(effectiveDescription);

      // The breakdown is deterministic and free now (no AI), so every open
      // asks for it: the card only carries the band and the number.
      triggerAnalysis();
    })();

    return () => {
      cancelled = true;
    };
  }, [job.id]);

  // Click-time liveness: re-verify the listing against its source in the
  // background (once per job per session). Apply stays usable while it runs
  // (a click waits briefly for the answer, see onApplyClick); a dead answer
  // switches the panel to the closed state.
  useEffect(() => {
    let cancelled = false;
    setLiveStatus(null);
    const knownStatus = job.listing_status || "active";
    checkListingLive(job.id).then((result) => {
      if (!result) return;
      const status = listingStatusFromLiveCheck(result);
      if (!cancelled) setLiveStatus(status);
      if (status !== knownStatus) onListingStatusChange?.(job.id, status);
    });
    return () => {
      cancelled = true;
    };
  }, [job.id]);

  useEffect(() => {
    if (description && description.length > 50 && !structured) {
      const parsed = parseDescriptionClientSide(description);
      if (parsed) setStructured(parsed);
    }
  }, [description]);

  // Always asked, even with a long local description: it may be a placeholder that
  // fetch-details replaces, and the breakdown must score the real posting. The
  // backend answers at once when it already has a good description. The spinner
  // only replaces the text when there is none to show yet.
  async function fetchJobDetails(): Promise<string> {
    const local = job.description && job.description.length > 50 ? job.description : "";
    const requestedId = job.id;
    const stillOnScreen = () => activeJobIdRef.current === requestedId;
    if (!local) setFetchingDetails(true);
    try {
      const { data } = await api.post(`/jobs/${requestedId}/fetch-details`);
      // The fetch found the posting closed (404, error landing, closed
      // notice): the backend already marked it removed, so show it closed.
      // The feed hears about it even when another job is on screen now.
      if (data.dead) {
        const status = data.listing_status || "removed";
        onListingStatusChange?.(requestedId, status);
        if (stillOnScreen()) setLiveStatus(status);
      }
      if (!stillOnScreen()) return "";
      if (data?.apply_url) setApplyUrl(data.apply_url);
      if (data?.description && data.description !== local) setDescription(data.description);
      if (data?.company_logo) setCompanyLogo(data.company_logo);
      return data?.description || local;
    } catch {
      // Keep original URL if fetch fails
    } finally {
      if (stillOnScreen()) setFetchingDetails(false);
    }
    return local;
  }

  async function triggerAnalysis() {
    const requestedId = job.id;
    const stillOnScreen = () => activeJobIdRef.current === requestedId;
    setLoading(true);
    setError("");
    try {
      const { data } = await api.post<MatchBreakdown>(`/ai/match-breakdown/${requestedId}`);
      if (data && typeof data.outcome === "string") {
        // The breakdown banks this result, so the card takes it even if the
        // user has moved on to another job.
        onFitChange?.(requestedId, {
          match_outcome: data.outcome,
          match_band: data.band ?? null,
          match_score: data.outcome === "SCORED" ? data.display_score ?? 0 : 0,
        });
        if (stillOnScreen()) setBreakdown(data);
      }
    } catch (err: unknown) {
      if (!stillOnScreen()) return;
      const status = (err as { response?: { status?: number } })?.response?.status;
      if (status === 503) {
        // Nothing for the user to connect or configure; it is on our side.
        setError("Match scoring is temporarily unavailable. Please try again later.");
      } else if (status === 400) {
        setError("Upload a résumé to see how you fit this job.");
      } else if (status) {
        setError("We couldn't load your fit for this job. Please try again later.");
      } else {
        setError("Failed to connect to the server.");
      }
    } finally {
      if (stillOnScreen()) setLoading(false);
    }
  }

  // Apply while the live check is still out waits briefly for it, so a dead
  // listing closes here instead of opening its dead link.
  function onApplyClick(event: Parameters<typeof handleApplyLinkClick>[0]) {
    const requestedId = job.id;
    const url = applyUrl;
    handleApplyLinkClick(event, requestedId, url, {
      onOpened: () => registerApplyClick({ id: requestedId, title: job.title, company: job.company, url }),
      onClosed: (status) => {
        if (activeJobIdRef.current === requestedId) setLiveStatus(status);
      },
    });
  }

  const closed = isListingClosed(liveStatus ?? job.listing_status);
  const source = sourceLabel(job);
  const posted = postedAgo(job.posted_date || job.scraped_at);
  const postedText = posted ? `Posted ${/^(Just now|Today)$/.test(posted) ? posted.toLowerCase() : posted}` : "";
  const applicants = job.applicant_count != null && job.applicant_count > 0 ? job.applicant_count : null;
  const levelLabel = job.experience_level ? experienceLevelLabel(job.experience_level) || job.experience_level : "";
  // The career family once scraper v2 has tagged the row, else the old job function.
  const familyLabel = careerFamilyLabel(job.career_family) || job.role_category || "";
  const pay = payLabel(job.salary_range);
  const multiLocation = (job.locations_json?.length ?? 0) > 1;
  const place = displayLocation(job) || job.location || "";
  const facts: Fact[] = [];
  const locationText = multiLocation ? place : withCountry(place, job.country);
  if (locationText) {
    facts.push({ key: "location", icon: "pin", label: "Location", value: locationText, title: multiLocation ? job.location : undefined });
  }
  if (job.work_type) facts.push({ key: "work", icon: "building", label: "Work mode", value: formatWorkType(job.work_type) });
  if (levelLabel) facts.push({ key: "level", icon: "briefcase", label: "Level", value: levelLabel });
  if (pay) facts.push({ key: "pay", icon: "banknote", label: "Pay", value: pay });
  const sections = structured ? structured.sections.filter(hasContent) : [];

  const viewOriginalLabel = (
    <>
      View original post <LineIcon name="external" size={16} />
    </>
  );

  return (
    <div className="job-detail-view">
      <header className="jd-header">
        <div className="jd-header-inner">
          {onClose && (
            <div className="jd-topbar">
              <button type="button" className="jd-back" onClick={onClose}>
                <LineIcon name="back" size={16} /> Back to jobs
              </button>
              <button type="button" className="jd-close" onClick={onClose} aria-label="Close detail panel">
                <LineIcon name="close" size={18} />
              </button>
            </div>
          )}

          <div className="jd-hero">
            <div className="jd-identity">
              <CompanyLogo
                company={job.company}
                company_logo={companyLogo || job.company_logo}
                company_domain={job.company_domain}
                company_url={job.company_url}
                size={64}
                className="jd-logo"
              />
              <div className="jd-identity-text">
                <p className="jd-meta">
                  <span className="job-detail-company">{job.company}</span>
                  {postedText && (
                    <>
                      <span aria-hidden="true">·</span>
                      <span className="job-detail-posted">{postedText}</span>
                    </>
                  )}
                  {job.source_platform && (
                    <>
                      <span aria-hidden="true">·</span>
                      <span>
                        via <span className="jd-source">{source.label}</span>
                      </span>
                    </>
                  )}
                  {applicants !== null && (
                    <>
                      <span aria-hidden="true">·</span>
                      <span className="job-detail-applicants">{applicants}+ applicants</span>
                    </>
                  )}
                </p>

                <h1 className="job-detail-title">{job.title}</h1>

                {closed && (
                  <p className="listing-closed-badge" role="status">
                    <LineIcon name="prohibit" size={14} strokeWidth={2.2} /> No longer accepting applications
                  </p>
                )}

                {(levelLabel || familyLabel || pay) && (
                  <div className="jd-pills">
                    {levelLabel && <span className="jd-pill jd-pill-level">{levelLabel}</span>}
                    {familyLabel && <span className="jd-pill">{familyLabel}</span>}
                    {pay && <span className="jd-pill jd-pill-pay">{pay}</span>}
                  </div>
                )}
              </div>
            </div>

            <div className="jd-actions">
              {closed ? (
                // A closed listing's link is dead (or lands on a careers home
                // page): keep the actions in place but never navigate.
                <>
                  <button type="button" className="jd-btn jd-btn-primary btn-apply-detail" disabled>
                    <LineIcon name="send" size={18} /> Apply with Tailrd
                  </button>
                  <button type="button" className="jd-btn jd-btn-secondary" disabled>
                    {viewOriginalLabel}
                  </button>
                </>
              ) : (
                <>
                  <a
                    href={applyUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="jd-btn jd-btn-primary btn-apply-detail"
                    onClick={onApplyClick}
                  >
                    <LineIcon name="send" size={18} /> Apply with Tailrd
                  </a>
                  <a
                    href={applyUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="jd-btn jd-btn-secondary"
                    onClick={onApplyClick}
                  >
                    {viewOriginalLabel}
                  </a>
                </>
              )}
            </div>
          </div>

          {facts.length > 0 && (
            <dl className="jd-facts">
              {facts.map((fact) => (
                <div key={fact.key} className="jd-fact" title={fact.title}>
                  <dt className="jd-fact-label">
                    <DuoIcon name={fact.icon} size={20} /> {fact.label}
                  </dt>
                  <dd className="jd-fact-value">{fact.value}</dd>
                </div>
              ))}
            </dl>
          )}
        </div>
      </header>

      <div className="jd-body">
        <div className="jd-main job-detail-main">
          {/* The posting as it read before the redesign: one Overview card, each section a
              heading over plain bullets (spec 2026-12-09-job-detail-description-as-before). */}
          <SectionCard icon="info" title={OVERVIEW}>
            {fetchingDetails ? (
              <div className="description-loading" role="status">
                <span className="spinner" aria-hidden="true" />
                <span>Loading job details...</span>
              </div>
            ) : sections.length > 0 ? (
              <div className="structured-description">
                {sections.map((section, i) => (
                  <DescriptionSection
                    key={`${section.title}-${i}`}
                    section={section}
                    heading={i > 0 || !repeatsCardTitle(section)}
                  />
                ))}
              </div>
            ) : description ? (
              <div className="description-content" dangerouslySetInnerHTML={{ __html: description.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&').replace(/&quot;/g, '"').replace(/<[^>]+>/g, '\n').replace(/\n{3,}/g, '\n\n') }} />
            ) : (
              <div className="description-empty">
                <DuoIcon name="document" size={36} className="description-empty-icon" />
                <p className="description-empty-title">No description available</p>
                <p className="description-empty-subtitle">
                  {closed
                    ? "This posting has closed, so its full text is no longer available."
                    : "We couldn't pull this posting's text automatically. The original post has the full details."}
                </p>
                {!closed && (
                  <a
                    href={applyUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="jd-btn jd-btn-secondary"
                    onClick={onApplyClick}
                  >
                    {viewOriginalLabel}
                  </a>
                )}
              </div>
            )}
          </SectionCard>
        </div>

        <FitPanel job={job} breakdown={breakdown} loading={loading} error={error} />
      </div>
    </div>
  );
}
