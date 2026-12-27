#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if ! command -v python3 >/dev/null; then
    echo '请先安装 Git 和 Python（sudo pacman -Syu --needed git python）。' >&2
    exit 1
fi
exec python3 -B scripts/install.py "$@"
