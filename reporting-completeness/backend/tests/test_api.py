"""End-to-end API tests on the real sample data (data/)."""

from tests.conftest import REPO_DATA, upload

TEAMS = (REPO_DATA / "teams.csv").read_text()


def day(client, d):
    return next(x for x in client.get("/api/completeness").json()["days"] if x["date"] == d)


def test_before_upload_shows_warning_never_100_percent(make_client):
    client = make_client()
    body = client.get("/api/completeness").json()
    assert body["configured"] is False and "not configured" in body["warning"]
    assert all(d["completeness"] is None for d in body["days"])
    assert client.get("/api/completeness/2026-03-02").status_code == 409


def test_sample_day_one(make_client):
    client = make_client()
    assert upload(client, TEAMS).json()["added"] == 25
    d = day(client, "2026-03-02")
    # 25 teams, minus T021 (from 03-05) and T022 (from 03-07) = 23 assigned; 20 reported.
    assert (d["reporting"], d["assigned"]) == (20, 23)
    assert d["missing"] == ["T003", "T014", "T015"]


def test_sample_inconsistencies_are_handled(make_client):
    client = make_client()
    upload(client, TEAMS)
    # R0057 (T012, 2026-03-04T23:40Z) is 00:40 on 03-05 campaign time.
    assert "T012" in day(client, "2026-03-04")["missing"]
    # T099 is not in the list: reported on 03-05 but not counted.
    assert day(client, "2026-03-05")["not_counted"] == ["T099"]
    # T010's assignment ended 03-06; its 03-08 report is kept but not counted.
    d8 = client.get("/api/completeness/2026-03-08").json()
    assert "T010" not in [t["team_id"] for t in d8["teams"]] and d8["not_counted"][0]["team_id"] == "T010"
    # T015 never reports, so it is missing every day.
    assert all("T015" in x["missing"] for x in client.get("/api/completeness").json()["days"])
    kinds = {i["kind"] for i in client.get("/api/data-issues").json()["issues"]}
    assert {"unknown_team", "not_assigned_that_day", "multiple_reports_same_day",
            "date_changed_by_timezone"} <= kinds


def test_all_audited_issue_groups_are_visible(make_client):
    client = make_client()
    body = client.get("/api/data-issues").json()
    counts = {}
    for issue in body["issues"]:
        counts[issue["kind"]] = counts.get(issue["kind"], 0) + 1
    assert counts["mixed_timestamp_offset"] == 23
    assert counts["near_midnight"] == 3
    assert counts["children_exceed_households"] == 113
    assert counts["placeholder_campaign"] == 1


def test_adding_a_team_updates_the_denominator(make_client):
    client = make_client()
    upload(client, TEAMS)
    before = day(client, "2026-03-09")["assigned"]
    result = upload(client, TEAMS + "T026,Team New,Dala PHC,2026-03-09,\n").json()
    assert result["added"] == 1
    assert day(client, "2026-03-09")["assigned"] == before + 1
    assert "T026" in day(client, "2026-03-09")["missing"]


def test_removing_a_team_keeps_history(make_client):
    client = make_client(today="2026-03-06")
    upload(client, TEAMS)
    without_t001 = "\n".join(l for l in TEAMS.splitlines() if not l.startswith("T001")) + "\n"
    assert upload(client, without_t001).json()["removed"] == 1
    assert day(client, "2026-03-05")["assigned"] == 24          # before removal: still counted
    d6 = day(client, "2026-03-06")
    assert d6["assigned"] == 23 and "T001" in d6["not_counted"]  # from removal day: not counted
    removed = next(t for t in client.get("/api/teams").json() if t["team_id"] == "T001")
    assert removed["removed_on"] == "2026-03-06"
    assert upload(client, TEAMS).json()["updated"] == 1           # re-added from today, history retained
    assert day(client, "2026-03-05")["assigned"] == 24           # later upload cannot rewrite the past
    assert day(client, "2026-03-06")["assigned"] == 24


def test_assignment_date_edit_takes_effect_today(make_client):
    client = make_client(today="2026-03-06")
    upload(client, TEAMS)
    before = day(client, "2026-03-05")["assigned"]
    changed = TEAMS.replace("T001,Team Albasa,Dala PHC,2026-03-02,",
                            "T001,Team Albasa,Dala PHC,2026-03-07,")
    upload(client, changed)
    assert day(client, "2026-03-05")["assigned"] == before
    assert day(client, "2026-03-06")["assigned"] == 23
    assert day(client, "2026-03-07")["assigned"] == 24


def test_bad_upload_is_rejected_and_changes_nothing(make_client):
    client = make_client()
    upload(client, TEAMS)
    res = upload(client, "team_id,team_name,health_facility,assigned_from,assigned_to\nT1,A,PHC,bad,\n")
    assert res.status_code == 422 and res.json()["errors"]
    assert day(client, "2026-03-02")["assigned"] == 23


def test_day_outside_campaign_and_bad_date(make_client):
    client = make_client()
    upload(client, TEAMS)
    assert client.get("/api/completeness/2026-04-01").status_code == 404
    assert client.get("/api/completeness/03-02-2026").status_code == 400


def test_home_page_is_served(make_client):
    client = make_client()
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 307 and response.headers["location"] == "http://localhost:8501"
