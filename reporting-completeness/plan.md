# Plan

## Milestones (4-hour budget)

| # | Milestone | Time | Done when |
| --- | --- | --- | --- |
| 1 | Read brief and data; list ambiguities; send questions | 0:30 | spec.md completed |
| 2 | Business rules as pure functions + unit tests | 0:45 | completeness, assignment window, timezone tests pass |
| 3 | Loaders, validation, SQLite, API | 0:45 | API tests on sample data pass |
| 4 | Streamlit UI: day list, team view, upload, issues | 0:45 | full flow works in a browser |
| 5 | Docker, README, final docs, ai-log | 0:45 | `docker compose up` from a clean clone works |
| | Buffer | 0:30 | |

## Data model (SQLite)

| Table | Columns | Notes |
| --- | --- | --- |
| campaign | campaign_id, name, timezone, utc_offset, start_date, end_date | Reloaded at startup |
| reports | report_id (PK), team_id, submitted_at (raw), local_date, local_time, households_visited, children_vaccinated | Reloaded from reports.csv at startup; local_date indexed |
| teams | team_id (PK), team_name, health_facility, current assignment values, removed_on | Current roster values; no team row is deleted |
| team_assignment_history | assignment interval per team, including removed_on | Preserves prior periods; re-add creates a new interval from upload date |
| uploads | id, uploaded_at, filename, team_count, added, removed, updated | "Configured" = at least one upload |
| load_issues | kind, ref, message | Problems found while loading reports |

Completeness is computed on each request from teams and reports (about 200 rows), so it is
always up to date and there is no cache to invalidate. With much more data this would become an
SQL GROUP BY per day.

## API sketch

```
GET  /api/completeness                  days[]: date, assigned, reporting, completeness|null, missing[], not_counted[]
                                         + configured, warning, today, campaign, last_upload
GET  /api/completeness/{date}            teams[]: status reported|missing, counts; not_counted[] with reason
                                         404 outside campaign, 400 bad date, 409 not configured
POST /api/teams/upload  (multipart)      {teams, added, updated, removed, warnings} | 422 {errors[]}
GET  /api/teams                          includes removed_on
GET  /api/data-issues                    {kind, ref, message}[]
```

## Test strategy

- **Unit (business rules):** inclusive assignment window, removal from the removal day only,
  never-reporting team lowers the percentage, duplicates count once, unknown teams excluded, no
  assigned teams gives no percentage, timezone conversion across midnight, no-offset and bad
  timestamps.
- **Upload validation:** BOM, spaces and lowercase IDs accepted; missing column, duplicate ID,
  bad date, reversed dates, empty file and empty ID rejected with clear messages.
- **API end-to-end on the sample data:** warning before upload, day-1 result (20 of 23, missing
  T003, T014, T015: checked by hand), each sample inconsistency, adding and removing teams,
  rejected upload changes nothing, bad dates.
- **Manual:** browser walkthrough of upload → day list → team view → re-upload.

## With one more day

- Ask the programme team the open questions and adjust the rules (grace window, unknown teams).
- Upload history with a diff view and undo; preview an upload before applying it.
- Back-dated removal in the UI ("remove from date X") instead of editing `assigned_to` in Excel.
- Breakdown by health facility, and a trend chart across days.
- Postgres and SQL aggregation if data grows; ingest reports via API instead of CSV.
- Authentication so only Programme Managers can upload.
- Browser tests (Playwright) in CI.


## Review status

- Implemented FastAPI API, SQLite persistence, Streamlit UI, sample-data issue reporting, and CSV roster validation.
- Verified with 26 automated tests under Python 3.10.17 because Python 3.12 is not installed in the review environment.
- Streamlit and FastAPI local processes started, but HTTP smoke checks and Docker Compose could not be completed because this environment blocks local TCP connections and Docker Desktop's Linux engine was not running.


