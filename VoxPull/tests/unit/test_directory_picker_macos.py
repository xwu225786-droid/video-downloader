import plistlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from voxpull.infrastructure import directory_picker as picker


@pytest.mark.parametrize('reply', ['OK\n/Users/测试/素材', 'CANCEL', 'ERROR\n目录不存在'])
def test_mac_picker_localizes_native_panel_and_preserves_result(tmp_path, monkeypatch, reply):
    bundle = None
    source = ''
    def run(command, **kwargs):
        nonlocal bundle, source
        if command[0] == 'osacompile':
            bundle = Path(command[-1])
            (bundle / 'Contents').mkdir(parents=True)
            (bundle / 'Contents/Info.plist').write_bytes(plistlib.dumps({'CFBundleName': 'picker'}))
            source = kwargs['input']
        else:
            info = plistlib.loads((bundle / 'Contents/Info.plist').read_bytes())
            assert info['CFBundleLocalizations'] == ['zh-Hans', 'zh-Hant', 'en']
            assert info['CFBundleAllowMixedLocalizations'] is True
            (bundle.parent / 'selection.txt').write_text(reply)
        return SimpleNamespace(returncode=0, stderr='')
    monkeypatch.setattr(picker.subprocess, 'run', run)
    initial = tmp_path / '中文"目录'
    if reply.startswith('ERROR'):
        with pytest.raises(picker.DirectoryPickerError, match='目录不存在'):
            picker._choose_macos(initial)
    else:
        result = picker._choose_macos(initial)
        assert result == (Path('/Users/测试/素材').resolve() if reply.startswith('OK') else None)
    assert '中文\\"目录' in source
    assert not bundle.exists()


def test_mac_picker_reports_compile_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(picker.subprocess, 'run', lambda *a, **kw: SimpleNamespace(returncode=1, stderr='compile failed'))
    with pytest.raises(picker.DirectoryPickerError, match='compile failed'):
        picker._choose_macos(tmp_path)
