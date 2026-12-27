#!/usr/bin/env bash
# 由 Niri 首次启动时调用，之后只响应显式运行。
set -euo pipefail
state="${XDG_STATE_HOME:-$HOME/.local/state}/arch-config"
pending="$state/session-pending"
if [[ ${1:-} == --pending ]]; then
    [[ -f $pending ]] || exit 0
    exec >>"$state/session.log" 2>&1
fi
[[ -n ${WAYLAND_DISPLAY:-} && -n ${DBUS_SESSION_BUS_ADDRESS:-} ]] || {
    echo '请在 Niri 图形会话的终端中运行。' >&2
    exit 1
}
cd -- "$(dirname -- "$(realpath -- "${BASH_SOURCE[0]}")")/.."
umask 077
mkdir -p -- "$state"
backup=$(mktemp -d "$state/session.XXXXXXXX")
echo "桌面偏好备份 $backup"
schema=org.gnome.desktop.interface
get_setting() {
    sed -n "s/^$1 = //p" home/.config/gtk-3.0/settings.ini
}
for key in color-scheme gtk-theme icon-theme cursor-theme font-name; do
    gsettings get "$schema" "$key" > "$backup/$key"
done
gsettings set "$schema" color-scheme prefer-dark
gsettings set "$schema" gtk-theme "$(get_setting gtk-theme-name)"
gsettings set "$schema" icon-theme "$(get_setting gtk-icon-theme-name)"
gsettings set "$schema" cursor-theme "$(get_setting gtk-cursor-theme-name)"
gsettings set "$schema" font-name "$(get_setting gtk-font-name)"
if command -v bennu >/dev/null; then
    if [[ -f $HOME/.config/mimeapps.list ]]; then
        cp -a -- "$HOME/.config/mimeapps.list" "$backup/"
    fi
    xdg-mime default bennu.desktop inode/directory
fi
# 等待 XDG 自动启动的 Fcitx5，不启动第二个实例。
for ((i=0; i<30; i++)); do
    if fcitx5-remote >/dev/null 2>&1; then
        bash scripts/setup-fcitx5.sh --reload-only
        rm -f -- "$pending"
        exit 0
    fi
    sleep 1
done
echo 'Fcitx5 尚未就绪，请在登录后重新运行 bash scripts/session.sh。' >&2
exit 1
