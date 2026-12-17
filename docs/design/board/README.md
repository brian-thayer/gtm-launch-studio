# Launch board layout mockups (S46c)

Three static mockups of the launch board, built to fix the horizontal scrolling the user reported at checkpoint L2. Nothing here is the application: no code under `frontend/` or `backend/` changed, and nothing on these pages saves.

**The pick (2026-12-17): option A, the compact matrix, with option B's two summary cards above each launch.** [a-compact-matrix.html](a-compact-matrix.html) is the layout S46d builds (`docs/plan/steps/S46d-board-layout-build.md`). B and C stay here as the record of what was weighed.

**Start with [index.html](index.html)**, in a browser window 1280 px wide. It has the measurement of today's board, the three options side by side and what they share.

| File | What it is |
|---|---|
| [index.html](index.html) | Measurement, comparison, shared changes, assumptions |
| [a-compact-matrix.html](a-compact-matrix.html) | A. The same grid, one icon cell per asset |
| [b-review-queue.html](b-review-queue.html) | B. A list of the work by what to do, plus an overview |
| [c-solution-rows.html](c-solution-rows.html) | C. One row per solution with a strip per approver role |
| [board.css](board.css) | The shared styles. Colours are the live theme's |

Each option page draws two launches: the demo launch `R1.2099` (3 solutions, every status at least once) and a launch of 76 solutions (8 T1, 22 T2 and 46 T3, which is an assumption: the real launch has set only one tier so far). Names and statuses in the large launch are invented and seeded, so every option shows the same cells. Below the two launches each page says how it measures up, how it works with a keyboard and a screen reader, and what changes from today.

**Reading the mockups**
- The signed-in person is Priya, who holds the Product Marketing (PMM) role.
- The fonts fall back to the system's when Montserrat and Roboto are not installed, so text widths differ a little from the app's.
- The hover and focus card in option A shows on any cell; it is pinned open on one cell of the demo launch.
- "Show assets" (C) and the tier group headings (A, C) open and close.

**The pages were generated** from one data set by a throwaway script (not committed), so the three options never disagree about a cell. They are plain HTML now: edit them by hand if a detail needs to change.

**Checked on 2026-12-17** in headless Microsoft Edge at 1280 and 1920 px: no page scrolls sideways, no control lacks an accessible name, no ID repeats, every table has a name, and the toggles and the focus card work. No automated accessibility checker is installed, so contrast and screen-reader wording were reasoned through and not machine-tested.
