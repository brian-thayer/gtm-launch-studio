# S40d: Cap concurrent PDF prints

Status: todo
Milestone: Hosting readiness (added 2026-12-07, from S40's follow-ups)
Depends on: S40
Human in the loop: **yes**. The user picks the cap and decides where PDFs should run when hosted.
Size budget: about 150–300 changed lines, one session.

## Goal
Printing a PDF can never hold more than a set number of server threads and Edge processes at once, and a busy server answers "try again" instead of piling up.

## Why it matters
Each PDF holds a worker thread and a headless Edge for up to 60 seconds. A few people downloading PDFs at once would starve every other request.

## Read first
- `backend/src/gtm_studio/render/pdf.py` (`html_to_pdf`, `find_edge`, the 60 s timeout)
- `backend/src/gtm_studio/api/routes/drafts.py` and `api/errors.py` (`UnavailableError` maps to 503)
- `backend/src/gtm_studio/settings.py` and the README's backend configuration table

## Create / modify
- A bounded semaphore (setting `GTM_PDF_MAX_CONCURRENT`, default 2) around `html_to_pdf`. When it stays full past a short wait (`GTM_PDF_WAIT_SECONDS`, default 5), raise `UnavailableError("PDF printing is busy, try again in a moment")`. The 503 carries a `Retry-After` header.
- The wait must not hold the database session open. Release the session before printing, or print before opening it.
- Document both settings in the README's configuration table.
- Frontend: the download link is a plain `<a download>`, so a 503 shows the browser's failed download. Decide whether the viewer fetches first and shows "Could not download PDF. Try again." (`couldNot`, `docs/ux-content-rules.md`).

## Acceptance criteria
- [ ] With the cap at 1 and one print blocked, a second request gets 503 with `Retry-After` inside the wait time.
- [ ] The cap is released when a print fails, times out or the request is cancelled (a test for each).
- [ ] The Edge process of a timed-out print is gone afterwards.
- [ ] The settings are in the README table, with tests for their defaults.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
cd ../frontend && npm run test && npm run lint && npm run typecheck
```

## Out of scope
- A separate PDF worker or queue (a job table and polling). Any PDF engine other than Edge.

## Notes
<Filled in by the implementer.>
