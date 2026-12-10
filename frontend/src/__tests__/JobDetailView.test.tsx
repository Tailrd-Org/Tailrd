import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import JobDetailView from "../components/JobDetailView";
import type { ReactElement } from "react";
import { ApplyTrackingProvider } from "../context/ApplyTracking";

const apiPost = vi.fn();
const apiGet = vi.fn();
vi.mock("../auth/api", () => ({
  default: {
    post: (...args: unknown[]) => apiPost(...args),
    get: (...args: unknown[]) => apiGet(...args),
  },
}));

function renderWithProviders(ui: ReactElement) {
  return render(<ApplyTrackingProvider>{ui}</ApplyTrackingProvider>);
}

const STRUCT = {
  sections: [
    { title: "Responsibilities", icon: "clipboard-list", items: ["Build planning models"] },
    {
      title: "Qualifications",
      icon: "graduation-cap",
      subsections: [
        { title: "Required", items: ["3-5 years of experience"] },
        { title: "Preferred", items: ["Project management experience"] },
      ],
    },
  ],
  skills: ["Python", "Hyperion Planning"],
  experience_years: "3-5",
  education: "",
};

/** The structure call answers with these sections; fetch-details with the job's own text. */
function answerStructure(sections: unknown[]) {
  apiPost.mockImplementation((url: string) => {
    if (url.endsWith("/structure-description")) return Promise.resolve({ data: { sections } });
    if (url.endsWith("/fetch-details")) return Promise.resolve({ data: { description: mockJob.description } });
    return Promise.resolve({ data: {} });
  });
}

const texts = (nodes: Iterable<Element>) => Array.from(nodes, (node) => node.textContent?.trim());

const mockJob = {
  id: 1,
  title: "Senior Software Engineer",
  company: "TechCorp",
  location: "San Francisco, CA",
  url: "https://example.com/job/1",
  description:
    "We are looking for an engineer to build planning models and support EPM applications for finance teams.",
  match_score: 85,
  match_band: "Strong match",
  match_outcome: "SCORED",
  match_label: "Strong match",
  experience_score: 90,
  skill_score: 80,
  industry_score: 85,
  applicant_count: 42,
  source_platform: "linkedin",
  scraped_at: new Date(Date.now() - 3600000).toISOString(),
  salary_range: "$150k-$200k",
  status: "new",
};

