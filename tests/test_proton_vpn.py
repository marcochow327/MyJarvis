import os
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from myjarvis.jarvis_desktop import proton_vpn


@pytest.mark.skipif(os.name != "nt", reason="Windows launcher discovery")
def test_finds_and_opens_official_launcher(tmp_path: Path, monkeypatch):
    launcher = tmp_path / "Program Files" / "Proton" / "VPN" / "ProtonVPN.Launcher.exe"
    launcher.parent.mkdir(parents=True)
    launcher.touch()
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "Program Files"))
    monkeypatch.delenv("ProgramFiles(x86)", raising=False)
    popen = Mock()
    monkeypatch.setattr(proton_vpn.subprocess, "Popen", popen)

    assert proton_vpn.proton_vpn_status() == {"installed": True}
    proton_vpn.open_proton_vpn()
    popen.assert_called_once_with([str(launcher)])


def test_missing_launcher_fails_without_starting_process(monkeypatch):
    monkeypatch.setattr(proton_vpn, "find_proton_vpn", lambda: None)
    popen = Mock()
    monkeypatch.setattr(proton_vpn.subprocess, "Popen", popen)

    assert proton_vpn.proton_vpn_status() == {"installed": False}
    with pytest.raises(FileNotFoundError, match="Proton VPN"):
        proton_vpn.open_proton_vpn()
    popen.assert_not_called()


def test_launch_failure_is_not_hidden(monkeypatch):
    monkeypatch.setattr(proton_vpn, "find_proton_vpn", lambda: Path("launcher.exe"))
    monkeypatch.setattr(
        proton_vpn.subprocess, "Popen", Mock(side_effect=PermissionError("denied"))
    )

    with pytest.raises(PermissionError, match="denied"):
        proton_vpn.open_proton_vpn()


def test_routes_report_launch_status_and_errors(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    import myjarvis.jarvis_desktop as desktop
    from myjarvis.jarvis_desktop import config, memory_store, outcomes

    monkeypatch.setattr(
        config, "load_config", lambda: {"app": {"state_file": str(tmp_path / "state")}}
    )
    monkeypatch.setattr(memory_store, "DEFAULT_DB_PATH", tmp_path / "memory.db")
    monkeypatch.setattr(outcomes, "DEFAULT_JOURNAL_DIR", tmp_path / "journal")
    previously_loaded = "myjarvis.jarvis_desktop.router" in sys.modules
    from myjarvis.jarvis_desktop import router

    try:
        app = FastAPI()
        app.include_router(router.router)
        client = TestClient(app)
        launcher = Mock()
        monkeypatch.setattr(router, "open_proton_vpn", launcher)
        monkeypatch.setattr(router, "proton_vpn_status", lambda: {"installed": True})

        assert client.get("/api/jarvis/vpn/proton/status").json() == {"installed": True}
        response = client.post("/api/jarvis/vpn/proton/open")
        assert response.status_code == 200
        assert "Proton VPN" in response.json()["detail"]
        launcher.assert_called_once_with()

        launcher.side_effect = FileNotFoundError("missing")
        response = client.post("/api/jarvis/vpn/proton/open")
        assert response.status_code == 404
        assert response.json()["detail"] == "missing"
    finally:
        if not previously_loaded:
            router._MEMORY._conn.close()
            sys.modules.pop("myjarvis.jarvis_desktop.router", None)
            if getattr(desktop, "router", None) is router:
                del desktop.router
