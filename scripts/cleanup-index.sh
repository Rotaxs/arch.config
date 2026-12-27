#!/usr/bin/env bash
# 仅用于从旧版本迁移一次。保留运行中的 Fish 通用变量。
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
path=home/.config/fish/fish_variables
if git ls-files --error-unmatch -- "$path" >/dev/null 2>&1; then
    git diff --cached --quiet -- "$path" || { echo '此文件已有暂存改动，请先处理。' >&2; exit 1; }
    git check-ignore --no-index -q -- "$path"
    git rm --cached -- "$path"
fi
