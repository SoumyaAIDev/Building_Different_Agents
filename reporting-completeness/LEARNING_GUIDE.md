# Learn the Reporting Completeness project

This guide follows the app from input to screen. You do not need to understand every Python feature at once. Start with the metric, then follow one request through the files.

## The project in one picture

    campaign.json + reports.csv --startup--> FastAPI --> SQLite
                                                ^
    team CSV uploaded by user --> validation ---+
                                                |
    Streamlit page --HTTP requests--------------+
          |
          +--> displays daily completeness, team details, and data issues

There are two programs in the same Docker container:

- **FastAPI** on port 8000 reads data, runs the project rules, and talks to SQLite.
- **Streamlit** on port 8501 shows the browser page and calls the API. It does not calculate completeness or connect directly to SQLite.

## Start with the business rule

Open [backend/app/completeness.py](backend/app/completeness.py). This is the best first code file because it has no web or database details.

For one date:

    completeness = number of assigned teams that reported / number of assigned teams

For example, on 2 March the sample roster assigns 23 teams and 20 reported. The result is 20 divided by 23, or about 87.0%.

Main functions in this file:

| Function | Parameters | What it does |
| --- | --- | --- |
| parse_offset | A string like +01:00 | Makes a Python timezone value. |
| to_local | Timestamp text and campaign timezone | Converts the timestamp to campaign time and says whether it had an offset. |
| is_assigned | One Team object and one date | Returns True if the team is assigned that day. |
| day_summary | Date, all assignment periods, all reports | Returns counts, percentage, missing IDs, and reporters not assigned. |
| team_view | Date, teams, reports | Returns each team's status and why a report was excluded. |
| data_issues | Teams, reports, campaign start and end | Returns a list of inconsistency messages. |

day_summary uses sets of team IDs. That is why two reports from one team still count as one reporting team.

## What the class names mean

Data classes are small named containers for related values. They make it clearer what each function expects.

- **Campaign** in loaders.py: one campaign's ID, name, timezone, offset, and date range. load_campaign(path) reads JSON and returns a Campaign object.
- **Team** in completeness.py: team ID, name, facility, start date, optional end date, and optional removal date.
- **Report** in completeness.py: report ID, team ID, local date/time, and the activity counts.
- **LoadedReports** in loaders.py: two lists returned by the report loader: valid rows and issue messages.
- **UploadError** in loaders.py: a custom error for an invalid team CSV. It keeps every validation message in self.errors so the API can return them.
- **Database** in db.py: an object that knows the SQLite file path and has methods to save/read the campaign, reports, teams, and upload history.

### The screenshot's UploadError class

    class UploadError(Exception):
        def __init__(self, errors: list[str]):
            super().__init__("; ".join(errors))
            self.errors = errors

- class UploadError(Exception) defines a new kind of error. It is also a regular Python Exception, so code can raise and catch it.
- __init__ runs when code creates UploadError([...]).
- self means “this particular error object.”
- errors is an input parameter: a list of messages passed in by the caller.
- list[str] is a type hint saying that the list should contain strings.
- super().__init__(...) initializes Python's regular exception message.
- self.errors = errors stores the original list on this error object. The API handler reads exc.errors to return the messages to the page.

## Reading function signatures

    def example(path: Path, limit: int = 10) -> list[str]:

- path and limit are parameters, which are named inputs to a function.
- path: Path and limit: int are type hints describing the expected kinds of values.
- = 10 is a default. The caller may omit limit, and Python uses 10.
- -> list[str] describes the expected return value.
- None means “no value.” A value with type date | None can be a date or no date.

Type hints help people and editor tools. Python does not automatically validate every type hint at runtime.

## Trace A: uploading the team CSV

    streamlit_app.py: file picker and Upload button
      -> api("POST", "/teams/upload", files=...)
      -> main.py: upload_teams(file)
      -> loaders.py: parse_team_upload(content, campaign)
      -> returns Team objects and warnings, or raises UploadError
      -> db.py: Database.apply_team_upload(teams, today, filename)
      -> main.py returns JSON counts
      -> Streamlit shows the result and reruns the page

1. st.file_uploader in streamlit_app.py lets the browser user choose a CSV. The uploaded variable is a file or None.
2. uploaded.getvalue() gives the file bytes.
3. api("POST", ...) sends the bytes to FastAPI. POST means the request submits or changes data.
4. FastAPI matches /api/teams/upload to the @app.post decorator above upload_teams in main.py.
5. upload_teams reads the bytes and calls parse_team_upload. If valid, it passes the Team objects to Database.apply_team_upload.
6. If validation fails, the API returns status 422 and the errors. It does not call the database update.
7. If valid, SQLite saves roster changes. The API returns counts of added, updated, and removed teams.
8. Streamlit shows the result and reruns the page to fetch fresh data.

