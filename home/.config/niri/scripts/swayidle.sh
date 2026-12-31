#!/usr/bin/env bash
set -u
state="${XDG_RUNTIME_DIR:?}/niri-idle-${WAYLAND_DISPLAY:-default}"

# 每个超时点重新判断，插拔电源后无需重启。检测失败时沿用接电策略。
on_battery() {
    [[ $(LC_ALL=C systemd-ac-power --verbose) == no ]]
}

dim() {
    local device class value percent max target
    [[ ! -e $state.brightness ]] || return 0
    IFS=, read -r device class value percent max < <(brightnessctl --class=backlight -m) || return 0
    # 至多降到 20%，原本较暗时减半，保留至少 5%，不主动调亮。
    target=$((value / 2))
    (( target > max / 5 )) && target=$((max / 5))
    (( target < max / 20 )) && target=$((max / 20))
    (( target > 0 && target < value )) || return 0
    printf '%s %s\n' "$device" "$value" > "$state.brightness" || return 1
    brightnessctl -q --class=backlight --device="$device" set "$target"
}

screen_off() {
    [[ -e $state.off ]] || { niri msg action power-off-monitors && touch "$state.off"; }
}

resume() {
    local device value
    if [[ -e $state.off ]]; then
        niri msg action power-on-monitors && rm -f "$state.off"
    fi
    if [[ -s $state.brightness ]]; then
        read -r device value < "$state.brightness"
        brightnessctl -q --class=backlight --device="$device" set "$value" && rm -f "$state.brightness"
    fi
}

locked() {
    [[ $(loginctl show-session "${XDG_SESSION_ID:-auto}" -p LockedHint --value) == yes ]]
}

lock() {
    local i
    locked && return 0
    # -w 要等到锁屏就绪，但不能等到解锁，否则后续熄屏和挂起都不会执行。
    if ! pgrep -u "$UID" -x hyprlock >/dev/null; then
        hyprlock --grace 0 </dev/null &
    fi
    for ((i=0; i<30; i++)); do
        sleep 0.1
        locked && return 0
    done
    echo "未确认会话已锁定，跳过自动熄屏或挂起" >&2
    return 1
}

case ${1:-} in
    dim)          if on_battery; then dim; fi ;;
    battery-lock) if on_battery; then lock; fi ;;
    lock-or-off)
        lock || exit 1
        if on_battery; then screen_off; fi ;;
    off-or-suspend)
        lock || exit 1
        if on_battery; then
            systemctl --check-inhibitors=yes --no-block suspend
        else
            screen_off
        fi ;;
    lock)   lock ;;
    resume) resume ;;
    '')
        if ! command -v swayidle >/dev/null; then
            notify-send '自动锁屏未启用' '请安装 swayidle 后重新登录 niri'
            exit 1
        fi
        # 使用 Wayland 空闲通知，遵守播放器和 Waybar 演示模式的空闲抑制请求。
        export IDLE_SCRIPT="${BASH_SOURCE[0]}"
        resume
        exec swayidle -w \
            timeout 180  '"$IDLE_SCRIPT" dim' resume '"$IDLE_SCRIPT" resume' \
            timeout 300  '"$IDLE_SCRIPT" battery-lock' \
            timeout 600  '"$IDLE_SCRIPT" lock-or-off' \
            timeout 1200 '"$IDLE_SCRIPT" off-or-suspend' \
            lock '"$IDLE_SCRIPT" lock' before-sleep '"$IDLE_SCRIPT" lock' \
            after-resume '"$IDLE_SCRIPT" resume' ;;
    *) exit 2 ;;
esac
