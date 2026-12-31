#!/usr/bin/env bash
set -euo pipefail
config_dir="${XDG_CONFIG_HOME:-$HOME/.config}"
host=$(realpath "$config_dir/niri/host")

select_profile() {
    if [[ ! -f "$host/waybar-dual.jsonc" ]]; then
        printf '%s\n' "$host/waybar.jsonc"
        return
    fi
    # 仅计算一次。查询失败或所有屏幕暂时断开时，管理器保留当前栏并重试。
    niri msg --json outputs | jq -er --arg host "$host" \
        --slurpfile dual "$host/waybar-dual.jsonc" --slurpfile bar "$host/waybar.jsonc" '
        . as $outputs |
        if all($dual[0][]; $outputs[.output].current_mode != null) then
            $host + "/waybar-dual.jsonc"
        elif .[$bar[0].output].current_mode != null then
            $host + "/waybar.jsonc"
        elif any(.[]; .current_mode != null) then
            $host + "/../generic/waybar.jsonc"
        else empty end'
}

case ${1:-} in
    --profile) select_profile; exit ;;
    --config) profile=$2 ;;
    *) profile=$(select_profile) || profile="$host/../generic/waybar.jsonc" ;;
esac
if [[ -n ${NIRI_SOCKET:-} ]]; then
    python3 "$config_dir/waybar/scripts/tray_focus.py" "$$" &
fi
exec waybar -c "$profile" -s "$config_dir/waybar/style.css"
