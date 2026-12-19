"""Business rules for reporting completeness. Pure functions: no database, no web.

    completeness(day) = assigned teams that reported on `day` / teams assigned on `day`

All dates are calendar dates in the campaign's local time.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone


@dataclass(frozen=True)
class Team:
    team_id: str
    team_name: str
    health_facility: str
    assigned_from: date
    assigned_to: date | None = None      # inclusive; None = until campaign end
    removed_on: date | None = None       # set when a re-upload drops the team; exclusive


@dataclass(frozen=True)
class Report:
    report_id: str
    team_id: str
    local_date: date
    local_time: str
    households_visited: int | None
    children_vaccinated: int | None


def parse_offset(utc_offset: str) -> timezone:
    """'+01:00' -> timezone(+1h). The brief says the offset is fixed (no DST)."""
    sign = -1 if utc_offset.startswith("-") else 1
    hours, minutes = utc_offset.lstrip("+-").split(":")
    return timezone(sign * timedelta(hours=int(hours), minutes=int(minutes)))


def to_local(submitted_at: str, tz: timezone) -> tuple[datetime, bool]:
    """Parse an ISO-8601 timestamp and convert it to campaign local time.

    Returns (local_datetime, had_offset). A timestamp without an offset is assumed to be
    campaign local time (had_offset=False, so the caller can flag it).
    Raises ValueError for unparseable values.
    """
    value = submitted_at.strip()
    if value.endswith(("Z", "z")):
        value = value[:-1] + "+00:00"
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=tz), False
    return parsed.astimezone(tz), True


def campaign_days(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def is_assigned(team: Team, day: date) -> bool:
    """A team counts in the denominator on `day` when the day is inside its assignment."""
    if day < team.assigned_from:
        return False
    if team.assigned_to is not None and day > team.assigned_to:
        return False
    if team.removed_on is not None and day >= team.removed_on:
        return False
    return True


def day_summary(day: date, teams: list[Team], reports: list[Report]) -> dict:
    """Completeness for one day. A team counts once, however many reports it sent."""
    assigned = {t.team_id for t in teams if is_assigned(t, day)}
    reporters = {r.team_id for r in reports if r.local_date == day}
    reporting = assigned & reporters
    return {
        "date": day.isoformat(),
        "assigned": len(assigned),
        "reporting": len(reporting),
        # None (not 0 or 100) when nobody is assigned: there is no meaningful percentage.
        "completeness": round(len(reporting) / len(assigned), 4) if assigned else None,
        "missing": sorted(assigned - reporters),
        "not_counted": sorted(reporters - assigned),   # reported, but not assigned that day
    }


def team_view(day: date, teams: list[Team], reports: list[Report]) -> dict:
    """Per-team detail for one day: who reported and who did not."""
    by_team: dict[str, list[Report]] = {}
    for r in reports:
        if r.local_date == day:
            by_team.setdefault(r.team_id, []).append(r)

    rows = []
    for t in sorted(teams, key=lambda x: x.team_id):
        if not is_assigned(t, day):
            continue
        sent = sorted(by_team.get(t.team_id, []), key=lambda r: r.local_time)
        rows.append({
            "team_id": t.team_id, "team_name": t.team_name, "health_facility": t.health_facility,
            "status": "reported" if sent else "missing",
            "report_count": len(sent),
            "first_report_time": sent[0].local_time if sent else None,
            "households_visited": sum(r.households_visited or 0 for r in sent) if sent else None,
            "children_vaccinated": sum(r.children_vaccinated or 0 for r in sent) if sent else None,
        })

    known = {t.team_id: t for t in teams}
    assigned_ids = {row["team_id"] for row in rows}
    not_counted = []
    for team_id, sent in sorted(by_team.items()):
        if team_id in assigned_ids:
            continue
        team = known.get(team_id)
        if team is None:
            reason = "Team is not in the assignment list"
        elif team.removed_on is not None and day >= team.removed_on:
            reason = f"Team was removed from the assignment list on {team.removed_on}"
        elif day < team.assigned_from:
            reason = f"Team is assigned from {team.assigned_from}"
        else:
            reason = f"Team's assignment ended on {team.assigned_to}"
        not_counted.append({"team_id": team_id, "report_ids": [r.report_id for r in sent], "reason": reason})

    return {"date": day.isoformat(), "teams": rows, "not_counted": not_counted}


def data_issues(teams: list[Team], reports: list[Report], start: date, end: date) -> list[dict]:
    """Inconsistencies in the data, with the decision taken for each. Shown in the UI."""
    issues: list[dict] = []
    known = {t.team_id: t for t in teams}
    seen: dict[tuple[str, date], list[str]] = {}
    for r in sorted(reports, key=lambda x: x.report_id):
        seen.setdefault((r.team_id, r.local_date), []).append(r.report_id)
        if not start <= r.local_date <= end:
            issues.append({"kind": "outside_campaign", "ref": r.report_id,
                           "message": f"{r.team_id} report on {r.local_date} is outside the campaign "
                                      f"({start} to {end}); not counted."})
            continue
        team = known.get(r.team_id)
        if teams and team is None:
            issues.append({"kind": "unknown_team", "ref": r.report_id,
                           "message": f"{r.team_id} is not in the assignment list; report not counted."})
        elif team is not None and not is_assigned(team, r.local_date):
            issues.append({"kind": "not_assigned_that_day", "ref": r.report_id,
                           "message": f"{r.team_id} reported on {r.local_date} but was not assigned that day; "
                                      "not counted (report kept)."})
    for (team_id, day), ids in sorted(seen.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        if len(ids) > 1:
            issues.append({"kind": "multiple_reports_same_day", "ref": ", ".join(ids),
                           "message": f"{team_id} sent {len(ids)} reports on {day}; counted once."})
    return issues
