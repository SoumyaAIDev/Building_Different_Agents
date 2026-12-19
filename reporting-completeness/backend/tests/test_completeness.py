"""Unit tests for the business rules (no database, no HTTP)."""

from datetime import date, timezone, timedelta

import pytest

from app.completeness import Report, Team, day_summary, is_assigned, parse_offset, team_view, to_local

D = date.fromisoformat
TZ = timezone(timedelta(hours=1))


def team(tid, start="2026-03-02", end=None, removed=None):
    return Team(tid, f"Team {tid}", "PHC", D(start), D(end) if end else None, D(removed) if removed else None)


def report(rid, tid, day):
    return Report(rid, tid, D(day), "10:00", 10, 5)


def test_assignment_window_is_inclusive():
    t = team("T1", "2026-03-03", "2026-03-05")
    assert not is_assigned(t, D("2026-03-02"))
    assert is_assigned(t, D("2026-03-03")) and is_assigned(t, D("2026-03-05"))
    assert not is_assigned(t, D("2026-03-06"))


def test_removed_team_stops_counting_from_removal_day_only():
    t = team("T1", removed="2026-03-05")
    assert is_assigned(t, D("2026-03-04"))      # history kept
    assert not is_assigned(t, D("2026-03-05"))  # from that point


def test_team_that_never_reports_counts_against_denominator():
    s = day_summary(D("2026-03-02"), [team("T1"), team("T2")], [report("R1", "T1", "2026-03-02")])
    assert (s["reporting"], s["assigned"], s["completeness"]) == (1, 2, 0.5)
    assert s["missing"] == ["T2"]


def test_duplicate_reports_count_once_and_unassigned_reporters_are_excluded():
    reports = [report("R1", "T1", "2026-03-02"), report("R2", "T1", "2026-03-02"),
               report("R3", "T99", "2026-03-02")]
    s = day_summary(D("2026-03-02"), [team("T1")], reports)
    assert s["completeness"] == 1.0 and s["not_counted"] == ["T99"]


def test_no_assigned_teams_gives_no_percentage():
    assert day_summary(D("2026-03-02"), [team("T1", "2026-03-05")], [])["completeness"] is None


def test_timestamps_are_converted_to_campaign_time():
    local, had_offset = to_local("2026-03-04T23:40:00Z", TZ)       # UTC device after 23:00 UTC
    assert local.date() == D("2026-03-05") and had_offset
    local, _ = to_local("2026-03-04T00:14:00+01:00", TZ)
    assert local.date() == D("2026-03-04")
    local, had_offset = to_local("2026-03-04T10:00:00", TZ)         # no offset: assume local
    assert local.date() == D("2026-03-04") and not had_offset
    with pytest.raises(ValueError):
        to_local("yesterday", TZ)
    assert parse_offset("-05:30").utcoffset(None) == -timedelta(hours=5, minutes=30)


def test_team_view_explains_not_counted_reports():
    teams = [team("T1"), team("T2", end="2026-03-03")]
    reports = [report("R1", "T2", "2026-03-04"), report("R2", "T9", "2026-03-04")]
    v = team_view(D("2026-03-04"), teams, reports)
    assert [t["status"] for t in v["teams"]] == ["missing"]
    reasons = {n["team_id"]: n["reason"] for n in v["not_counted"]}
    assert "ended on 2026-03-03" in reasons["T2"] and "not in the assignment list" in reasons["T9"]
