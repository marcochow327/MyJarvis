from pathlib import Path

from myjarvis.jarvis_desktop import hide_me


def test_hide_me_status_defaults_to_us(tmp_path: Path, monkeypatch):
    cfg = {
        "app": {"state_file": str(tmp_path / "state.json")},
        "vpn": {"enabled": False, "region": "United States", "executable": ""},
    }
    monkeypatch.setattr(hide_me, "find_hide_me_executable", lambda _cfg=None: None)

    status = hide_me.hide_me_status(cfg)

    assert status["provider"] == "hide.me"
    assert status["region"] == "United States"
    assert status["enabled"] is False
    assert status["installed"] is False


def test_hide_me_preferences_persist(tmp_path: Path, monkeypatch):
    cfg = {
        "app": {"state_file": str(tmp_path / "state.json")},
        "vpn": {"enabled": False, "region": "United States", "executable": ""},
    }
    monkeypatch.setattr(hide_me, "find_hide_me_executable", lambda _cfg=None: None)

    status = hide_me.set_hide_me_preferences(True, "United States", cfg)

    assert status["enabled"] is True
    assert status["region"] == "United States"


def test_open_hide_me_requires_installed_client(tmp_path: Path, monkeypatch):
    cfg = {
        "app": {"state_file": str(tmp_path / "state.json")},
        "vpn": {"enabled": False, "region": "United States", "executable": ""},
    }
    monkeypatch.setattr(hide_me, "find_hide_me_executable", lambda _cfg=None: None)

    result = hide_me.open_hide_me(cfg)

    assert result["ok"] is False
    assert "未找到" in result["detail"]
