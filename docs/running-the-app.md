# Running the app: start and stop

Run these commands from the repo root, `GTM-Launch-Studio/`, in Git Bash or PowerShell.

## Start everything

```powershell
powershell -File scripts/dev.ps1
```

This migrates the database, seeds the demo users, and opens three windows: `gtm-api`, `gtm-worker` and `gtm-web`. When it finishes, open:

- Web: http://localhost:5173
- API health: http://127.0.0.1:8000/api/health
- API docs: http://localhost:5173/api/docs

To use a different catalog folder:

```powershell
powershell -File scripts/dev.ps1 -Catalog fixtures/demo/catalog
```

## Set up the demo team launch

With the stack running (the script has already seeded the demo users), from `backend/`:

```bash
uv run gtm seed demo-launch           # three launches, six solutions, a team and three tiers
uv run gtm seed demo-launch --draft   # the same, and queue the drafts for the three solutions that have a tier
```

It is safe to run again. `--draft` only queues jobs: the worker window writes them, with `MockLLM` unless you have set `GTM_LLM_PROVIDER`. Then sign in as Priya (PMM, the importer), Peyton (Enablement) or Val (a viewer) and open a launch from the home page. The demo users are Avery (administrator), Priya (PMM), Peyton (Enablement) and Val (viewer); a database seeded before ADR-0012 had one user per role of the old 14-role catalog, and `gtm seed dev-users` deactivates the ones the file no longer lists (that is part of what `scripts/dev.ps1` runs, so they stop appearing on the login page).

Two things to know when you play the story's second half. `--draft` queues one job set per solution that has a tier, so on the real catalog it is about 22 jobs (the launch-wide cap of 25 applies to "Draft missing assets", not to the seed). And after you import `fixtures/demo/aha/aha_launch_v2.xlsx`, running the seed again imports v1 over it: a row matches its solution by Aha! Solution ID, so DEMO-103A goes back to DEMO-103 and the solution that moved goes back to its launch.

To see what a change in Aha! does, open launch `R1.2099`, select **Import from Aha!** and choose `fixtures/demo/aha/aha_launch_v2.xlsx`: tick **Move to this launch** for Bulk edit, and read the result on the launch's Imports tab. The demo launches are named `R1.2099`, `R2.2099` and `Demo pilot 2099` so that they never match a real launch, and the seed stops with a message, before it writes anything, when a launch it would use is not its own (Priya isn't its owner, or it holds other solutions). The seed and the API must use the same catalog folder, and the real catalog has different asset types and approvers than the demo one.

## Stop everything

```powershell
powershell -File scripts/dev.ps1 -Stop
```

This stops the three windows and anything still listening on ports 8000 or 5173.

## Start or stop one part by hand

Use these in separate terminals, from the folders shown.

| Part | Start | Stop |
| --- | --- | --- |
| API (port 8000) | `cd backend` then `uv run uvicorn gtm_studio.api.app:create_app --factory --reload --port 8000` | Ctrl+C in its terminal |
| Worker | `cd backend` then `uv run gtm worker` | Ctrl+C in its terminal |
| Web (port 5173) | `cd frontend` then `npm run dev` | Ctrl+C in its terminal |

If the script says a port is busy, run `powershell -File scripts/dev.ps1 -Stop` first.
