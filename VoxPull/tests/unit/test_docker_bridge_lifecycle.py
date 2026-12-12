import importlib.util
import json
import plistlib
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS LaunchAgent lifecycle")


@pytest.fixture
def lifecycle(tmp_path, monkeypatch):
    source = Path(__file__).resolve().parents[3] / "scripts/docker_app.py"
    spec = importlib.util.spec_from_file_location("docker_lifecycle_test", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "ROOT", tmp_path / "项目")
    monkeypatch.setattr(module, "STATE", tmp_path / "state")
    monkeypatch.setattr(module, "BRIDGE", tmp_path / "state/bridge")
    module.BRIDGE.mkdir(parents=True)
    monkeypatch.setattr(module.Path, "home", classmethod(lambda cls: tmp_path / "home"))
    return module


def test_mac_bridge_is_login_service_and_reused_when_healthy(lifecycle, monkeypatch):
    m = lifecycle
    calls = []
    loaded = set()
    monkeypatch.setenv("SECRET_TEST_TOKEN", "must-not-be-written")
    monkeypatch.setattr(m, "stop_bridge", lambda: calls.append("stop"))
    monkeypatch.setattr(m, "bridge_agent_loaded", lambda target: target in loaded)
    def run(command, **kwargs):
        calls.append(command)
        if command[1] == "bootstrap":
            agent = plistlib.loads(Path(command[-1]).read_bytes())
            loaded.add(f"gui/{m.os.getuid()}/" + agent["Label"])
            (m.BRIDGE / "health.json").write_text(json.dumps({"pid": m.os.getpid()}))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(m.subprocess, "run", run)
    command = ["/usr/bin/python3", "-m", "voxpull.infrastructure.host_bridge_server"]
    m.start_bridge_agent(command)
    path, target, _ = m.bridge_agent_spec(command)
    agent = plistlib.loads(path.read_bytes())
    assert agent["RunAtLoad"] and agent["KeepAlive"]
    assert agent["ProgramArguments"] == command
    assert "SECRET_TEST_TOKEN" not in agent["EnvironmentVariables"]
    assert path.stat().st_mode & 0o777 == 0o600
    calls.clear()
    m.start_bridge_agent(command)
    assert calls == []


def test_explicit_stop_removes_login_service(lifecycle, monkeypatch):
    m = lifecycle
    monkeypatch.setattr(m.sys, "platform", "darwin")
    path, target, content = m.bridge_agent_spec([])
    path.parent.mkdir(parents=True)
    path.write_bytes(content)
    monkeypatch.setattr(m, "bridge_agent_loaded", lambda _: True)
    calls = []
    monkeypatch.setattr(m.subprocess, "run", lambda cmd, **kw: calls.append(cmd))
    m.stop_bridge()
    assert calls == [["launchctl", "bootout", target]]
    assert not path.exists()


def test_agent_spec_is_stable_across_terminal_and_finder_environments(lifecycle, monkeypatch):
    m = lifecycle
    first = m.bridge_agent_spec(["python", "bridge"])[2]
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setenv("LANG", "C")
    monkeypatch.setenv("TMPDIR", "/different-temp-directory")
    assert m.bridge_agent_spec(["python", "bridge"])[2] == first


def test_bootstrap_retries_while_previous_service_is_being_removed(lifecycle, monkeypatch):
    m = lifecycle
    monkeypatch.setattr(m, "stop_bridge", lambda: None)
    monkeypatch.setattr(m, "bridge_agent_loaded", lambda target: False)
    monkeypatch.setattr(m.time, "sleep", lambda seconds: None)
    attempts=[]
    def run(command, **kwargs):
        attempts.append(command)
        if len(attempts) == 1:
            return SimpleNamespace(returncode=5, stdout="", stderr="Input/output error")
        (m.BRIDGE / "health.json").write_text(json.dumps({"pid": m.os.getpid()}))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(m.subprocess, "run", run)
    m.start_bridge_agent(["python", "bridge"])
    assert len(attempts) == 2
