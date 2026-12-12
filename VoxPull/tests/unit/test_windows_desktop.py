import json
import subprocess
import sys

import pytest

from voxpull.infrastructure import directory_picker, path_opener


def test_windows_directory_picker_keeps_unicode_without_powershell(tmp_path, monkeypatch):
    initial = tmp_path / "中文 O'Brien"
    chosen = tmp_path / "选中 目录"
    def run(command, **kwargs):
        assert command == [sys.executable, '-m', 'voxpull.infrastructure.windows_directory_picker', str(initial)]
        assert kwargs['encoding'] == 'utf-8' and kwargs['timeout'] == 120
        return subprocess.CompletedProcess(command, 0, json.dumps({'ok': True, 'path': str(chosen)}), '')
    monkeypatch.setattr(directory_picker.subprocess, 'run', run)
    assert directory_picker._choose_windows(initial) == chosen.resolve()


def test_windows_directory_picker_cancel_and_failure_diagnostics(tmp_path, monkeypatch):
    monkeypatch.setattr(directory_picker.subprocess, 'run',
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, '{"ok":true,"path":null}', ''))
    assert directory_picker._choose_windows(tmp_path) is None
    for stdout, stderr, code in [('', '', 7), ('{"ok":false,"error":"desktop unavailable"}', '', 1), ('not json', 'native failed', 2)]:
        monkeypatch.setattr(directory_picker.subprocess, 'run',
                            lambda *a, **k: subprocess.CompletedProcess(a, code, stdout, stderr))
        with pytest.raises(directory_picker.DirectoryPickerError, match=f'returncode={code}') as exc:
            directory_picker._choose_windows(tmp_path)
        assert repr(stdout) in str(exc.value) and repr(stderr) in str(exc.value)


def test_windows_directory_picker_times_out(tmp_path, monkeypatch):
    def run(*a, **k):
        raise subprocess.TimeoutExpired(a, 120)
    monkeypatch.setattr(directory_picker.subprocess, 'run', run)
    with pytest.raises(directory_picker.DirectoryPickerError, match='超时'):
        directory_picker._choose_windows(tmp_path)


@pytest.mark.skipif(sys.platform != 'win32', reason='Real Windows COM API check')
def test_real_windows_native_picker_initializes_without_showing_a_window(tmp_path):
    result = subprocess.run([sys.executable, '-m', 'voxpull.infrastructure.windows_directory_picker', '--check'],
                            capture_output=True, encoding='utf-8', timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout) == {'ok': True, 'path': None}


def test_windows_reveal_dispatches_unicode_path_to_explorer(tmp_path, monkeypatch):
    target = tmp_path / '中文 视频.mp4'
    target.touch()
    calls = []
    monkeypatch.setattr(path_opener.sys, 'platform', 'win32')
    monkeypatch.setattr(path_opener.subprocess, 'Popen', lambda command, **_: calls.append(command))
    path_opener.NativePathOpener()._reveal_sync(target)
    assert calls == [['explorer.exe', '/select,', str(target.resolve())]]
