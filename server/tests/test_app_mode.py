"""EPIC-11 / ADR-0019: the server announces its mode; English-only
routes are gone in psychology mode; device tokens can live in another DB."""
from __future__ import annotations

from fastapi.testclient import TestClient

import app.main as main
from app.config import DEFAULT_CONFIG_PATH, load_config


def _app(monkeypatch, tmp_path, name: str):
    config = load_config(DEFAULT_CONFIG_PATH.parent / name)
    config["security"] = {**config["security"], "auth_required": False}
    config["persistence"] = {"db_path": str(tmp_path / "main.db")}
    if "auth_db_path" in config["security"]:
        config["security"]["auth_db_path"] = str(tmp_path / "auth.db")
    monkeypatch.setattr(main, "get_config", lambda: config)
    return main.create_app()  # no startup: no STT/LLM/TTS needed


def test_english_mode(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path, "default.yaml")
    client = TestClient(app)
    assert client.get("/healthz").json() == {"status": "ok", "mode": "english", "session_active": False}
    assert client.get("/auth/me").json()["mode"] == "english"
    assert app.state.auth_db is app.state.db


def test_psychology_mode(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path, "psychology.yaml")
    client = TestClient(app)
    assert client.get("/healthz").json()["mode"] == "psychology"
    assert client.get("/auth/me").json()["mode"] == "psychology"
    for method, path in [("get", "/vocabulary"), ("post", "/vocabulary/status"),
                         ("delete", "/vocabulary/x")]:
        assert getattr(client, method)(path).status_code == 404, path
    assert app.state.auth_db is not app.state.db
    assert app.state.auth_db._path.name == "auth.db"
