"""Create desktop shortcuts for an initialized checkout, without moving data."""
from __future__ import annotations

import argparse
import base64
import json
import os
import plistlib
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from voxpull.config import PROJECT_ROOT
from voxpull.desktop import DesktopLaunchError, project_python

NAME = "视频下载器"
BUNDLE_ID = "com.voxpull.desktop-launcher"
ASSETS = Path(__file__).resolve().parent / "web"


def _ps_string(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def create_windows(root: Path, desktop: Path | None = None) -> Path:
    python = project_python(root, windowed=True)
    arguments = subprocess.list2cmdline(["-m", "voxpull.desktop", "--project-root", str(root)])
    folder = _ps_string(str(desktop)) if desktop else "[Environment]::GetFolderPath('DesktopDirectory')"
    script = f"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()
$desktop = {folder}
if (-not $desktop) {{ throw 'Desktop directory not found.' }}
[IO.Directory]::CreateDirectory($desktop) | Out-Null
$path = Join-Path $desktop {_ps_string(NAME + '.lnk')}
$shell = New-Object -ComObject WScript.Shell
if (Test-Path -LiteralPath $path) {{
    $old = $shell.CreateShortcut($path)
    if ($old.Description -ne 'VoxPull desktop launcher') {{ throw 'An unrelated shortcut already uses this name.' }}
}}
$link = $shell.CreateShortcut($path)
$link.TargetPath = {_ps_string(str(python))}
$link.Arguments = {_ps_string(arguments)}
$link.WorkingDirectory = {_ps_string(str(root / 'VoxPull'))}
$link.Description = 'VoxPull desktop launcher'
$link.IconLocation = {_ps_string(str(ASSETS / 'desktop.ico') + ',0')}
$link.WindowStyle = 7
$link.Save()
@{{path=$path}} | ConvertTo-Json -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                            capture_output=True, encoding="utf-8", errors="replace", check=False, timeout=30)
    if result.returncode:
        raise DesktopLaunchError("无法创建桌面快捷方式：" + (result.stderr.strip() or result.stdout.strip() or f"退出码 {result.returncode}"))
    try:
        return Path(json.loads(result.stdout)["path"])
    except (ValueError, TypeError, KeyError) as exc:
        raise DesktopLaunchError("创建工具未返回有效的快捷方式路径") from exc


def create_macos(root: Path, desktop: Path | None = None) -> Path:
    python = project_python(root)
    desktop = desktop or Path.home() / "Desktop"
    desktop.mkdir(parents=True, exist_ok=True)
    applications = Path.home() / "Applications"
    applications.mkdir(parents=True, exist_ok=True)
    bundle = applications / f"{NAME}.app"
    link = desktop / f"{NAME}.app"
    if bundle.exists() or bundle.is_symlink():
        try:
            info = plistlib.loads((bundle / "Contents/Info.plist").read_bytes())
        except (OSError, ValueError) as exc:
            raise DesktopLaunchError(f"已有同名应用，请先更换其名称：{bundle}") from exc
        if bundle.is_symlink() or info.get("CFBundleIdentifier") != BUNDLE_ID:
            raise DesktopLaunchError(f"已有其他同名应用，请先更换其名称：{bundle}")
    if link.exists() or link.is_symlink():
        if not link.is_symlink() or link.resolve() != bundle.resolve():
            raise DesktopLaunchError(f"桌面已有其他同名文件，请先更换其名称：{link}")
    temporary = Path(tempfile.mkdtemp(prefix=".voxpull-launcher-", dir=applications))
    try:
        contents = temporary / "Contents"
        (contents / "MacOS").mkdir(parents=True)
        (contents / "Resources").mkdir()
        info = {"CFBundleName": NAME, "CFBundleDisplayName": NAME, "CFBundleIdentifier": BUNDLE_ID,
                "CFBundleVersion": "1", "CFBundleShortVersionString": "0.1.0", "CFBundlePackageType": "APPL",
                "CFBundleExecutable": "launch", "CFBundleIconFile": "desktop.icns",
                "CFBundleLocalizations": ["zh-Hans", "en"], "LSUIElement": True, "VoxPullProjectRoot": str(root)}
        (contents / "Info.plist").write_bytes(plistlib.dumps(info))
        shutil.copy2(ASSETS / "desktop.icns", contents / "Resources/desktop.icns")
        command = shlex.join([str(python), "-m", "voxpull.desktop", "--project-root", str(root)])
        executable = contents / "MacOS/launch"
        executable.write_text("#!/bin/sh\nexec " + command + "\n", encoding="utf-8")
        executable.chmod(0o755)
        if bundle.exists():
            for name in ("Info.plist", "MacOS/launch", "Resources/desktop.icns"):
                destination = bundle / "Contents" / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                os.replace(contents / name, destination)
        else:
            temporary.rename(bundle)
        if not link.is_symlink():
            link.symlink_to(bundle, target_is_directory=True)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    return link


def main() -> int:
    parser = argparse.ArgumentParser(description="为已初始化的视频下载器创建桌面快捷图标")
    parser.add_argument("--project-root", type=Path, default=PROJECT_ROOT.parent)
    parser.add_argument("--desktop-dir", type=Path, help="指定快捷方式目录，默认使用当前用户桌面")
    args = parser.parse_args()
    root = args.project_root.expanduser().resolve()
    desktop = args.desktop_dir.expanduser().resolve() if args.desktop_dir else None
    try:
        if sys.platform == "win32":
            result = create_windows(root, desktop)
        elif sys.platform == "darwin":
            result = create_macos(root, desktop)
        else:
            raise DesktopLaunchError("桌面快捷方式目前支持 Windows 和 macOS 原生系统。")
    except (DesktopLaunchError, OSError, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"桌面快捷方式已创建：{result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
