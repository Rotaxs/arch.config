#!/usr/bin/env bash

# Skip peripheral batteries and leave the label empty on desktops.
for battery in /sys/class/power_supply/BAT*; do
    [[ -r "$battery/capacity" && -r "$battery/status" ]] || continue
    [[ ! -e "$battery/scope" || $(<"$battery/scope") != Device ]] || continue
    read -r capacity < "$battery/capacity" || continue
    read -r status < "$battery/status" || continue
    case "$status" in
        Charging)       state="充电中" ;;
        Full)           state="已充满" ;;
        "Not charging") state="未充电" ;;
        Discharging)    state="电池供电" ;;
        *)              state="电量" ;;
    esac
    printf '%s  %s%%\n' "$state" "$capacity"
    break
done