TEAM_COLUMNS and REPORT_COLUMNS in loaders.py list the exact CSV headings expected. The team upload checks TEAM_COLUMNS; startup report loading checks REPORT_COLUMNS.

## Trace B: where the dashboard numbers come from

    Streamlit page loads
      -> GET /api/completeness
      -> main.py: completeness()
      -> Database.teams() and Database.reports()
      -> completeness.py: campaign_days(...) and day_summary(...)
      -> FastAPI returns JSON
      -> streamlit_app.py builds the chart and table

completeness() in main.py loops over every campaign date. For each date, it calls day_summary(day, teams, reports). The result is a Python dictionary, which FastAPI turns into JSON.

The JSON is the bridge between backend and frontend. It contains fields such as date, assigned, reporting, completeness, and missing. In streamlit_app.py, expressions like day["date"] read these fields.

The chart uses the completeness values. The table uses the display list, built by looping over the days. If configured is false, the UI deliberately displays dashes and no percentages.

## Trace C: startup and report data

    Docker start.sh
      -> uvicorn app.main:app
      -> main.py: lifespan(app)
      -> startup_load(app)
      -> loaders.py: load_campaign(...) and load_reports(...)
      -> db.py: save_campaign(...) and replace_reports(...)

- campaign.json describes the campaign and timezone.
- reports.csv contains the sample submissions. These reports are reloaded when the API starts.
- teams.csv is an example roster, but it is not automatically used as the denominator. The user uploads it in the page to configure the team list.

## What “database” means here

SQLite is a database stored in one file, not a separate server. Database in db.py opens that file using Python's built-in sqlite3 module.

| SQLite table | What is saved | Main code that writes/reads it |
| --- | --- | --- |
| campaign | Campaign metadata | startup_load and Database.save_campaign |
| reports | Report IDs, team IDs, timestamps converted to campaign time, activity counts | Database.replace_reports and Database.reports |
| teams | Latest roster snapshot for each team | Database.apply_team_upload |
| team_assignment_history | Earlier and current assignment periods | Database.apply_team_upload and Database.teams |
| uploads | Accepted upload history and added/updated/removed counts | apply_team_upload, is_configured, and last_upload |
| load_issues | Data-quality issues found while loading reports | replace_reports and load_issues |

The dashboard hides percentages until is_configured sees at least one accepted roster upload in uploads.

In Database.connect(), a with block opens a connection. If it finishes normally, the context manager commits. If an error occurs, it rolls back. Then it closes the connection.

In Docker, the database path is /var/lib/app/app.db, stored in a named volume. The data folder is mounted read-only at /data, so the app reads those input files without editing them.

## File map

- [README.md](README.md): start commands, URLs, tests, and data instructions.
- [backend/app/completeness.py](backend/app/completeness.py): metric rules and Team/Report classes.
- [backend/app/loaders.py](backend/app/loaders.py): JSON/CSV reading, report loading, upload validation, and Campaign/UploadError classes.
- [backend/app/db.py](backend/app/db.py): SQLite schema and Database methods.
- [backend/app/main.py](backend/app/main.py): startup and API routes connecting the other backend parts.
- [backend/app/streamlit_app.py](backend/app/streamlit_app.py): page that sends HTTP calls and displays API responses.
- [backend/tests/test_completeness.py](backend/tests/test_completeness.py): small tests calling the business rules directly.
- [backend/tests/test_upload_validation.py](backend/tests/test_upload_validation.py): CSV validation tests.
- [backend/tests/test_api.py](backend/tests/test_api.py): API tests using sample data and a temporary database.
- [backend/tests/conftest.py](backend/tests/conftest.py): builds the temporary test setup.
- [backend/start.sh](backend/start.sh): starts FastAPI, waits until it is ready, then starts Streamlit.
- [docker-compose.yml](docker-compose.yml): ports, data mount, database volume, and environment values.

## A gentle reading order

1. Read the metric above and look at one row in data/teams.csv and data/reports.csv.
2. Read completeness.py and test_completeness.py together. When you see a function, find a test that calls it.
3. Read parse_team_upload in loaders.py, then test_upload_validation.py.
4. Trace upload_teams in main.py to Database.apply_team_upload in db.py.
5. Trace completeness in main.py into day_summary, then follow the returned JSON in streamlit_app.py.
6. Read db.py after you understand those calls. It is the storage layer.

Search the project for any function name to find its definition and uses. For example, search for parse_team_upload to see where it is defined, where the API calls it, and which tests exercise it.

The yellow terminal message in your screenshot about use_container_width was a Streamlit deprecation warning, not an API or database error. The table calls now use width="stretch".
