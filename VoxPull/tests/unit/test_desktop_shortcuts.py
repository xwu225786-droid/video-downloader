import json
import plistlib
import shlex
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from voxpull import desktop, desktop_shortcut


def fake_python(root):
    path = root / 'VoxPull/.venv' / ('Scripts/python.exe' if sys.platform == 'win32' else 'bin/python')
    path.parent.mkdir(parents=True)
    path.touch()
    return path


def test_native_launcher_reuses_cli_and_opens_actual_port(tmp_path, monkeypatch):
    fake_python(tmp_path)
    calls, opened = [], []
    monkeypatch.setattr(desktop, '_command', lambda cmd, root, env, log: calls.append(cmd) or ('19876' if cmd[-1]=='port' else 'already running'))
    monkeypatch.setattr(desktop.webbrowser, 'open', lambda url, **kw: opened.append(url) or True)
    monkeypatch.setenv('VOXPULL_STATE_DIR', str(tmp_path / 'state'))
    assert desktop.launch(tmp_path) == 'http://127.0.0.1:19876/'
    assert [cmd[-1] for cmd in calls] == ['start','port']
    assert opened == ['http://127.0.0.1:19876/']


def test_uninitialized_project_has_actionable_error(tmp_path):
    with pytest.raises(desktop.DesktopLaunchError, match='README'):
        desktop.launch(tmp_path, open_browser=False)


def test_failed_start_does_not_open_browser_and_logs_reason(tmp_path, monkeypatch):
    fake_python(tmp_path)
    monkeypatch.setenv('VOXPULL_STATE_DIR', str(tmp_path / 'state'))
    monkeypatch.setattr(desktop.subprocess, 'run', lambda *a, **kw: SimpleNamespace(returncode=1, stdout='', stderr='port occupied'))
    opened=[]
    monkeypatch.setattr(desktop.webbrowser, 'open', lambda *a, **kw: opened.append(a))
    with pytest.raises(desktop.DesktopLaunchError, match='port occupied'):
        desktop.launch(tmp_path)
    assert not opened
    assert 'port occupied' in (tmp_path / 'state/desktop-launcher.log').read_text()


@pytest.mark.skipif(sys.platform != 'darwin', reason='Existing Mac Docker deployment')
def test_launcher_keeps_existing_docker_mode(tmp_path, monkeypatch):
    fake_python(tmp_path)
    state=tmp_path / '.local-tools/state';state.mkdir(parents=True)
    (state / 'docker-deployment.json').write_text('{"mode":"docker"}')
    monkeypatch.setenv('VOXPULL_STATE_DIR',str(state))
    calls=[]
    monkeypatch.setattr(desktop, '_command', lambda cmd, *a: calls.append(cmd) or '')
    assert desktop.launch(tmp_path, open_browser=False) == 'http://127.0.0.1:18765/'
    assert len(calls)==1 and calls[0][-1]=='start' and calls[0][-2].endswith('scripts/docker_app.py')


def test_windows_shortcut_uses_encoded_unicode_paths(tmp_path, monkeypatch):
    root = tmp_path / "中文 O'Brien $(literal)"
    python = root / 'VoxPull/.venv/Scripts/pythonw.exe'
    monkeypatch.setattr(desktop_shortcut, 'project_python', lambda *a, **kw: python)
    def run(command, **kw):
        import base64
        script=base64.b64decode(command[-1]).decode('utf-16-le')
        assert command[:4] == ['powershell.exe','-NoProfile','-NonInteractive','-EncodedCommand']
        assert "O''Brien" in script and 'pythonw.exe' in script
        assert 'Add-Type' not in script
        assert 'voxpull.desktop' in script and 'IconLocation' in script
        return SimpleNamespace(returncode=0,stdout=json.dumps({'path':str(tmp_path / '视频下载器.lnk')}),stderr='')
    monkeypatch.setattr(desktop_shortcut.subprocess,'run',run)
    assert desktop_shortcut.create_windows(root,tmp_path).name=='视频下载器.lnk'


@pytest.mark.skipif(sys.platform != 'darwin', reason='Mac application bundle')
def test_mac_shortcut_is_runnable_and_preserves_shell_metacharacters(tmp_path, monkeypatch):
    root=tmp_path / "项目 O'Brien $(literal)";python=fake_python(root)
    args_file=tmp_path/'arguments.txt'
    python.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > '+shlex.quote(str(args_file))+'\n')
    python.chmod(0o755)
    home=tmp_path/'home';home.mkdir()
    monkeypatch.setattr(Path,'home',classmethod(lambda cls:home))
    link=desktop_shortcut.create_macos(root)
    assert link.is_symlink()
    bundle=link.resolve()
    info=plistlib.loads((bundle/'Contents/Info.plist').read_bytes())
    assert info['VoxPullProjectRoot']==str(root)
    subprocess.run([str(bundle/'Contents/MacOS/launch')],check=True)
    assert args_file.read_text().splitlines()==['-m','voxpull.desktop','--project-root',str(root)]
    assert desktop_shortcut.create_macos(root)==link
    assert (bundle/'Contents/Resources/desktop.icns').stat().st_size>0


@pytest.mark.skipif(sys.platform != 'darwin', reason='Mac application bundle')
def test_mac_shortcut_does_not_replace_unrelated_desktop_item(tmp_path,monkeypatch):
    fake_python(tmp_path)
    home=tmp_path/'home';(home/'Desktop').mkdir(parents=True)
    unrelated=home/'Desktop/视频下载器.app';unrelated.write_text('keep me')
    monkeypatch.setattr(Path,'home',classmethod(lambda cls:home))
    with pytest.raises(desktop.DesktopLaunchError,match='同名'):
        desktop_shortcut.create_macos(tmp_path)
    assert unrelated.read_text()=='keep me'
