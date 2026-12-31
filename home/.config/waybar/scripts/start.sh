#!/usr/bin/env bash
set -euo pipefail
config_dir="${XDG_CONFIG_HOME:-$HOME/.config}"
host=$(realpath "$config_dir/niri/host")
profile="$host/waybar.jsonc"

# 只有指定的两台显示器都在工作时才用精简副栏。
if [[ -f "$host/waybar-dual.jsonc" ]]; then
    outputs=$(niri msg --json outputs 2>/dev/null || echo '{}')
    if jq -e --slurpfile bars "$host/waybar-dual.jsonc" '
        . as $outputs | all($bars[0][]; $outputs[.output].current_mode != null)
    ' <<< "$outputs" >/dev/null; then
        profile="$host/waybar-dual.jsonc"
    elif ! jq -e --slurpfile bar "$profile" '.[$bar[0].output].current_mode != null' <<< "$outputs" >/dev/null; then
        profile="$host/../generic/waybar.jsonc"
    fi
fi
if [[ ${1:-} == --profile ]]; then
    printf '%s\n' "$profile"
    exit 0
fi
if [[ -n ${NIRI_SOCKET:-} ]]; then
    python3 "$config_dir/waybar/scripts/tray_focus.py" "$$" &
fi
exec waybar -c "$profile" -s "$config_dir/waybar/style.css"
