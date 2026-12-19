"""Streamlit dashboard. FastAPI remains the source of truth for data and calculations."""

from __future__ import annotations

import os

import httpx
import pandas as pd
import streamlit as st

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000/api")

st.set_page_config(page_title="Reporting Completeness", page_icon="📊", layout="wide")
st.title("Reporting completeness")


def api(method: str, path: str, **kwargs):
    try:
        response = httpx.request(method, f"{API_URL}{path}", timeout=10, **kwargs)
    except httpx.HTTPError as exc:
        st.error(f"Cannot reach the API at {API_URL}: {exc}")
        st.stop()
    try:
        body = response.json()
    except ValueError:
        body = {"detail": response.text}
    if not response.is_success:
        st.error(body.get("detail", f"API request failed ({response.status_code})"))
        if body.get("errors"):
            for error in body["errors"]:
                st.write(f"- {error}")
        st.stop()
    return body


data = api("GET", "/completeness")
campaign = data["campaign"]
st.caption(f"{campaign['name']} · {campaign['start_date']} to {campaign['end_date']} · "
          f"{campaign['timezone']} (UTC{campaign['utc_offset']})")
if "replace" in campaign["name"].lower() or campaign["id"].upper().startswith("SAMPLE"):
    st.warning("This is placeholder sample campaign metadata. Replace campaign.json before production use.")

left, right = st.columns([2, 1])
with left:
    st.subheader("Daily reporting")
    if not data["configured"]:
        st.warning("Denominator not configured. Upload the team assignment CSV to calculate completeness.")
    frame = pd.DataFrame(data["days"])
    if data["configured"] and not frame.empty:
        frame = frame.set_index("date")
        st.line_chart(frame["completeness"].dropna().mul(100), y_label="Completeness (%)")
    display = []
    for day in data["days"]:
        display.append({
            "Date": day["date"], "Reporting": day["reporting"] if data["configured"] else "—",
            "Assigned": day["assigned"] if data["configured"] else "—",
            "Completeness": (f"{day['completeness'] * 100:.1f}%" if day["completeness"] is not None
                             else ("No teams assigned" if data["configured"] else "Not configured")),
            "Missing teams": day["missing_count"] if data["configured"] else "—",
            "Not counted": len(day["not_counted"]) if data["configured"] else "—",
            "Today": "Today" if day["date"] == data["today"] else "",
        })
    st.dataframe(pd.DataFrame(display), use_container_width=True, hide_index=True)

with right:
    st.subheader("Configure team assignments")
    st.write("Upload the complete team roster as CSV. A rejected file changes nothing.")
    with st.expander("Required CSV columns"):
        st.code("team_id,team_name,health_facility,assigned_from,assigned_to\n"
                "T001,Team One,Facility A,2026-03-02,", language="csv")
    uploaded = st.file_uploader("Team assignments CSV", type=["csv"])
    if st.button("Validate and upload", type="primary", disabled=uploaded is None):
        result = api("POST", "/teams/upload", files={"file": (uploaded.name, uploaded.getvalue(), "text/csv")})
        st.success(f"Saved {result['teams']} teams: {result['added']} added, "
                   f"{result['updated']} updated, {result['removed']} removed.")
        for warning in result.get("warnings", []):
            st.warning(warning)
        st.rerun()
    if data.get("last_upload"):
        upload = data["last_upload"]
        st.caption(f"Last uploaded {upload['uploaded_at']} · {upload['team_count']} teams")

if data["configured"]:
    st.subheader("Team detail")
    day = st.selectbox("Campaign date", [d["date"] for d in data["days"]],
                       index=next((i for i, d in enumerate(data["days"]) if d["date"] == data["today"]), 0))
    detail = api("GET", f"/completeness/{day}")
    percent = "No teams assigned" if detail["completeness"] is None else f"{detail['completeness'] * 100:.1f}%"
    st.write(f"**{detail['reporting']} of {detail['assigned']} assigned teams reported · {percent}**")
    st.dataframe(pd.DataFrame(detail["teams"]), use_container_width=True, hide_index=True)
    if detail["not_counted"]:
        st.markdown("**Reports excluded from this date's numerator**")
        st.dataframe(pd.DataFrame(detail["not_counted"]), use_container_width=True, hide_index=True)

issues = api("GET", "/data-issues")["issues"]
with st.expander(f"Data quality issues ({len(issues)})", expanded=bool(issues)):
    if issues:
        st.dataframe(pd.DataFrame(issues), use_container_width=True, hide_index=True)
    else:
        st.success("No data issues found.")

st.caption("API health: " + api("GET", "/health")["status"])
