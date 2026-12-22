# Reporting Completeness Dashboard

A beginner-friendly dashboard that shows how many assigned field teams submit reports each campaign day.

The app uses:

- **FastAPI** for the API and backend logic.
- **SQLite** for uploaded team assignments and upload history.
- **Streamlit** for the browser dashboard.
- **Docker Compose** to start the API and dashboard together.

If you are learning the code, start with [LEARNING_GUIDE.md](LEARNING_GUIDE.md). It explains the function calls, class names, parameters, database tables, and how the dashboard gets its output.

## Step-by-step: start the project

### 1. Install and start Docker

Install Docker Desktop for Windows, then open it and wait until it says Docker is running. Keep Docker Desktop open while using this project.

### 2. Open the project folder in PowerShell

If you extracted the project to the location below, run:

    cd D:\AI_projects\reporting-completeness

If you extracted it somewhere else, change the path to that folder. Make sure this folder contains docker-compose.yml.

### 3. Start the app

Run:

    docker compose up --build

The first run builds the app image and may take a few minutes. Keep this PowerShell window open. The command continues running while the app is on.

### 4. Open the dashboard

Open this address in your browser:

[http://localhost:8501](http://localhost:8501)

Use **http**, not **https**. The dashboard runs on your own computer.

Other addresses:

- [http://localhost:8000](http://localhost:8000) — redirects to the dashboard.
- [http://localhost:8000/docs](http://localhost:8000/docs) — interactive FastAPI endpoint reference.

### 5. Upload the sample team list

On a fresh run, the dashboard says the denominator is not configured. This is expected: the app does not use teams.csv automatically.

1. In the dashboard, find **Configure team assignments**.
2. Choose the CSV file at D:\AI_projects\reporting-completeness\data\teams.csv (adjust the path if you extracted the project elsewhere).
3. Click **Validate and upload**.
4. The dashboard should show the daily reporting numbers and team details.
5. Open **Data quality issues** to see findings from the supplied sample data.

The yellow notice about placeholder campaign details is also expected for the sample. It means campaign.json contains demonstration metadata. Replace that file with your real campaign information before using the app for a real programme.

### 6. Stop the app

Go back to the PowerShell window where the app is running and press **Ctrl+C**.

To stop the Compose project from a PowerShell window in the project folder, run:

    docker compose down

The uploaded roster is saved in a Docker volume, so it remains after stopping and starting the app again.

## How startup works

These are the main steps that happen after docker compose up --build:

1. docker-compose.yml tells Docker to build and start the app container.
2. backend/Dockerfile installs the Python packages and sets the container command.
3. backend/start.sh starts FastAPI with Uvicorn.
4. FastAPI loads backend/app/main.py. Its lifespan startup calls startup_load().
5. startup_load() reads data/campaign.json and data/reports.csv using functions in loaders.py, then saves them to SQLite.
6. start.sh waits for the API health endpoint, then starts Streamlit.
7. backend/app/streamlit_app.py calls the API and draws the dashboard.

The important point: **main.py starts the API backend; streamlit_app.py starts the browser UI.** The start.sh script brings them up in the right order.

## How the completeness number is calculated

    completeness = distinct assigned teams with one or more reports that day
                   / teams assigned that day

Dates are converted using the campaign's fixed utc_offset. Each assigned team counts once per day even if it sends multiple reports. Missing teams stay in the denominator. Reports from unknown or unassigned teams remain visible but do not count. No percentage is shown before a roster upload or on a day with zero assigned teams.

The supplied sample shows 20 reporting teams out of 23 assigned teams on 2 March, which is about 87.0%.

## Run the tests

With the project running or stopped, open another PowerShell window in the project folder and run:

    docker compose run --build --rm app pytest

The tests use temporary SQLite databases and the sample campaign/report files. They do not need an OpenAI key or internet access.

To run the separate sample-data audit:

    python audit_sample_data.py

## Reset the saved team upload

Only do this if you want to erase the saved team roster and upload history. From the project folder, run:

    docker compose down --volumes

The sample files in data/ are not deleted. Start the app again with docker compose up --build and upload teams.csv again.

## Optional: choose a fixed demo date

APP_TODAY can make the app behave as if today were a chosen campaign date. In PowerShell, set it before starting Docker:

    $env:APP_TODAY = '2026-03-06'
    docker compose up --build

Remove the variable after stopping the app if you do not want to use that date next time:

    Remove-Item Env:APP_TODAY

## Main project files

| File | Purpose |
| --- | --- |
| backend/app/completeness.py | Pure team assignment and completeness rules. |
| backend/app/loaders.py | Reads campaign and report files; validates uploaded team CSVs. |
| backend/app/db.py | Creates and reads/writes SQLite tables. |
| backend/app/main.py | FastAPI app startup and API endpoints. |
| backend/app/streamlit_app.py | Dashboard page; calls the API and displays its responses. |
| backend/start.sh | Starts FastAPI, waits for it, then starts Streamlit. |
| backend/tests/ | Tests for business rules, CSV validation, and API behavior. |
| data/campaign.json | Campaign name, timezone, offset, and date range. |
| data/reports.csv | Sample team reports loaded when the API starts. |
| data/teams.csv | Example roster to upload through the dashboard. |
| spec.md | Requirement decisions and detailed sample-data findings. |
| plan.md | Project data model and test plan. |
| ai-log.md | AI collaboration summary and review limitations. |
| index.html | Separate standalone personal profile card; open it directly in a browser. |
