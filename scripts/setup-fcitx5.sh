#!/usr/bin/env bash
# 已登录的桌面会话中可独立重跑。包管理和文件备份统一交给安装入口。
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
if [[ ${1:-} != --reload-only ]]; then
    ./install.sh --modules ime
fi
if [[ ! -f /usr/share/rime-data/rime_ice.schema.yaml ]]; then
    echo '缺少雾凇拼音，请先安装 archlinuxcn/rime-ice-pinyin-git。' >&2
    exit 1
fi
dest="${XDG_DATA_HOME:-$HOME/.local/share}/fcitx5/rime"
fcitx5-remote -r
busctl --user call org.fcitx.Fcitx5 /controller org.fcitx.Fcitx.Controller1 \
    SetConfig sv fcitx://config/addon/rime/deploy s ''
for ((i=0; i<120; i++)); do
    if [[ -s "$dest/build/luna_pinyin_simp.schema.yaml" && -s "$dest/build/rime_ice.schema.yaml" ]] &&
       grep -qs 'schema: luna_pinyin_simp$' "$dest/build/default.yaml" &&
       grep -qs 'schema: rime_ice$' "$dest/build/default.yaml"; then
        echo '已检测到朙月及雾凇拼音方案。按 F4 可切换，保留当前选择。'
        exit 0
    fi
    sleep 1
done
echo '尚未确认 Rime 部署完成，请查看 Fcitx5 的通知。' >&2
exit 1
