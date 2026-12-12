from __future__ import annotations

import asyncio
import json
import plistlib
import tempfile
import shutil
import subprocess
import sys
from pathlib import Path


class DirectoryPickerError(RuntimeError):
    pass


class NativeDirectoryPicker:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()

    async def choose(self, initial_directory: Path) -> Path | None:
        async with self._lock:
            from voxpull.infrastructure.host_bridge import bridge_configured, request_host, HostBridgeError
            if bridge_configured():
                try:
                    result = await request_host("choose", {"path": str(initial_directory)})
                    return Path(result["path"]) if result.get("path") else None
                except HostBridgeError as exc:
                    raise DirectoryPickerError(str(exc)) from exc
            return await asyncio.to_thread(self._choose_sync, initial_directory)

    def _choose_sync(self, initial_directory: Path) -> Path | None:
        if sys.platform == "darwin":
            return _choose_macos(initial_directory)
        if sys.platform == "win32":
            return _choose_windows(initial_directory)
        return _choose_linux(initial_directory)


def _choose_macos(initial_directory: Path) -> Path | None:
    # A bare osascript process has no Chinese bundle localization, so macOS
    # renders its Open panel in English even for a Chinese system language.
    # Use a locally compiled, localized applet as the panel's client instead.
    with tempfile.TemporaryDirectory(prefix="voxpull-folder-") as temporary:
        root = Path(temporary)
        bundle = root / "VoxPull Folder Picker.app"
        response = root / "selection.txt"
        script = """
on run
    try
        activate
        set initialFolder to POSIX file INITIAL_DIRECTORY
        set chosenFolder to choose folder with prompt "选择保存文件的位置" default location initialFolder
        set responseText to "OK" & linefeed & (POSIX path of chosenFolder)
    on error errorText number errorNumber
        if errorNumber is -128 then
            set responseText to "CANCEL"
        else
            set responseText to "ERROR" & linefeed & errorText
        end if
    end try
    set responseFile to open for access POSIX file RESPONSE_PATH with write permission
    try
        set eof responseFile to 0
        write responseText to responseFile as «class utf8»
        close access responseFile
    on error errorText number errorNumber
        close access responseFile
        error errorText number errorNumber
    end try
end run
""".replace("INITIAL_DIRECTORY", json.dumps(str(initial_directory), ensure_ascii=False)).replace(
            "RESPONSE_PATH", json.dumps(str(response), ensure_ascii=False))
        compiled = subprocess.run(
            ["osacompile", "-o", str(bundle)], input=script,
            capture_output=True, text=True, check=False, timeout=20,
        )
        if compiled.returncode != 0:
            raise DirectoryPickerError(compiled.stderr.strip() or "无法准备系统文件夹选择器")
        info = bundle / "Contents/Info.plist"
        values = plistlib.loads(info.read_bytes())
        values.update(CFBundleLocalizations=["zh-Hans", "zh-Hant", "en"],
                      CFBundleDevelopmentRegion="zh-Hans", CFBundleAllowMixedLocalizations=True,
                      CFBundleDisplayName="选择保存位置", CFBundleIdentifier="com.voxpull.folder-picker",
                      LSUIElement=True)
        info.write_bytes(plistlib.dumps(values))
        result = subprocess.run(
            ["open", "-W", "-n", str(bundle)],
            capture_output=True, text=True, check=False,
        )
        if not response.is_file():
            raise DirectoryPickerError(result.stderr.strip() or "系统文件夹选择窗口未返回结果，请重试")
        status, _, value = response.read_text(encoding="utf-8").partition("\n")
        if status == "CANCEL":
            return None
        if status == "OK" and value:
            return Path(value).resolve()
        raise DirectoryPickerError(value or "无法打开系统文件夹选择器")




def _choose_windows(initial_directory: Path) -> Path | None:
    command = [sys.executable, "-m", "voxpull.infrastructure.windows_directory_picker", str(initial_directory)]
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", errors="replace",
            check=False, timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise DirectoryPickerError("系统选择窗口等待超时，请直接填写路径后保存") from exc
    except OSError as exc:
        raise DirectoryPickerError(f"无法启动 Windows 文件夹选择器：{exc}") from exc
    try:
        response = json.loads(result.stdout)
        if not isinstance(response, dict) or not response.get("ok") or result.returncode:
            raise ValueError(response.get("error") if isinstance(response, dict) else "无效的返回结果")
        selected = response.get("path")
        if selected is not None and (not isinstance(selected, str) or not Path(selected).is_absolute()):
            raise ValueError("返回的目录路径无效")
    except (ValueError, TypeError) as exc:
        detail = (f"Windows 文件夹选择器失败：{exc}; returncode={result.returncode}; "
                  f"stdout={result.stdout[:1800]!r}; stderr={result.stderr[:1800]!r}")
        raise DirectoryPickerError(detail) from exc
    return Path(selected).resolve() if selected else None


def _choose_linux(initial_directory: Path) -> Path | None:
    if executable := shutil.which("zenity"):
        command = [
            executable,
            "--file-selection",
            "--directory",
            "--title=选择 VoxPull 保存文件的位置",
            f"--filename={initial_directory}/",
        ]
    elif executable := shutil.which("kdialog"):
        command = [executable, "--getexistingdirectory", str(initial_directory)]
    else:
        raise DirectoryPickerError("系统未安装可用的文件夹选择器")
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode == 0:
        return Path(result.stdout.strip()).resolve()
    if result.returncode == 1:
        return None
    raise DirectoryPickerError(result.stderr.strip() or "无法打开文件夹选择器")
