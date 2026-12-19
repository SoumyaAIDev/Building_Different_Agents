# AI collaboration record

This record summarizes the work visible in the project and this Codex review. It is not a verbatim
export of the full AI conversation.

## Tools used

- **Codex:** reviewed the supplied brief, sample-data audit, Python source, tests, and documentation;
  implemented the Streamlit dashboard, assignment-history persistence, additional source-issue
  reporting, validation fixes, and updated the README/spec/plan; then ran the test suite.
- **Python standard library:** `audit_sample_data.py` parses and checks the sample campaign and CSVs.
- **pytest + FastAPI TestClient:** ran the unit and end-to-end API tests against the sample data.
- **Docker Compose:** attempted `docker compose up --build`; it could not connect to the local Docker
  Desktop Linux engine in the review environment.

## Prompt and transcript record

The user asked for a final project completeness review, a complete run-command README, and a
Streamlit or Tkinter frontend. Earlier instructions for this project asked for an automated audit
of the data, explicit ambiguity decisions, tests, and a final specification. This section is a
summary, not an unedited conversation export. Attach the project's full AI session export here if
the submission process requires a verbatim transcript; it was not available to this review.

## How the work was checked

- Read the brief and supporting PDFs, then inspected the repository files and actual CSV/JSON data.
- Compared the existing implementation with the project requirements and recorded defects before
  making changes.
- Kept Streamlit because the user explicitly requested Streamlit or Tkinter and the brief allows a
  framework-based UI; Streamlit keeps this dashboard in a browser.
- Ran the tests and added regression coverage for complete per-row CSV validation and team removal
  followed by re-addition without changing earlier days.
- Started FastAPI and Streamlit locally. The environment prevented the HTTP smoke-check client from
  reaching local TCP ports, and Docker Compose could not reach the Docker engine, so those runtime
  checks remain incomplete.

## Corrections and limitations found during review

1. **Backend/frontend package conflict:** Streamlit 1.65 requires Starlette 0.46 or newer, but the
   original FastAPI 0.115.6 pin capped Starlette below 0.42. Installing the pinned set exposed the
   conflict. FastAPI was updated to 0.115.14, which resolved dependency installation successfully.
2. **Team history could be rewritten:** the original code cleared `removed_on` when a team was
   re-uploaded, which could change old daily denominators. Assignment intervals are now retained in
   `team_assignment_history`; a returning team starts a new interval on the upload date.
3. **Validation missed errors on the same row:** the original roster parser stopped after the first
   invalid date. It now gathers multiple field errors for a row and still rejects the entire file.
4. **Some sample findings were absent from the UI:** mixed timestamp offsets, near-midnight rows,
   negative counts, children exceeding households, and placeholder campaign metadata now have
   visible issue entries. These are review notes and do not silently alter the completeness metric.
5. **Docker and browser runtime verification:** Compose was attempted and failed because
   `//./pipe/dockerDesktopLinuxEngine` was unavailable. The local servers reported startup success,
   but a separate HTTP request timed out due the environment's local-connection restriction. No
   successful Docker/browser end-to-end run is claimed.

## Submission note

The app is tested with 26 passing automated tests. The full exported AI transcript and a successful
Docker Compose/browser walkthrough still need to be added by the project author if the assessor
requires those submission artifacts.

