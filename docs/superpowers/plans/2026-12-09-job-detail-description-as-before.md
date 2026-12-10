# Job detail description as before: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The job detail's middle column shows the posting as it did before the redesign
(one Overview card, an icon and heading per section, plain bullets) with today's icons,
while the header and the fit column stay as shipped.

**Architecture:** `DescriptionSection` renders one section the old way: `.desc-section`
holds `h3.desc-section-title` with a `DuoIcon`, then `ul.desc-section-list`, then each
`.desc-subsection` with its `h4.desc-subsection-title`. `JobDetailView` puts the loading
state, the sections (in `.structured-description`), the raw text or the empty state in one
`SectionCard icon="info" title="Overview"`. `job-detail.css` trades the row, checklist and
prose rules for the old `.desc-*` values, and the code only the rows used goes.

**Tech Stack:** React 18, TypeScript, Vite 5; vitest with jsdom and Testing Library.

**Spec:** `docs/superpowers/specs/2026-12-09-job-detail-description-as-before-design.md`

## Global Constraints

- Header, facts strip and fit column unchanged; the fit display rules (D-52, D-54, D-55)
  untouched; nothing in match-engine.
- Old values, scoped under `.job-detail-view`:
  - `.desc-section`: margin-bottom 1.5rem, 0 on the last one.
  - `.desc-section-title`: 1.05rem, weight 400, `var(--stripe-ink)`, letter-spacing -0.2px,
    flex with align-items center and gap .5rem, margin 0 0 .75rem.
  - `.desc-section-list`: disc, padding-left 1.5rem, margin 0. Its `li`: .875rem, line
    height 1.5, #374151, margin-bottom .5rem.
  - `.desc-subsection`: margin-top .75rem, margin-left .5rem. `.desc-subsection-title`:
    .875rem, 600, #374151, margin 0 0 .5rem.
  - `.description-content`: .9rem, line height 1.7, `var(--text-secondary)`, pre-wrap.
  - `.description-loading`: column, centred, gap .75rem, padding 2rem, `var(--text-muted)`,
    .85rem.
  - `.description-empty`: padding 2.5rem 2rem, `var(--bg-page)`, 1px dashed
    `var(--border)`, radius 12px, centred. Title .95rem 600 `var(--text-secondary)`;
    subtitle .82rem `var(--text-muted)`, max-width 320px, line height 1.5.
- Section heading icon: `DuoIcon` from `sectionIcon(section.icon)`, size 20.
- Branch `feat/job-detail-description-as-before`; commit only when the owner asks.

## Review Focus

1. A section with only subsections (Qualifications: Required, Preferred) shows no empty list.
2. A section with no title is headed "Details".
3. Empty sections from a server parse show no heading.
4. A long unbroken line (a URL) in a bullet wraps at 390px: no sideways scroll.
5. While the details load, the spinner sits inside the Overview card.

---

### Task 1: The description column as before

**Files:**
- Modify: `frontend/src/components/job-detail/DescriptionSection.tsx`
- Modify: `frontend/src/components/JobDetailView.tsx` (the `.jd-main` block, about lines 545-578)
- Modify: `frontend/src/components/job-detail/job-detail.css` ("Posting sections" and
  "Waiting for, or missing" blocks, about lines 368-555, and the 767.98px query)
- Test: `frontend/src/__tests__/JobDetailView.test.tsx`

**Interfaces:**
- Produces: `DescriptionSection({ section }: { section: DescriptionSectionData })` (default
  export, signature unchanged); `SectionCard`, `hasContent` and `DescriptionSectionData`
  unchanged.

