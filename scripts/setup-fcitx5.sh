#!/usr/bin/env bash
# 在当前用户的 Niri 会话中运行。仅安装系统软件包时调用 sudo。
set -euo pipefail
umask 077
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
src="$PWD/home/.local/share/fcitx5/rime"
dest="${XDG_DATA_HOME:-$HOME/.local/share}/fcitx5/rime"
ice=/usr/share/rime-data/rime_ice.schema.yaml

# 只取消跟踪本仓库忽略的输入法数据，保留磁盘上的词库。
git ls-files -ci -z --exclude-per-directory=.gitignore -- \
    home/.config/fcitx5 home/.local/share/fcitx5 |
    xargs -0 -r git rm -q --cached --
git add -- .gitignore

if [[ ! -f "$ice" ]]; then
    sudo pacman -S --needed archlinuxcn/rime-ice-pinyin-git ||
        echo '雾凇安装未完成，继续配置朙月拼音。' >&2
fi

files=(luna_pinyin_simp.custom.yaml default.custom.yaml)
if [[ -f "$ice" ]]; then
    files+=(rime_ice.custom.yaml)
elif [[ -f "$dest/rime_ice.custom.yaml" ]] && grep -q '^add_schema:' "$dest/rime_ice.custom.yaml"; then
    echo '已有雾凇补丁，但系统缺少对应方案。请先恢复雾凇软件包。' >&2
    exit 1
fi

mkdir -p -- "$dest"
backup_root="${XDG_STATE_HOME:-$HOME/.local/state}/fcitx5"
mkdir -p -- "$backup_root"
backup=$(mktemp -d "$backup_root/before-link.XXXXXXXX")
echo "原配置备份目录为 $backup"
for file in "${files[@]}"; do
    target="$dest/$file"
    if [[ -e "$target" || -L "$target" ]]; then
        if [[ -L "$target" && "$target" -ef "$src/$file" ]]; then
            continue
        fi
        cp -a -- "$target" "$backup/"
    fi
    ln -sfnT -- "$src/$file" "$target"
done

busctl --user call org.fcitx.Fcitx5 /controller org.fcitx.Fcitx.Controller1 \
    SetConfig sv fcitx://config/addon/rime/deploy s ''
for ((i=0; i<120; i++)); do
    if [[ -s "$dest/build/luna_pinyin_simp.schema.yaml" ]] &&
       grep -qs 'schema: luna_pinyin_simp$' "$dest/build/default.yaml"; then
        if [[ ! -f "$ice" ]]; then
            echo '已保留朙月拼音。雾凇尚未安装，联网后可重跑此脚本。' >&2
            exit 1
        fi
        if [[ -s "$dest/build/rime_ice.schema.yaml" ]] &&
           grep -qs 'schema: rime_ice$' "$dest/build/default.yaml"; then
            echo '已生成朙月和雾凇配置。按 F4 可选择雾凇拼音。'
            exit 0
        fi
    fi
    sleep 1
done
echo '尚未确认 Rime 部署完成，请查看 Fcitx5 的部署通知。' >&2
exit 1
