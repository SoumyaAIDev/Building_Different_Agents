"""SQLite persistence. One file, no server: enough for this scope (see plan.md)."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterator

from app.completeness import Report, Team

SCHEMA = """
CREATE TABLE IF NOT EXISTS campaign (
    campaign_id TEXT PRIMARY KEY, name TEXT NOT NULL, timezone TEXT NOT NULL,
    utc_offset TEXT NOT NULL, start_date TEXT NOT NULL, end_date TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reports (
    report_id TEXT PRIMARY KEY, team_id TEXT NOT NULL, submitted_at TEXT NOT NULL,
    local_date TEXT NOT NULL, local_time TEXT NOT NULL,
    households_visited INTEGER, children_vaccinated INTEGER);
CREATE INDEX IF NOT EXISTS ix_reports_local_date ON reports(local_date);
CREATE TABLE IF NOT EXISTS teams (
    team_id TEXT PRIMARY KEY, team_name TEXT NOT NULL, health_facility TEXT NOT NULL,
    assigned_from TEXT NOT NULL, assigned_to TEXT, removed_on TEXT);
CREATE TABLE IF NOT EXISTS team_assignment_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT, team_id TEXT NOT NULL, team_name TEXT NOT NULL,
    health_facility TEXT NOT NULL, assigned_from TEXT NOT NULL, assigned_to TEXT,
    removed_on TEXT);