describe("JobDetailView", () => {
  beforeEach(() => {
    apiPost.mockReset();
    apiGet.mockReset();
    apiPost.mockImplementation((url: string) => {
      if (url.endsWith("/structure-description")) return Promise.resolve({ data: STRUCT });
      if (url.endsWith("/fetch-details")) {
        return Promise.resolve({ data: { description: mockJob.description } });
      }
      return Promise.resolve({ data: {} });
    });
    apiGet.mockResolvedValue({ data: [] });
  });

  it("renders job header with match score", () => {
    renderWithProviders(<JobDetailView job={mockJob} />);
    expect(screen.getByText("Senior Software Engineer")).toBeInTheDocument();
    expect(screen.getByText("TechCorp")).toBeInTheDocument();
    expect(screen.getByText("San Francisco, CA")).toBeInTheDocument();
    // The card's band shows until the breakdown answers; never its number (D-54) or "85%".
    expect(screen.getByText("Strong match")).toBeInTheDocument();
    expect(screen.queryByText(/85/)).toBeNull();
  });

  it("upgrades to the server-side structured sections", async () => {
    renderWithProviders(<JobDetailView job={mockJob} />);
    await waitFor(() => {
      expect(screen.getByText("Responsibilities")).toBeInTheDocument();
    });
    expect(screen.getByText("Build planning models")).toBeInTheDocument();
    expect(screen.getByText("Required")).toBeInTheDocument();
    expect(screen.getByText("Preferred")).toBeInTheDocument();
    expect(screen.getByText("3-5 years of experience")).toBeInTheDocument();
  });

  // No AI in match signals (final review I-4): a skill list (here from a row cached under
  // the old LLM prompt) is never shown, and nothing marks what the résumé "covers". The
  // engine's breakdown is the detail page's only match signal.
  it("shows no skill chips and no resume coverage marks", async () => {
    renderWithProviders(<JobDetailView job={mockJob} />);
    await waitFor(() => {
      expect(screen.getByText("Responsibilities")).toBeInTheDocument();
    });
    expect(screen.queryByText("Python")).toBeNull();
    expect(screen.queryByText("Hyperion Planning")).toBeNull();
    expect(screen.queryByText(/your resume already covers/i)).toBeNull();
    expect(document.querySelector(".skill-tag, .qual-tags-block")).toBeNull();
    expect(apiGet.mock.calls.some(([url]) => String(url).startsWith("/resumes"))).toBe(false);
  });

  // Every open asks /ai/match-breakdown. The old copy told users to "Connect
  // Gemini or Ollama" on a 503, which no user can do.
  it("says match scoring is temporarily unavailable on a 503", async () => {
    apiPost.mockImplementation((url: string) => {
      if (url.includes("/ai/match-breakdown/")) {
        return Promise.reject({ response: { status: 503 } });
      }
      if (url.endsWith("/structure-description")) return Promise.resolve({ data: STRUCT });
      return Promise.resolve({ data: {} });
    });
    renderWithProviders(<JobDetailView job={{ ...mockJob, id: 5, match_score: 0 }} />);

    expect(
      await screen.findByText("Match scoring is temporarily unavailable. Please try again later.")
    ).toBeInTheDocument();
    expect(screen.queryByText(/gemini|ollama/i)).toBeNull();
  });

  it("shows a View original post CTA when no description could be fetched", async () => {
    apiPost.mockImplementation((url: string) => {
      if (url.endsWith("/fetch-details")) return Promise.resolve({ data: { description: "" } });
      return Promise.resolve({ data: { sections: [], skills: [] } });
    });
    const emptyJob = { ...mockJob, id: 3, description: "" };
    renderWithProviders(<JobDetailView job={emptyJob} />);
    await waitFor(() => {
      expect(screen.getByText("No description available")).toBeInTheDocument();
    });
    // Header action + the empty-state CTA both link out.
    expect(screen.getAllByText("View original post").length).toBeGreaterThanOrEqual(2);
  });

  it("uses the locations_json display when present", () => {
    const multiJob = {
      ...mockJob,
      id: 4,
      location: "Ottawa,Ontario,Canada; Kraków,Kraków,Poland; Łódź,Łódź,Poland",
      locations_json: [
        { city: "Ottawa", region: "ON", region_name: "Ontario", country: "Canada" },
        { city: "Kraków", region: "", region_name: "", country: "Poland" },
        { city: "Łódź", region: "", region_name: "", country: "Poland" },
      ],
    };
    renderWithProviders(<JobDetailView job={multiJob} />);
    expect(screen.getByText(/Ottawa, ON, Canada · \+2 more/)).toBeInTheDocument();
  });

  it("Back to jobs and the close button both close the panel", () => {
    const onClose = vi.fn();
    renderWithProviders(<JobDetailView job={mockJob} onClose={onClose} />);
    fireEvent.click(screen.getByRole("button", { name: "Back to jobs" }));
    fireEvent.click(screen.getByRole("button", { name: "Close detail panel" }));
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it("names the country after a place that doesn't already", () => {
    const { container, unmount } = renderWithProviders(<JobDetailView job={{ ...mockJob, country: "US" }} />);
    const location = () => container.querySelector(".jd-fact .jd-fact-value")?.textContent;
    expect(location()).toBe("San Francisco, CA, USA");
    unmount();
    const toronto = { ...mockJob, id: 7, location: "Toronto, ON, Canada", country: "CA" };
    const second = renderWithProviders(<JobDetailView job={toronto} />);
    expect(second.container.querySelector(".jd-fact .jd-fact-value")?.textContent).toBe("Toronto, ON, Canada");
  });

  it("shows the key facts and the level, family and pay pills", () => {
    const { container } = renderWithProviders(
      <JobDetailView
        job={{ ...mockJob, work_type: "onsite", experience_level: "internship", career_family: null, role_category: "Engineering" }}
      />,
    );
    const facts = Array.from(container.querySelectorAll(".jd-fact")).map((el) => [
      el.querySelector(".jd-fact-label")?.textContent?.trim(),
      el.querySelector(".jd-fact-value")?.textContent,
    ]);
    expect(facts).toEqual([
      ["Location", "San Francisco, CA"],
      ["Work mode", "On-site"],
      ["Level", "Internship"],
      ["Pay", "$150k-$200k"],
    ]);
    const pills = Array.from(container.querySelectorAll(".jd-pill")).map((el) => el.textContent);
    expect(pills).toEqual(["Internship", "Engineering", "$150k-$200k"]);
  });

  // The description column reads as it did before the redesign (spec 2026-12-09): one
  // Overview card, each section an icon and a heading over plain bullets, a labelled line
  // kept whole, and no label and value rows.
  it("every section sits in one Overview card: its icon, its heading, its lines as bullets", async () => {
    answerStructure([
      {
        title: "What you'll work on",
        icon: "clipboard-list",
        items: [
          "Authentication & cloud data sync: Build and secure user accounts and meal logs.",
          "AI vision & API pipelines: Keep the food recognition pipeline reliable.",
          "Ship features every week",
        ],
      },
      STRUCT.sections[1],
    ]);
    const { container } = renderWithProviders(<JobDetailView job={mockJob} />);
    await screen.findByText("Ship features every week");

    const cards = container.querySelectorAll(".jd-main > .jd-card");
    expect(cards).toHaveLength(1);
    expect(cards[0].querySelector(".detail-section-title")?.textContent).toBe("Overview");

    const headings = container.querySelectorAll(".desc-section-title");
    expect(texts(headings)).toEqual(["What you'll work on", "Qualifications"]);
    expect(Array.from(headings).every((heading) => heading.querySelector("svg"))).toBe(true);

    const [work, qualifications] = Array.from(container.querySelectorAll(".desc-section"));
    expect(texts(work.querySelectorAll(":scope > .desc-section-list > li"))).toEqual([
      "Authentication & cloud data sync: Build and secure user accounts and meal logs.",
      "AI vision & API pipelines: Keep the food recognition pipeline reliable.",
      "Ship features every week",
    ]);
    expect(texts(container.querySelectorAll(".desc-subsection-title"))).toEqual(["Required", "Preferred"]);
    // Qualifications holds only subsections: no empty list above them.
    expect(qualifications.querySelector(":scope > .desc-section-list")).toBeNull();
    expect(container.querySelector(".jd-row, .jd-checklist, .jd-prose")).toBeNull();
  });

  // A posting that opens with intro lines parses into an "Overview" section first. Right
  // under the card's own Overview title it is bullets with no second Overview heading.
  it("an Overview section first in the card is bullets with no second Overview heading", async () => {
    answerStructure([{ title: "Overview", icon: "info-circle", items: ["We are an early AI startup."] }, STRUCT.sections[0]]);
    const { container } = renderWithProviders(<JobDetailView job={mockJob} />);
    await screen.findByText("We are an early AI startup.");
    expect(texts(container.querySelectorAll(".desc-section-list li"))).toEqual([
      "We are an early AI startup.",
      "Build planning models",
    ]);
    expect(texts(container.querySelectorAll(".desc-section-title"))).toEqual(["Responsibilities"]);
    expect(screen.getAllByText("Overview")).toHaveLength(1);
  });

  it("an Overview section further down keeps its heading", async () => {
    answerStructure([STRUCT.sections[0], { title: "Overview", icon: "info-circle", items: ["We are an early AI startup."] }]);
    const { container } = renderWithProviders(<JobDetailView job={mockJob} />);
    await screen.findByText("We are an early AI startup.");
    expect(texts(container.querySelectorAll(".desc-section-title"))).toEqual(["Responsibilities", "Overview"]);
  });

  it("an untitled section is headed Details and empty sections show nothing", async () => {
    answerStructure([
      { title: "", icon: "list", items: ["Line one"] },
      { title: "Benefits", icon: "gift", items: [] },
      { title: "Perks", icon: "gift", subsections: [{ title: "", items: [] }] },
    ]);
    const { container } = renderWithProviders(<JobDetailView job={mockJob} />);
    await screen.findByText("Line one");
    expect(texts(container.querySelectorAll(".desc-section-title"))).toEqual(["Details"]);
    expect(screen.queryByText("Benefits")).toBeNull();
    expect(screen.queryByText("Perks")).toBeNull();
  });

  it("while the details load, the spinner sits in the Overview card", async () => {
    apiPost.mockImplementation((url: string) => {
      if (url.endsWith("/fetch-details")) return new Promise(() => {});
      return Promise.resolve({ data: {} });
    });
    const { container } = renderWithProviders(<JobDetailView job={{ ...mockJob, id: 9, description: "" }} />);
    await waitFor(() => expect(apiPost).toHaveBeenCalledWith("/jobs/9/fetch-details"));
    const card = container.querySelector(".jd-main > .jd-card");
    expect(card?.querySelector(".detail-section-title")?.textContent).toBe("Overview");
    expect(card?.textContent).toContain("Loading job details...");
  });
});