- [ ] **Step 1: Replace the two tests at lines 196-242 with four failing tests**
  - `every section sits in one Overview card: its icon, its heading, its lines as bullets`.
    Sections: "What you'll work on" (clipboard-list: the two labelled lines and "Ship
    features every week") and `STRUCT.sections[1]`. Expect:
    - one `.jd-main > .jd-card`, whose `.detail-section-title` reads "Overview";
    - `.desc-section-title` texts `["What you'll work on", "Qualifications"]`, each with an `svg`;
    - the first section's `:scope > .desc-section-list > li` texts are the three lines, whole;
    - `.desc-subsection-title` texts `["Required", "Preferred"]`, and Qualifications has no
      `:scope > .desc-section-list` (Review 1);
    - no `.jd-row, .jd-checklist, .jd-prose`.
  - `an overview section is bullets too, as before`: sections Overview (info-circle, "We
    are an early AI startup.") and `STRUCT.sections[0]`. The `.desc-section-list li` texts
    are `["We are an early AI startup.", "Build planning models"]`.
  - `an untitled section is headed Details and empty sections show nothing`: sections
    `{title: "", icon: "list", items: ["Line one"]}`, `{title: "Benefits", icon: "gift",
    items: []}` and `{title: "Perks", icon: "gift", subsections: [{title: "", items: []}]}`.
    The `.desc-section-title` texts are `["Details"]`; "Benefits" and "Perks" are absent
    (Review 2, 3).
  - `while the details load, the spinner sits in the Overview card`: job `{...mockJob, id:
    9, description: ""}` with fetch-details never answering. The `.jd-main > .jd-card`
    holds "Loading job details..." under the "Overview" title (Review 5).
  - Delete the `splitLead` and `rowIcon` describe blocks and their imports.
- [ ] **Step 2: Run** `npx vitest --run src/__tests__/JobDetailView.test.tsx`. Expected: the
  four new tests FAIL (no `.desc-section-title`; more than one card).
- [ ] **Step 3: `DescriptionSection`** renders `div.desc-section`: `h3.desc-section-title`
  (the icon, then the title, with no space text node between them), `ul.desc-section-list`
  only when there are items, then per subsection `div.desc-subsection` with
  `h4.desc-subsection-title` only when it has a title, and its list. Drop `splitLead`, `Row`,
  `Checklist`, `toBlocks`, `PROSE_ICONS` and `CHECK_ICONS`.
- [ ] **Step 4: `JobDetailView`**: one `SectionCard icon="info" title="Overview"` holds, first
  match wins: `div.description-loading[role=status]` (spinner and "Loading job
  details..."), `div.structured-description` with the sections, `div.description-content`
  (its HTML-stripping expression unchanged), or `div.description-empty` (its icon, copy and
  link unchanged).
- [ ] **Step 5: CSS**: delete `.jd-section-rows`, `.jd-row-icon`, `.jd-prose`, `.jd-checklist`,
  `.jd-check`, `.jd-dot`, `.jd-rows` and `.jd-row*` (with `.jd-section-rows` in the 767.98px
  query). Restyle `.description-content`, `.description-loading` and `.description-empty*`
  and add the `.desc-*` rules, all with the Global Constraints values. The bullets and
  `.description-content` keep `overflow-wrap: anywhere` (Review 4).
- [ ] **Step 6: Run** the six detail test files with `src/lib/fit.test.ts` and
  `src/components/FitBadge.test.tsx`: all pass. `npx tsc --noEmit`: exit 0.
- [ ] **Step 7: Look** in the scratchpad preview at 1440 and 390px: states interval, raw,
  empty, loading-details and a copy of the owner's posting. No sideways scroll at 390.

### Task 2: Remove what only the rows used

**Files:**
- Modify: `frontend/src/components/job-detail/icons.tsx`

- [ ] **Step 1:** Delete `ROW_ICON_RULES`, `rowIcon` and its comment, and the `DUO` entries
  nothing else draws: clock, lock, eye, card, database, gradCap, cube, bulb, people,
  checkBadge, sparkle.
- [ ] **Step 2: Run** `npx tsc --noEmit` (exit 0) and `grep -rn "rowIcon\|splitLead"
  frontend/src` (no matches).
- [ ] **Step 3: Run** the full suite `npx vitest --run` and diff the failing test names
  against main's: no new ones. `npm run build`: exit 0.

Commit when the owner asks; then a `--no-ff` merge into main, as for 10653bfa.
