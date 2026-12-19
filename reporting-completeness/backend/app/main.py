"""FastAPI app: loads the sample data at startup, serves the API and the web UI.

Run locally:  uvicorn app.main:app --reload   (from the backend folder)
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse

from app import completeness as cm
from app.db import Database
from app.loaders import UploadError, load_campaign, load_reports, parse_team_upload

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("completeness")

BASE = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("DATA_DIR", BASE.parent.parent / "data"))
DB_PATH = Path(os.getenv("DB_PATH", BASE.parent / "var" / "app.db"))
MAX_UPLOAD_BYTES = 2 * 1024 * 1024
NOT_CONFIGURED = ("Team assignment list not uploaded: the denominator (teams assigned) is not "
                  "configured, so reporting completeness cannot be calculated.")


def campaign_today(state) -> date:
    """'Today' in campaign local time. APP_TODAY=YYYY-MM-DD overrides it (demos and tests)."""
    override = os.getenv("APP_TODAY")
    if override:
        return date.fromisoformat(override)
    return datetime.now(cm.parse_offset(state.campaign.utc_offset)).date()


def startup_load(app: FastAPI) -> None:
    db = Database(DB_PATH)
    campaign = load_campaign(DATA_DIR / "campaign.json")
    if os.getenv("APP_TODAY"):
        try:
            date.fromisoformat(os.environ["APP_TODAY"])
        except ValueError as exc:
            raise ValueError("APP_TODAY must use YYYY-MM-DD format") from exc
    loaded = load_reports(DATA_DIR / "reports.csv", campaign)
    db.save_campaign(campaign)
    db.replace_reports(loaded.rows, loaded.issues)
    app.state.db, app.state.campaign = db, campaign
    log.info("Loaded campaign %s and %d reports (%d load issues) from %s",
             campaign.campaign_id, len(loaded.rows), len(loaded.issues), DATA_DIR)


@asynccontextmanager
async def lifespan(app: FastAPI):
    startup_load(app)
    yield


app = FastAPI(title="Reporting Completeness", version="1.0.0", lifespan=lifespan)


def _parse_day(value: str) -> date:
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise HTTPException(400, "Date must be YYYY-MM-DD")
    c = app.state.campaign
    if not c.start_date <= day <= c.end_date:
        raise HTTPException(404, f"{day} is outside the campaign ({c.start_date} to {c.end_date})")
    return day


@app.get("/", include_in_schema=False)
def index() -> RedirectResponse:
    """Send browser users to the Streamlit UI; the API stays on this port."""
    return RedirectResponse("http://localhost:8501")


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/completeness")
def completeness() -> dict:
    db, c = app.state.db, app.state.campaign
    configured = db.is_configured()
    teams, reports = db.teams(), db.reports()
    days = []
    for day in cm.campaign_days(c.start_date, c.end_date):
        submitting = len({r.team_id for r in reports if r.local_date == day})
        if configured:
            s = cm.day_summary(day, teams, reports)
            days.append({**s, "missing_count": len(s["missing"]), "submitting_teams": submitting})
        else:  # never a false 100%: no denominator means no percentage
            days.append({"date": day.isoformat(), "assigned": None, "reporting": None,
                         "completeness": None, "missing": [], "not_counted": [],
                         "missing_count": None, "submitting_teams": submitting})
    return {
        "campaign": {"id": c.campaign_id, "name": c.name, "timezone": c.timezone, "utc_offset": c.utc_offset,
                     "start_date": c.start_date.isoformat(), "end_date": c.end_date.isoformat()},
        "today": campaign_today(app.state).isoformat(),
        "configured": configured,
        "warning": None if configured else NOT_CONFIGURED,
        "last_upload": db.last_upload(),
        "days": days,
    }


@app.get("/api/completeness/{day}")
def completeness_day(day: str) -> dict:
    db = app.state.db
    parsed = _parse_day(day)
    if not db.is_configured():
        return JSONResponse(status_code=409, content={"detail": NOT_CONFIGURED, "code": "NOT_CONFIGURED"})
    teams, reports = db.teams(), db.reports()
    return {**cm.day_summary(parsed, teams, reports), **cm.team_view(parsed, teams, reports)}


@app.post("/api/teams/upload")
async def upload_teams(file: UploadFile = File(...)) -> dict:
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File is larger than 2 MB")
    try:
        teams, warnings = parse_team_upload(content, app.state.campaign)
    except UploadError as exc:
        return JSONResponse(status_code=422, content={"detail": "Upload rejected", "errors": exc.errors})
    result = app.state.db.apply_team_upload(teams, campaign_today(app.state), file.filename)
    log.info("Team list uploaded: %s", result)
    return {**result, "warnings": warnings}


@app.get("/api/teams")
def list_teams() -> list[dict]:
    return [{"team_id": t.team_id, "team_name": t.team_name, "health_facility": t.health_facility,
             "assigned_from": t.assigned_from.isoformat(),
             "assigned_to": t.assigned_to.isoformat() if t.assigned_to else None,
             "removed_on": t.removed_on.isoformat() if t.removed_on else None}
            for t in app.state.db.teams()]


@app.get("/api/data-issues")
def issues() -> dict:
    db, c = app.state.db, app.state.campaign
    derived = cm.data_issues(db.teams(), db.reports(), c.start_date, c.end_date)
    all_issues = db.load_issues() + derived
    if "replace" in c.name.lower() or c.campaign_id.upper().startswith("SAMPLE"):
        all_issues.insert(0, {"kind": "placeholder_campaign", "ref": c.campaign_id,
                              "message": "Campaign metadata appears to be the supplied placeholder; "
                                         "replace campaign.json for real programme use."})
    return {"configured": db.is_configured(), "issues": all_issues}
