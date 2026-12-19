"""Each API test gets a fresh database and a copy of the data folder."""

import importlib
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_DATA = Path(__file__).resolve().parents[2] / "data"


@pytest.fixture
def data_dir(tmp_path) -> Path:
    target = tmp_path / "data"
    shutil.copytree(REPO_DATA, target)
    return target


@pytest.fixture
def make_client(tmp_path, data_dir, monkeypatch):
    """Factory: start the app (running its startup data load) with a data folder and 'today'."""
    clients: list[TestClient] = []

    def _make(today: str = "2026-03-05", data: Path | None = None) -> TestClient:
        monkeypatch.setenv("DATA_DIR", str(data or data_dir))
        monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
        monkeypatch.setenv("APP_TODAY", today)
        import app.main
        importlib.reload(app.main)  # re-read DATA_DIR / DB_PATH
        client = TestClient(app.main.app)
        client.__enter__()  # runs the lifespan: loads campaign.json and reports.csv
        clients.append(client)
        return client

    yield _make
    for client in clients:
        client.__exit__(None, None, None)


def upload(client: TestClient, csv_text: str, name: str = "teams.csv"):
    return client.post("/api/teams/upload", files={"file": (name, csv_text.encode(), "text/csv")})
