"""Read and validate the input files: campaign.json, reports.csv and uploaded teams.csv."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from app.completeness import Team, parse_offset, to_local

TEAM_COLUMNS = ["team_id", "team_name", "health_facility", "assigned_from", "assigned_to"]
REPORT_COLUMNS = ["report_id", "team_id", "submitted_at", "households_visited", "children_vaccinated"]


class UploadError(Exception):
    """The uploaded team list is invalid. `errors` lists every problem found."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


@dataclass
class Campaign:
    campaign_id: str
    name: str
    timezone: str
    utc_offset: str
    start_date: date
    end_date: date


@dataclass
class LoadedReports:
    rows: list[dict] = field(default_factory=list)      # ready to insert
    issues: list[dict] = field(default_factory=list)    # problems found while loading


def load_campaign(path: Path) -> Campaign:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    campaign = Campaign(
        campaign_id=str(data["campaign_id"]), name=str(data["name"]), timezone=str(data["timezone"]),
        utc_offset=str(data["utc_offset"]), start_date=date.fromisoformat(data["start_date"]),
        end_date=date.fromisoformat(data["end_date"]))
    parse_offset(campaign.utc_offset)  # fail fast on a bad offset
    if campaign.end_date < campaign.start_date:
        raise ValueError("campaign.json: end_date is before start_date")
    return campaign


def _int_or_none(value: str) -> int | None:
    value = (value or "").strip()
    return int(value) if value else None


def load_reports(path: Path, campaign: Campaign) -> LoadedReports:
    """Parse reports.csv. Bad rows are skipped and recorded as issues, never silently dropped."""
    tz = parse_offset(campaign.utc_offset)
    out = LoadedReports()
    seen_ids: set[str] = set()
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [c for c in REPORT_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"reports.csv is missing columns: {', '.join(missing)}")
        for line, row in enumerate(reader, start=2):
            report_id = (row["report_id"] or "").strip()
            team_id = (row["team_id"] or "").strip().upper()
            if not report_id or not team_id:
                out.issues.append({"kind": "invalid_row", "ref": f"line {line}",
                                   "message": "Missing report_id or team_id; row skipped."})
                continue
            if report_id in seen_ids:
                out.issues.append({"kind": "duplicate_report_id", "ref": report_id,
                                   "message": "report_id appears more than once; first row kept."})
                continue
            try:
                local, had_offset = to_local(row["submitted_at"] or "", tz)
            except ValueError:
                out.issues.append({"kind": "bad_timestamp", "ref": report_id,
                                   "message": f"Cannot read submitted_at '{row['submitted_at']}'; row skipped."})
                continue
            try:
                households = _int_or_none(row["households_visited"])
                children = _int_or_none(row["children_vaccinated"])
            except ValueError:
                households = children = None
                out.issues.append({"kind": "bad_number", "ref": report_id,
                                   "message": "Non-numeric household/children value; kept as blank. "
                                              "The report still counts as a submission."})
            if ((households is not None and households < 0) or
                    (children is not None and children < 0)):
                out.issues.append({"kind": "negative_activity_count", "ref": report_id,
                                   "message": "A household/children count is negative; review the value. "
                                              "The report still counts as a submission."})
            if not had_offset:
                out.issues.append({"kind": "no_timezone", "ref": report_id,
                                   "message": "Timestamp has no UTC offset; assumed campaign local time."})
            raw = (row["submitted_at"] or "").strip()
            if had_offset:
                source_dt = datetime.fromisoformat(raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw)
                if source_dt.utcoffset() != tz.utcoffset(None):
                    out.issues.append({"kind": "mixed_timestamp_offset", "ref": report_id,
                                       "message": f"Source offset {source_dt.strftime('%z')} differs from "
                                                  f"campaign offset {campaign.utc_offset}; converted to "
                                                  f"{local:%Y-%m-%d %H:%M} campaign time."})
            if had_offset and raw[:10] != local.date().isoformat():
                out.issues.append({"kind": "date_changed_by_timezone", "ref": report_id,
                                   "message": f"{team_id}: '{raw}' is {local:%Y-%m-%d %H:%M} campaign time, "
                                              f"so it counts for {local.date()}."})
            if local.hour * 60 + local.minute <= 60 or local.hour * 60 + local.minute >= 23 * 60:
                out.issues.append({"kind": "near_midnight", "ref": report_id,
                                   "message": f"{team_id} reported at {local:%Y-%m-%d %H:%M} campaign time; "
                                              "counted on that local calendar date."})
            seen_ids.add(report_id)
            if households is not None and children is not None and children > households:
                out.issues.append({"kind": "children_exceed_households", "ref": report_id,
                                   "message": f"{children} children exceeds {households} households; "
                                              "review only, the report still counts as a submission."})
            out.rows.append({
                "report_id": report_id, "team_id": team_id, "submitted_at": raw,
                "local_date": local.date().isoformat(), "local_time": local.strftime("%H:%M"),
                "households_visited": households, "children_vaccinated": children})
    return out


def parse_team_upload(content: bytes, campaign: Campaign) -> tuple[list[Team], list[str]]:
    """Validate an uploaded team list. Returns (teams, warnings) or raises UploadError.

    The whole file is rejected if any row is invalid, so a bad upload never half-applies.
    """
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise UploadError(["File is not UTF-8 text. Please upload the CSV file."])
    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in TEAM_COLUMNS if c not in headers]
    if missing:
        raise UploadError([f"Missing column(s): {', '.join(missing)}. Expected: {', '.join(TEAM_COLUMNS)}"])
    reader.fieldnames = headers

    errors: list[str] = []
    warnings: list[str] = []
    teams: list[Team] = []
    seen: set[str] = set()
    for line, row in enumerate(reader, start=2):
        row = {k: (v or "").strip() for k, v in row.items() if k}
        if not any(row.values()):
            continue  # blank line
        team_id = row["team_id"].upper()
        row_invalid = False
        if not team_id:
            errors.append(f"Line {line}: team_id is empty.")
            row_invalid = True
        elif team_id in seen:
            errors.append(f"Line {line}: team_id {team_id} appears more than once.")
            row_invalid = True
        else:
            seen.add(team_id)
        try:
            assigned_from = date.fromisoformat(row["assigned_from"])
        except ValueError:
            errors.append(f"Line {line}: assigned_from '{row['assigned_from']}' is not a YYYY-MM-DD date.")
            assigned_from = None
            row_invalid = True
        assigned_to = None
        if row["assigned_to"]:
            try:
                assigned_to = date.fromisoformat(row["assigned_to"])
            except ValueError:
                errors.append(f"Line {line}: assigned_to '{row['assigned_to']}' is not a YYYY-MM-DD date.")
                row_invalid = True
            if assigned_to is not None and assigned_from is not None and assigned_to < assigned_from:
                errors.append(f"Line {line}: {team_id} assigned_to is before assigned_from.")
                row_invalid = True
        if row_invalid:
            continue
        if assigned_from > campaign.end_date or (assigned_to and assigned_to < campaign.start_date):
            warnings.append(f"{team_id}: assignment is entirely outside the campaign dates.")
        teams.append(Team(team_id, row["team_name"], row["health_facility"], assigned_from, assigned_to))

    if errors:
        raise UploadError(errors)
    if not teams:
        raise UploadError(["The file contains no teams."])
    return teams, warnings
