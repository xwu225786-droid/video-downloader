#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
PYTHON="$ROOT/VoxPull/.venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
  echo "请先按照 README 完成 macOS 初始化，再创建桌面快捷方式。"
  read -r -p "按回车关闭…" || true
  exit 1
fi
if ! "$PYTHON" -m voxpull.desktop_shortcut --project-root "$ROOT"; then
  read -r -p "创建失败，按回车关闭…" || true
  exit 1
fi
