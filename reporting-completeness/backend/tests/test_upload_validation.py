from datetime import date

import pytest

from app.loaders import Campaign, UploadError, parse_team_upload

CAMPAIGN = Campaign("C", "Test", "Africa/Lagos", "+01:00", date(2026, 3, 2), date(2026, 3, 11))
HEADER = "team_id,team_name,health_facility,assigned_from,assigned_to\n"


def test_valid_file_with_bom_spaces_and_lowercase_ids():
    teams, warnings = parse_team_upload(("\ufeff" + HEADER + " t001 ,Team A,PHC,2026-03-02,\n").encode(), CAMPAIGN)
    assert teams[0].team_id == "T001" and teams[0].assigned_to is None and warnings == []


@pytest.mark.parametrize("body, message", [
    ("team_id,team_name\nT1,A\n", "Missing column"),
    (HEADER, "no teams"),
    (HEADER + "T1,A,PHC,2026-03-02,\nT1,B,PHC,2026-03-02,\n", "more than once"),
    (HEADER + "T1,A,PHC,02/03/2026,\n", "not a YYYY-MM-DD"),
    (HEADER + "T1,A,PHC,2026-03-05,2026-03-03\n", "before assigned_from"),
    (HEADER + ",A,PHC,2026-03-02,\n", "team_id is empty"),
])
def test_invalid_files_are_rejected_whole(body, message):
    with pytest.raises(UploadError) as err:
        parse_team_upload(body.encode(), CAMPAIGN)
    assert any(message in e for e in err.value.errors)


def test_assignment_outside_campaign_is_a_warning_not_an_error():
    _, warnings = parse_team_upload((HEADER + "T1,A,PHC,2026-04-01,\n").encode(), CAMPAIGN)
    assert "outside the campaign" in warnings[0]


def test_upload_reports_multiple_errors_from_one_row():
    body = HEADER + "T1,A,PHC,not-a-date,also-not-a-date\n"
    with pytest.raises(UploadError) as err:
        parse_team_upload(body.encode(), CAMPAIGN)
    assert len(err.value.errors) == 2
    assert "assigned_from" in err.value.errors[0]
    assert "assigned_to" in err.value.errors[1]
