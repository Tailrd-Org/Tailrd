# Job detail: the description column as it was before

Date: 2026-12-09. Approved in conversation (approach A).

## Intent

The job detail redesign (10653bfa) shipped a new header, facts strip and fit column, and
the owner likes those. They do not like the middle column: each line with a label
("Location: Remote") became a two-column specification row with a guessed icon, and the
rest became bullets between the rows. They asked for that column to look as it did before
the redesign (736fd7bd), with the icons the page uses now.

## Goals

- One Overview card in the middle column, holding the whole description, as before.
- Each section has a heading with today's icon for it (`sectionIcon`, the same mapping as
  now), then a plain bullet list of its lines. A labelled line stays whole as one bullet.
- A subsection gets a small bold heading and its own bullets.
- The old type and spacing: section headings 1.05rem in regular weight, bullets 0.875rem
  with line height 1.5 in #374151, raw text 0.9rem with line height 1.7.
- Loading, raw text and "No description available" show inside the Overview card, as
  before.

## Non-goals

- The header, the facts strip and the fit column stay as shipped.
- How a posting is parsed into sections (client parse or cached server parse) is
  unchanged.

## Anti-goals

- No two-column label and value rows.
- No per-line icons guessed from a line's words.

## Constraints

- The page body is grey now, so the Overview card is a white card like the fit cards,
  with the current card header (icon and title).
- The fit display rules (D-52, D-54, D-55) are not touched.

## Approaches

- **A, chosen: icons on the section headings only.** This is the old layout exactly, with
  today's icon set in place of the old Phosphor icons.
- **B: labelled lines keep their icon in place of the bullet.** Rejected. The line icons
  are guessed from the label's words, and some miss: on a real posting "Employment Type"
  got a sparkle and "Project" a cube.

## Left to the builder

- The heading icon's size, about 20px, and how it lines up with the title.
- Removing what only the rows used: `splitLead`, `rowIcon` and its rules, the row and
  checklist markup, their CSS and tests, and any icon that only `rowIcon` picked.
