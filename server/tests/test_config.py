"""Config loading: `extends:` deep merge and `mode` (EPIC-11, ADR-0019)."""
from __future__ import annotations

import pytest

from app.config import DEFAULT_CONFIG_PATH, app_mode, auth_db_config, deep_merge, load_config


def test_deep_merge_child_wins_and_keeps_siblings():
    base = {"a": {"x": 1, "y": 2}, "l": [1, 2], "s": "base"}
    merged = deep_merge(base, {"a": {"y": 3}, "l": [9], "new": True})
    assert merged == {"a": {"x": 1, "y": 3}, "l": [9], "s": "base", "new": True}
    assert base["a"]["y"] == 2  # base untouched


def test_extends_relative_to_child(tmp_path):
    (tmp_path / "base.yaml").write_text("mode: english\nstt:\n  language: en\n  model: m\n")
    (tmp_path / "sub").mkdir()
    child = tmp_path / "sub" / "child.yaml"
    child.write_text("extends: ../base.yaml\nmode: psychology\nstt:\n  language: ru\n")
    config = load_config(child)
    assert config["mode"] == "psychology"
    assert config["stt"] == {"language": "ru", "model": "m"}
    assert "extends" not in config


def test_extends_loop_is_an_error(tmp_path):
    (tmp_path / "a.yaml").write_text("extends: b.yaml\n")
    (tmp_path / "b.yaml").write_text("extends: a.yaml\n")
    with pytest.raises(ValueError, match="loop"):
        load_config(tmp_path / "a.yaml")


def test_env_override_applies_after_merge(tmp_path, monkeypatch):
    (tmp_path / "base.yaml").write_text("llm:\n  model: a\n")
    (tmp_path / "child.yaml").write_text("extends: base.yaml\n")
    monkeypatch.setenv("AI_ENGLISH__LLM__MODEL", "b")
    assert load_config(tmp_path / "child.yaml")["llm"]["model"] == "b"


def test_app_mode():
    assert app_mode({}) == "english"
    assert app_mode({"mode": "Psychology"}) == "psychology"
    with pytest.raises(ValueError):
        app_mode({"mode": "chess"})


def test_shipped_configs():
    english = load_config(DEFAULT_CONFIG_PATH)
    psych = load_config(DEFAULT_CONFIG_PATH.parent / "psychology.yaml")
    assert app_mode(english) == "english"
    assert app_mode(psych) == "psychology"
    # Hard data isolation (ADR-0019 §2), devices shared for auth.
    assert psych["persistence"]["db_path"] != english["persistence"]["db_path"]
    assert psych["presets"]["dir"] != english["presets"]["dir"]
    assert psych["security"]["auth_db_path"] == english["persistence"]["db_path"]
    assert psych["stt"]["language"] == "ru"
    assert psych["vocabulary"]["enabled"] is False
    assert psych["psychology"]["topics"]
    # Shared settings come from default.yaml, not copied.
    assert psych["llm"]["model"] == english["llm"]["model"]


def test_auth_db_config():
    base = {"persistence": {"db_path": "a.db"}}
    assert auth_db_config(base) is None
    assert auth_db_config({**base, "security": {"auth_db_path": "a.db"}}) is None
    other = auth_db_config({**base, "security": {"auth_db_path": "b.db"}})
    assert other["persistence"]["db_path"] == "b.db"
    assert base["persistence"]["db_path"] == "a.db"
