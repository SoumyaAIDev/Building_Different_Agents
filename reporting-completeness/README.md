# Reporting Completeness Dashboard

A small dashboard for checking how many assigned field teams submitted at least one report each campaign day. It uses **FastAPI**, **SQLite**, and a **Streamlit** browser interface. Python owns the calculation; the interface reads results through the API.

## Run with Docker (recommended)

Requirements: Docker Desktop (Windows/macOS) or Docker Engine with the Docker Compose plugin. Start Docker first. From the repository root, run:

```powershell
docker compose up --build
```

Open the dashboard at [http://localhost:8501](http://localhost:8501). The API is at [http://localhost:8000](http://localhost:8000), with interactive documentation at [http://localhost:8000/docs](http://localhost:8000/docs).

The first start builds the image and may take a few minutes. Leave the terminal open to see logs. Stop the app with **Ctrl+C**. To stop it later from another terminal:

```powershell
docker compose down
```

To run the unit and API tests in the same image:

```powershell
docker compose run --rm app pytest
```

To clear the saved SQLite team roster and upload history (this deletes local app state), run:

```powershell
docker compose down --volumes
```

Then use `docker compose up --build` again. The source files under `data/` are mounted read-only and are not deleted by that command.

## Use the dashboard

1. On the first run, the page warns that the denominator is not configured. No percentages are shown yet.
2. Upload a CSV containing the full assignment roster. Required columns:

   ```csv
   team_id,team_name,health_facility,assigned_from,assigned_to
   T001,Team One,Facility A,2026-03-02,
   ```

   Use dates in `YYYY-MM-DD` format. `assigned_to` is inclusive; leave it blank for the campaign end. A rejected file is not partly applied, and all row validation errors are returned.
3. Review daily reporting, then choose a date to see reported and missing teams. Reports outside assignment dates remain visible with an explanation and do not count.
4. Open **Data quality issues** to see source timestamp offsets, near-midnight reports, duplicates, unknown teams, activity-count review signals, and other source inconsistencies.

An example team roster is in `data/teams.csv`. Upload it in the dashboard to see the sample metrics. The application intentionally does not load it as the configured denominator automatically.

## Run locally without Docker

Python 3.12 is recommended. Run these commands from the repository root in PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt
```

Start the API in one terminal:

```powershell
Set-Location backend
..\.venv\Scripts\Activate.ps1
$env:DATA_DIR = (Resolve-Path ..\data).Path
$env:DB_PATH = (Join-Path (Resolve-Path .).Path 'var\app.db')
# Optional: use a fixed campaign-local date for a repeatable demo.
# $env:APP_TODAY = '2026-03-06'
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Start the Streamlit UI in a second terminal, from the repository root:

```powershell
.\.venv\Scripts\Activate.ps1
$env:API_URL = 'http://127.0.0.1:8000/api'
python -m streamlit run backend\app\streamlit_app.py --server.port 8501
```

Open [http://localhost:8501](http://localhost:8501). Set `DATA_DIR` and `DB_PATH` in the API terminal before starting it if you did not run the setup block there.

## Tests

Run from the backend directory with the virtual environment active:

```powershell
Set-Location backend
python -m pytest
```

The tests use temporary SQLite databases and the real sample campaign and report files. They do not require an API key or network access.

Run the separate standard-library sample-data audit from the repository root with:

```powershell
python audit_sample_data.py
```

## Configuration and data

| Setting | Default in Docker | Purpose |
| --- | --- | --- |
| `DATA_DIR` | `/data` | Read-only directory containing `campaign.json` and `reports.csv` |
| `DB_PATH` | `/var/lib/app/app.db` | SQLite file for uploaded roster and upload history |
| `APP_TODAY` | campaign-local current date | Optional `YYYY-MM-DD` override for repeatable demos |
| `API_URL` | `http://127.0.0.1:8000/api` | API address used by Streamlit |

To set the demo date in PowerShell before `docker compose up`, use `$env:APP_TODAY='2026-03-06'`. To use a different date, replace the value. Remove it with `Remove-Item Env:APP_TODAY` when finished. Compose passes the optional variable into the app.

At startup the API reloads campaign metadata and reports from `data/`; team assignments and their upload history stay in the named SQLite volume. Re-uploading a roster removes omitted teams and applies assignment-window edits from the configured today date, so earlier days do not change. Removed assignment history is retained; a returning team starts a new interval on the later of the upload date or its uploaded `assigned_from` date.

## Metric

For a campaign-local calendar date:

```text
completeness = distinct assigned teams with one or more reports that date
               / teams assigned that date
```

Timestamps are converted using the fixed `utc_offset` in `data/campaign.json`. A team is counted once per day. Missing teams remain in the denominator. Unknown or unassigned reports are kept and shown but excluded. No percentage is produced before a roster upload or when no teams are assigned on a date. Full audit findings and decisions are in [spec.md](spec.md); implementation notes are in [plan.md](plan.md).

## Project layout

```text
backend/app/completeness.py   Pure metric and assignment rules
backend/app/loaders.py        Campaign, report, and upload CSV loading/validation
backend/app/db.py             SQLite storage
backend/app/main.py           FastAPI endpoints and startup data loading
backend/app/streamlit_app.py   Streamlit dashboard
backend/tests/                Unit and API tests
data/                         Sample campaign and read-only report/roster CSVs
spec.md                       Requirements, sample-data audit, decisions, and questions
plan.md                       Data model, milestones, and test strategy
ai-log.md                     AI collaboration record
docker-compose.yml             One-command local startup
```
