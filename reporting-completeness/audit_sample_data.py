"""Print deterministic data-quality findings for the supplied sample data."""

import csv
import json
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"


def parse_timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def main() -> None:
    campaign = json.loads((DATA / "campaign.json").read_text(encoding="utf-8"))
    with (DATA / "teams.csv").open(newline="", encoding="utf-8-sig") as stream:
        teams = list(csv.DictReader(stream))
    with (DATA / "reports.csv").open(newline="", encoding="utf-8-sig") as stream:
        reports = list(csv.DictReader(stream))

    start = date.fromisoformat(campaign["start_date"])
    end = date.fromisoformat(campaign["end_date"])
    offset = campaign["utc_offset"]
    sign = 1 if offset[0] == "+" else -1
    hours, minutes = map(int, offset[1:].split(":"))
    local_tz = timezone(sign * timedelta(hours=hours, minutes=minutes))

    team_ids = [row["team_id"].strip() for row in teams]
    team_by_id = {row["team_id"].strip(): row for row in teams}
    report_ids = [row["report_id"].strip() for row in reports]
    report_dates: dict[str, list[str]] = defaultdict(list)
    by_team_day: dict[tuple[str, date], list[str]] = defaultdict(list)
    offsets: dict[str, list[str]] = defaultdict(list)
    local_midnight: list[tuple[str, str, date]] = []
    shifted_days: list[tuple[str, str, date]] = []
    outside_campaign: list[tuple[str, date]] = []
    outside_assignment: list[tuple[str, str, date, str]] = []
    count_candidates: list[tuple[str, int, int]] = []
    malformed: list[str] = []

    for row in reports:
        rid, tid = row["report_id"].strip(), row["team_id"].strip()
        try:
            submitted = parse_timestamp(row["submitted_at"].strip())
            local = submitted.astimezone(local_tz)
            local_day = local.date()
            offset_text = submitted.strftime("%z")
            offsets[offset_text].append(rid)
            report_dates[tid].append(rid)
            by_team_day[(tid, local_day)].append(rid)

            midnight_distance = min(
                local.hour * 60 + local.minute,
                (24 * 60) - (local.hour * 60 + local.minute),
            )
            if midnight_distance <= 60:
                local_midnight.append((rid, local.isoformat(), local_day))
            if submitted.date() != local_day:
                shifted_days.append((rid, submitted.isoformat(), local_day))
            if not start <= local_day <= end:
                outside_campaign.append((rid, local_day))

            if tid in team_by_id:
                team = team_by_id[tid]
                assigned_from = date.fromisoformat(team["assigned_from"])
                assigned_to = (
                    date.fromisoformat(team["assigned_to"])
                    if team["assigned_to"].strip()
                    else end
                )
                if not assigned_from <= local_day <= assigned_to:
                    outside_assignment.append(
                        (rid, tid, local_day, f"{assigned_from}..{assigned_to}")
                    )

            households = int(row["households_visited"])
            children = int(row["children_vaccinated"])
            if households < 0 or children < 0:
                malformed.append(f"{rid}: negative activity count")
            if children > households:
                count_candidates.append((rid, households, children))
        except (ValueError, KeyError) as exc:
            malformed.append(f"{rid}: {exc}")

    unknown = sorted({row["team_id"].strip() for row in reports} - set(team_ids))
    never_reported = sorted(set(team_ids) - set(report_dates))
    duplicate_reports = {
        f"{tid} on {day}": sorted(ids)
        for (tid, day), ids in sorted(by_team_day.items(), key=lambda item: item[0])
        if len(ids) > 1
    }
    duplicate_team_ids = sorted(
        team_id for team_id, count in Counter(team_ids).items() if count > 1
    )
    duplicate_report_ids = sorted(
        report_id for report_id, count in Counter(report_ids).items() if count > 1
    )
    mid_campaign_starts = sorted(
        (row["team_id"], row["assigned_from"])
        for row in teams
        if date.fromisoformat(row["assigned_from"]) > start
    )
    offset_summary = [
        f"{offset}: {len(ids)}"
        for offset, ids in sorted(offsets.items())
    ]
    non_campaign_offset = [
        (rid, submitted.isoformat())
        for row in reports
        for rid, submitted in [(row["report_id"].strip(), parse_timestamp(row["submitted_at"].strip()))]
        if submitted.utcoffset() != local_tz.utcoffset(submitted)
    ]
    invalid_assignments = [
        row["team_id"]
        for row in teams
        if date.fromisoformat(row["assigned_from"]) >
        (date.fromisoformat(row["assigned_to"]) if row["assigned_to"].strip() else end)
    ]

    print(f"campaign={campaign['campaign_id']} dates={start}..{end} rows={len(reports)} teams={len(teams)}")
    print(f"timezone={campaign['timezone']} utc_offset={campaign['utc_offset']}")
    print(f"campaign_name_placeholder={'replace with' in campaign['name'].lower()}")
    print(f"timestamp_offset_counts={offset_summary}")
    print(f"timestamp_rows_not_using_campaign_offset={non_campaign_offset}")
    print(f"local_date_shift_rows={shifted_days}")
    print(f"within_60_minutes_of_local_midnight={local_midnight}")
    print(f"duplicate_report_ids={duplicate_report_ids}")
    print(f"duplicate_team_ids={duplicate_team_ids}")
    print(f"duplicate_team_local_day_reports={duplicate_reports}")
    print(f"unknown_report_team_ids={unknown}")
    print(f"reports_outside_team_assignment={outside_assignment}")
    print(f"teams_never_reported={never_reported}")
    print(f"teams_starting_mid_campaign={mid_campaign_starts}")
    print(f"reports_outside_campaign={outside_campaign}")
    print(f"malformed_or_negative_rows={malformed}")
    print(f"children_greater_than_households_candidate_count={len(count_candidates)}")
    print(f"children_greater_than_households_candidate_ids={[rid for rid, _, _ in count_candidates]}")
    print(f"invalid_team_assignment_ranges={invalid_assignments}")

    print("daily_completeness:")
    for day in (start + timedelta(days=n) for n in range((end - start).days + 1)):
        assigned = {
            team["team_id"].strip()
            for team in teams
            if date.fromisoformat(team["assigned_from"]) <= day
            and (not team["assigned_to"].strip() or day <= date.fromisoformat(team["assigned_to"]))
        }
        reporting = {
            tid for tid, report_day in by_team_day if report_day == day
        }
        included = assigned & reporting
        print(f"  {day}: {len(included)}/{len(assigned)}")


if __name__ == "__main__":
    main()
