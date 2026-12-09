# S40d: Cap concurrent PDF prints

Status: done (2026-12-09)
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
- **Decisions (the user, 2026-12-09):** cap 2 (`GTM_PDF_MAX_CONCURRENT`), wait 5 s (`GTM_PDF_WAIT_SECONDS`), the viewer fetches a PDF first and shows "Could not download PDF. Try again." (PDF only; other formats stay plain links), and **hosted PDFs run in the API process, capped**. A separate PDF worker stays out of scope: revisit it only if PDF demand grows.
- **Deviations:**
  - The gate is process state (`render/pdf.py` `_gate`), set by the API's lifespan, not passed down through `RenderInput`. Renderers are `RenderInput -> Rendered` functions with no settings, and the module's defaults equal the settings' (a test checks), so anything that prints before start-up is still capped. Tests put it back with an autouse fixture.
  - `subprocess.run(capture_output=True)` became `Popen` with no pipes plus `kill_tree`. Edge's output was never read, and a pipe inherited by Edge's children is what made a timeout wait for the grandchildren on Windows. This is what makes "the Edge process of a timed-out print is gone" true; a test that removes `/T` from `taskkill` fails.
  - `Retry-After` is the wait rounded up (at least 1), not an estimate of a print's length.
- **Pack:** each PDF in `formats=all` takes the same gate, and a busy answer leaves that PDF out and lists it in the manifest (`not_rendered`), so the rest of the pack is still made. Not changed: a pack may wait up to the wait for every PDF while the server is busy.
- **Follow-ups:**
  - The POSIX branch of `kill_tree` (`start_new_session` and `os.killpg`) is written but untested on this Windows machine. The cap is per API process, so several processes multiply it (README says so).
  - A client that disconnects does not stop the print or the wait: the handler's thread cannot be cancelled. The cap and the 60 s limit bound the harm.
  - Nothing measures a pack's total time or caps its PDFs per request.
  - A request that waits for a place holds one of the server's request threads (AnyIO's default is 40) for up to the wait, so a burst of PDF requests can still tie up threads for about 5 s each. It is bounded; lower the wait if it matters.
  - `run_print` kills the tree only while Edge is still running. Children left behind by an Edge that exited on its own are not touched, on purpose: its PID may belong to another process by then, and `taskkill /F /T` on it would kill that one. (The reviewer suggested killing on the failure path too.)
- **Review:** `code-reviewer` gave PASS WITH NITS, no blocking items. Fixed: the formatter-wrapped `start_new_session` comment.
