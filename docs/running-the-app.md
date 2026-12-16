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
