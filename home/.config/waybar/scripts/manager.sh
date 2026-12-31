#!/usr/bin/env bash
# niri 通过会话总线发布显示器变化，正常运行时阻塞等待，不查询窗口或工作区。
set -u
start_script="${XDG_CONFIG_HOME:-$HOME/.config}/waybar/scripts/start.sh"
display=org.gnome.Mutter.DisplayConfig
state=

refresh() {
    local profile i
    profile=$("$start_script" --profile) || return 1
    [[ $profile != "$state" ]] || return 0

    # Mod+B 手动关闭后，插拔显示器和监听重连均不应重新打开。
    if [[ -n $state ]] && ! pgrep -u "$UID" -x waybar >/dev/null; then
        state=$profile
        return 0
    fi
    if pkill -u "$UID" -x waybar 2>/dev/null; then
        for ((i=0; i<30; i++)); do
            pgrep -u "$UID" -x waybar >/dev/null || break
            sleep 0.1
        done
        (( i < 30 )) || return 1
    fi
    "$start_script" --config "$profile" </dev/null &
    state=$profile
}

# 订阅后先按服务状态同步一次，避免漏掉启动或重连期间的热插拔。
while [[ -z ${NIRI_SOCKET:-} || -S $NIRI_SOCKET ]]; do
    connected=false
    retry=(-t 5)
    while true; do
        if IFS= read -r "${retry[@]}" event; then
            case $event in
                "The name $display is owned by "*) connected=true ;;
                *"$display.MonitorsChanged"*)
                    # 一次插拔可能连续上报多个中间状态，等布局稳定后只查询一次。
                    connected=true
                    retry=(-t 0.25)
                    continue ;;
                "The name $display does not have an owner"*) connected=false ;;
                *) continue ;;
            esac
        elif (( $? <= 128 )); then
            break
        fi
        [[ -z ${NIRI_SOCKET:-} || -S $NIRI_SOCKET ]] || exit 0
        if ! refresh; then
            retry=(-t 5)
        elif ! "$connected"; then
            retry=(-t 60)
        else
            retry=()
        fi
    done < <(LC_ALL=C stdbuf -oL gdbus monitor --session --dest "$display" \
        --object-path /org/gnome/Mutter/DisplayConfig)
    # 总线断开时低频重连，仍可按当前布局恢复。
    [[ -z ${NIRI_SOCKET:-} || -S $NIRI_SOCKET ]] || exit 0
    refresh
    sleep 10
done