CREATE TABLE IF NOT EXISTS uploads (
    id INTEGER PRIMARY KEY AUTOINCREMENT, uploaded_at TEXT NOT NULL, filename TEXT,
    team_count INTEGER NOT NULL, added INTEGER NOT NULL, removed INTEGER NOT NULL,
    updated INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS load_issues (kind TEXT NOT NULL, ref TEXT, message TEXT NOT NULL);
"""


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            # Upgrade databases created before assignment history was added.
            conn.execute("INSERT INTO team_assignment_history "
                         "(team_id,team_name,health_facility,assigned_from,assigned_to,removed_on) "
                         "SELECT t.team_id,t.team_name,t.health_facility,t.assigned_from,t.assigned_to,t.removed_on "
                         "FROM teams t WHERE NOT EXISTS "
                         "(SELECT 1 FROM team_assignment_history h WHERE h.team_id=t.team_id)")

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ---------- startup data ----------
    def save_campaign(self, c) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM campaign")
            conn.execute("INSERT INTO campaign VALUES (?,?,?,?,?,?)",
                         (c.campaign_id, c.name, c.timezone, c.utc_offset,
                          c.start_date.isoformat(), c.end_date.isoformat()))

    def replace_reports(self, rows: list[dict], issues: list[dict]) -> None:
        """Reports are reloaded from reports.csv on every start (the file is the source)."""
        with self.connect() as conn:
            conn.execute("DELETE FROM reports")
            conn.executemany(
                "INSERT INTO reports VALUES (:report_id,:team_id,:submitted_at,:local_date,:local_time,"
                ":households_visited,:children_vaccinated)", rows)
            conn.execute("DELETE FROM load_issues")
            conn.executemany("INSERT INTO load_issues VALUES (:kind,:ref,:message)", issues)

    # ---------- team assignment ----------
    def apply_team_upload(self, teams: list[Team], today: date, filename: str | None) -> dict:
        """Replace the assignment list. Teams missing from the new file are not deleted:
        they get removed_on = today, so they stop counting from today and history is kept."""
        new = {t.team_id: t for t in teams}
        with self.connect() as conn:
            current = {r["team_id"]: r for r in conn.execute("SELECT * FROM teams")}
            added = updated = removed = 0
            for t in teams:
                values = (t.team_name, t.health_facility, t.assigned_from.isoformat(),
                          t.assigned_to.isoformat() if t.assigned_to else None)
                effective_from = max(today, t.assigned_from)
                old = current.get(t.team_id)
                if old is None:
                    added += 1
                    conn.execute("INSERT INTO teams VALUES (?,?,?,?,?,NULL)", (t.team_id, *values))
                    conn.execute("INSERT INTO team_assignment_history "
                                 "(team_id,team_name,health_facility,assigned_from,assigned_to) "
                                 "VALUES (?,?,?,?,?)", (t.team_id, t.team_name, t.health_facility, *values[2:]))
                else:
                    if old["removed_on"] is not None:
                        updated += 1
                        # A re-added team gets a new assignment interval from today. Its old
                        # interval remains closed, so a new upload cannot rewrite past days.
                        conn.execute("INSERT INTO team_assignment_history "
                                     "(team_id,team_name,health_facility,assigned_from,assigned_to) "
                                     "VALUES (?,?,?,?,?)", (t.team_id, t.team_name, t.health_facility,
                                                             effective_from.isoformat(), values[3]))
                    else:
                        assignment_changed = (old["assigned_from"], old["assigned_to"]) != values[2:]
                        if assignment_changed:
                            updated += 1
                            # Treat edits as effective today so they cannot recalculate prior days.
                            conn.execute("UPDATE team_assignment_history SET removed_on=? WHERE id=(SELECT MAX(id) "
                                         "FROM team_assignment_history WHERE team_id=? AND removed_on IS NULL)",
                                         (today.isoformat(), t.team_id))
                            conn.execute("INSERT INTO team_assignment_history "
                                         "(team_id,team_name,health_facility,assigned_from,assigned_to) "
                                         "VALUES (?,?,?,?,?)", (t.team_id, t.team_name, t.health_facility,
                                                                 effective_from.isoformat(), values[3]))
                        else:
                            if (old["team_name"], old["health_facility"]) != values[:2]:
                                updated += 1
                            conn.execute("UPDATE team_assignment_history SET team_name=?, health_facility=? "
                                         "WHERE id=(SELECT MAX(id) FROM team_assignment_history "
                                         "WHERE team_id=? AND removed_on IS NULL)",
                                         (t.team_name, t.health_facility, t.team_id))
                    conn.execute("UPDATE teams SET team_name=?, health_facility=?, assigned_from=?, "
                                 "assigned_to=?, removed_on=NULL WHERE team_id=?", (*values, t.team_id))
            for team_id, old in current.items():
                if team_id not in new and old["removed_on"] is None:
                    removed += 1
                    conn.execute("UPDATE teams SET removed_on=? WHERE team_id=?", (today.isoformat(), team_id))
                    conn.execute("UPDATE team_assignment_history SET removed_on=? WHERE team_id=? "
                                 "AND removed_on IS NULL", (today.isoformat(), team_id))
            conn.execute("INSERT INTO uploads (uploaded_at, filename, team_count, added, removed, updated) "
                         "VALUES (?,?,?,?,?,?)",
                         (datetime.now(timezone.utc).isoformat(timespec="seconds"), filename,
                          len(teams), added, removed, updated))
        return {"teams": len(teams), "added": added, "updated": updated, "removed": removed}

    # ---------- reads ----------
    def is_configured(self) -> bool:
        with self.connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM uploads").fetchone()[0] > 0

    def last_upload(self) -> dict | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM uploads ORDER BY id DESC LIMIT 1").fetchone()
            return dict(row) if row else None

    def campaign_row(self) -> dict | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM campaign").fetchone()
            return dict(row) if row else None

    def teams(self) -> list[Team]:
        with self.connect() as conn:
            query = "SELECT team_id,team_name,health_facility,assigned_from,assigned_to,removed_on FROM team_assignment_history ORDER BY id"
            rows = conn.execute(query).fetchall()
            if not rows:
                rows = conn.execute("SELECT team_id,team_name,health_facility,assigned_from,assigned_to,removed_on FROM teams").fetchall()
            return [Team(r["team_id"], r["team_name"], r["health_facility"],
                         date.fromisoformat(r["assigned_from"]),
                         date.fromisoformat(r["assigned_to"]) if r["assigned_to"] else None,
                         date.fromisoformat(r["removed_on"]) if r["removed_on"] else None)
                    for r in rows]

    def reports(self) -> list[Report]:
        with self.connect() as conn:
            return [Report(r["report_id"], r["team_id"], date.fromisoformat(r["local_date"]), r["local_time"],
                           r["households_visited"], r["children_vaccinated"])
                    for r in conn.execute("SELECT * FROM reports")]

    def load_issues(self) -> list[dict]:
        with self.connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM load_issues")]
