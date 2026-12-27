#!/usr/bin/env bash
# 左键只切换当前无线设备，右键菜单负责选网。
set -euo pipefail
export LC_ALL=C
rows=$(nmcli --colors no -t -f DEVICE,TYPE,STATE device status)
device=
while IFS=: read -r name type state; do
    [[ $type == wifi ]] || continue
    if [[ $state == connected ]]; then
        nmcli device disconnect "$name"
        notify-send "Wi-Fi" "Disconnected"
        exit 0
    fi
    if [[ $state == disconnected && -z $device ]]; then
        device=$name
    fi
done <<< "$rows"

if [[ -n $device ]]; then
    nmcli device connect "$device"
    notify-send "Wi-Fi" "Connected"
else
    notify-send "Wi-Fi" "没有可用的无线设备，请检查无线开关"
    exit 1
fi
