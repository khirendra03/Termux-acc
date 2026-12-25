"""Shared pytest fixtures for Milestone 1 tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings
from app.main import create_app


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    data_dir = tmp_path / "data"
    backup_dir = data_dir / "backups"
    ws_root = tmp_path / "workspace"
    ws_root.mkdir(parents=True, exist_ok=True)
    return Settings(
        host="127.0.0.1",
        port=8765,
        data_dir=data_dir,
        backup_dir=backup_dir,
        workspace_roots=(ws_root,),
        rate_limit_pair_per_minute=20,
    )


@pytest.fixture()
def client(test_settings: Settings) -> TestClient:
    app = create_app(test_settings)
    with TestClient(app, base_url="http://127.0.0.1:8765") as tc:
        yield tc


@pytest.fixture()
def paired_headers(client: TestClient) -> tuple[dict[str, str], str]:
    code, _ = client.app.state.auth.create_pairing_code()
    resp = client.post(
        "/api/v1/auth/pair",
        json={"pairing_code": code, "device_name": "Test Phone", "client_type": "android"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["device_id"]
