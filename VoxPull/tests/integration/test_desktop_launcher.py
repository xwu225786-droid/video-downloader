"""Run the desktop entry against an isolated service and validate real shortcuts."""
import json
import socket
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from voxpull import desktop, desktop_shortcut


async def test_desktop_entry_starts_once_and_reopens_existing_service(tmp_path,monkeypatch):
    import asyncio
    root=Path(__file__).resolve().parents[3]
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    for key,value in {'VOXPULL_STATE_DIR':str(tmp_path/'state'), 'VOXPULL_DATA_DIR':str(tmp_path/'中文 data'),
                      'VOXPULL_HOST':'127.0.0.1','VOXPULL_PORT':str(port)}.items():monkeypatch.setenv(key,value)
    opened=[]
    monkeypatch.setattr(desktop.webbrowser,'open',lambda url,**kw:opened.append(url) or True)
    env=desktop.launch_environment(root)
    try:
        url=await asyncio.to_thread(desktop.launch,root)
        first=(tmp_path/'state/runtime.json').read_bytes()
        assert url==f'http://127.0.0.1:{port}/'
        assert await asyncio.to_thread(desktop.launch,root)==url
        assert (tmp_path/'state/runtime.json').read_bytes()==first
        async with httpx.AsyncClient(trust_env=False) as client:
            assert (await client.get(url)).status_code==200
        assert opened==[url,url]
    finally:
        result=await asyncio.to_thread(subprocess.run,[str(desktop.project_python(root)),'-m','voxpull.cli','stop'],
                                       env=env,capture_output=True,text=True,timeout=30)
        assert result.returncode==0,result.stderr


@pytest.mark.skipif(sys.platform!='win32',reason='Real Windows shortcut COM object')
def test_real_windows_shortcut_properties_and_safe_recreation(tmp_path):
    import base64
    root=Path(__file__).resolve().parents[3]
    folder=tmp_path/"中文 O'Brien 桌面"
    link=desktop_shortcut.create_windows(root,folder)
    assert link.is_file() and desktop_shortcut.create_windows(root,folder)==link
    script=("[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); $w=New-Object -ComObject WScript.Shell; "
            "$s=$w.CreateShortcut("+desktop_shortcut._ps_string(str(link))+"); "
            "@{target=$s.TargetPath;arguments=$s.Arguments;working=$s.WorkingDirectory;icon=$s.IconLocation}|ConvertTo-Json -Compress")
    command=['powershell.exe','-NoProfile','-EncodedCommand',base64.b64encode(script.encode('utf-16-le')).decode()]
    result=subprocess.run(command,capture_output=True,encoding='utf-8',check=True,timeout=30)
    info=json.loads(result.stdout)
    assert Path(info['target'])==desktop.project_python(root,windowed=True)
    assert 'voxpull.desktop' in info['arguments'] and str(root) in info['arguments']
    assert Path(info['working'])==root/'VoxPull' and 'desktop.ico' in info['icon']
