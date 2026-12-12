"""Desktop entry for an initialized source checkout."""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import webbrowser
from datetime import datetime
from pathlib import Path

from voxpull.config import PROJECT_ROOT


class DesktopLaunchError(RuntimeError):
    pass


def project_python(root: Path, *, windowed: bool = False) -> Path:
    if sys.platform == "win32":
        directory = root / "VoxPull/.venv/Scripts"
        python = directory / ("pythonw.exe" if windowed else "python.exe")
        if windowed and not python.is_file():
            python = directory / "python.exe"
    else:
        python = root / "VoxPull/.venv/bin/python"
    if not python.is_file():
        raise DesktopLaunchError("尚未安装运行环境，请先按照 README 完成初始化，再创建或使用桌面快捷方式。")
    return python.absolute()


def launch_environment(root: Path) -> dict[str, str]:
    env = os.environ.copy()
    for key, value in {"VOXPULL_STATE_DIR": root / ".local-tools/state", "VOXPULL_DATA_DIR": root / "VoxPull/data",
                       "VOXPULL_HOST": "127.0.0.1", "VOXPULL_PORT": "18765"}.items():
        env.setdefault(key, str(value))
    env.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    # Finder apps inherit a short PATH; include common user-installed tools.
    extra = [root / ".local-tools/bin", Path.home() / ".docker/bin", Path.home() / ".local/bin",
             Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
    env["PATH"] = os.pathsep.join([str(p) for p in extra if p.is_dir()] + [env.get("PATH", "")])
    browsers = root / ".local-tools/browsers"
    if browsers.is_dir() and any(browsers.glob("chromium*")):
        env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(browsers))
    runtime = root / ".local-tools/windows/runtime.json"
    if sys.platform == "win32" and runtime.is_file():
        try:
            ffmpeg = Path(json.loads(runtime.read_text(encoding="utf-8-sig"))["ffmpeg"])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise DesktopLaunchError("Windows 运行配置无效，请重新运行 Windows安装.bat。") from exc
        if not ffmpeg.is_file():
            raise DesktopLaunchError("FFmpeg 文件不存在，请重新运行 Windows安装.bat。")
        env.setdefault("VOXPULL_FFMPEG_BIN", str(ffmpeg))
        env["PATH"] = str(ffmpeg.parent) + os.pathsep + env["PATH"]
    elif not env.get("VOXPULL_FFMPEG_BIN"):
        if ffmpeg := shutil.which("ffmpeg", path=env["PATH"]):
            env["VOXPULL_FFMPEG_BIN"] = ffmpeg
    return env


def _command(command: list[str], root: Path, env: dict[str, str], log: Path) -> str:
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    try:
        result = subprocess.run(command, cwd=root / "VoxPull", env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, encoding="utf-8", errors="replace",
                                timeout=150, check=False, **options)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DesktopLaunchError(f"启动失败：{exc}") from exc
    with log.open("a", encoding="utf-8") as handle:
        handle.write(f"\n[{datetime.now().isoformat(timespec='seconds')}]\n{result.stdout}\n{result.stderr}\n")
    if result.returncode:
        detail = (result.stderr.strip() or result.stdout.strip() or f"退出码 {result.returncode}")[-1800:]
        raise DesktopLaunchError(f"启动失败：{detail}\n\n日志：{log}")
    return result.stdout.strip()


def launch(root: Path, *, open_browser: bool = True) -> str:
    root = root.expanduser().resolve()
    python = project_python(root)
    env = launch_environment(root)
    state_dir = Path(env["VOXPULL_STATE_DIR"])
    state_dir.mkdir(parents=True, exist_ok=True)
    log = state_dir / "desktop-launcher.log"
    deployment = root / ".local-tools/state/docker-deployment.json"
    docker_mode = False
    if sys.platform == "darwin" and deployment.is_file():
        try:
            docker_mode = json.loads(deployment.read_text(encoding="utf-8")).get("mode") == "docker"
        except (OSError, ValueError, AttributeError) as exc:
            raise DesktopLaunchError("运行方式配置无效，请检查 docker-deployment.json。") from exc
    if docker_mode:
        _command([str(python), str(root / "scripts/docker_app.py"), "start"], root, env, log)
        port = 18765  # The existing Docker launcher manages this local port.
    else:
        env.pop("VOXPULL_HOST_BRIDGE_DIR", None)
        _command([str(python), "-m", "voxpull.cli", "start"], root, env, log)
        value = _command([str(python), "-m", "voxpull.cli", "port"], root, env, log)
        try:
            port = int(value)
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError as exc:
            raise DesktopLaunchError(f"无法确定软件端口，请查看日志：{log}") from exc
    url = f"http://127.0.0.1:{port}/"
    if open_browser and not webbrowser.open(url, new=2):
        raise DesktopLaunchError(f"服务已启动，请在浏览器打开：{url}")
    return url


def show_error(message: str) -> None:
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, message, "视频下载器", 0x10)
    elif sys.platform == "darwin":
        script = 'on run argv\n activate\n display alert "视频下载器" message (item 1 of argv) as critical buttons {"好"}\nend run'
        subprocess.run(["osascript", "-e", script, "--", message], check=False, capture_output=True)
    elif sys.stderr:
        print(message, file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(description="启动视频下载器并打开软件页面")
    parser.add_argument("--project-root", type=Path, default=PROJECT_ROOT.parent)
    parser.add_argument("--no-browser", action="store_true", help="只启动服务，供自动化检查使用")
    args = parser.parse_args()
    try:
        url = launch(args.project_root, open_browser=not args.no_browser)
    except (DesktopLaunchError, OSError) as exc:
        if args.no_browser:
            if sys.stderr:
                print(str(exc), file=sys.stderr)
        else:
            show_error(str(exc))
        return 1
    if sys.stdout:
        print(url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
