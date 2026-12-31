"""Focus the corresponding application on niri after Waybar sends a native tray activation."""
import json
import os
from pathlib import Path
import subprocess
import sys

from gi.repository import Gio, GLib, GLibUnix

DBUS = "org.freedesktop.DBus"
SNI = "org.kde.StatusNotifierItem"
MATCH = f"type='method_call',interface='{SNI}',member='Activate'"


def app_key(value):
    return (value or "").strip().casefold().removesuffix(".desktop")


def main_window(windows, pid, names):
    # 先按托盘所属进程匹配。独立托盘进程只能通过完整应用标识回退。
    candidates = [w for w in windows if w.get("pid") == pid]
    if not candidates:
        candidates = [w for w in windows if app_key(w.get("app_id")) in names]
        if len({w.get("pid") for w in candidates}) > 1:
            return None  # 多个独立实例，无法确认属于哪个托盘

    def priority(w):
        title = app_key(w.get("title"))
        app = app_key(w.get("app_id"))
        main = bool(title) and (title == app or title in names)
        if app in {"wechat", "weixin", "com.tencent.wechat", "com.tencent.weixin"}:
            main = title in {"微信", "wechat", "weixin"}
        return (main, not w.get("is_floating"), bool(w.get("is_focused")), -w["id"])

    return max(candidates, default=None, key=priority)


def process_id(bus, name):
    return bus.call_sync(DBUS, "/org/freedesktop/DBus", DBUS, "GetConnectionUnixProcessID",
                         GLib.Variant("(s)", (name,)), None, Gio.DBusCallFlags.NONE, 1000).unpack()[0]


def app_names(bus, destination, path, pid):
    names = set()
    try:
        executable = app_key(Path(os.readlink(f"/proc/{pid}/exe")).name)
        if executable not in {"electron", "python", "python3", "java", "node"}:
            names.add(executable)
    except OSError:
        pass
    try:
        item_id = bus.call_sync(destination, path, "org.freedesktop.DBus.Properties", "Get",
                                GLib.Variant("(ss)", (SNI, "Id")), None,
                                Gio.DBusCallFlags.NO_AUTO_START, 250).unpack()[0]
        names.add(app_key(item_id))
    except GLib.Error:
        pass  # A slow or missing tray property must not prevent PID matching.
    names.discard("")
    return names


class TrayFocus:
    def __init__(self, bar_pid):
        self.bar_pid = bar_pid
        self.pending = None

    def activated(self, sender, destination, path):
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION)
            if process_id(bus, sender) != self.bar_pid:
                return
            if self.pending is not None:
                GLib.source_remove(self.pending)
                self.pending = None
            pid = process_id(bus, destination)
            names = app_names(bus, destination, path, pid)
            if "fcitx5" in names:
                return  # 输入法图标只切换输入状态。
            self.pending = GLib.timeout_add(60, self.focus, pid, names)
        except GLib.Error:
            # An app can quit between activation and the PID lookup.
            pass

    def focus(self, pid, names, retries=6):
        self.pending = None
        try:
            windows = subprocess.check_output(["niri", "msg", "--json", "windows"], timeout=1)
            window = main_window(json.loads(windows), pid, names)
            if window is None:
                # 由应用自行恢复隐藏窗口，只在点击后短暂等待，不重复启动应用。
                if retries:
                    self.pending = GLib.timeout_add(120, self.focus, pid, names, retries - 1)
            elif not window.get("is_focused"):
                subprocess.run(["niri", "msg", "action", "focus-window", "--id", str(window["id"])],
                               timeout=1, check=True)
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            print(f"tray-focus: {exc}", file=sys.stderr)
        return GLib.SOURCE_REMOVE


def on_message(connection, message, incoming, handler):
    if (incoming and message.get_message_type() == Gio.DBusMessageType.METHOD_CALL
            and message.get_interface() == SNI and message.get_member() == "Activate"
            and message.get_sender() and message.get_destination()):
        GLib.idle_add(handler.activated, message.get_sender(), message.get_destination(), message.get_path())
        return None
    return message


def watch(bar_pid):
    loop = GLib.MainLoop()
    # start.sh execs Waybar, so its PID stays valid until the bar exits or restarts.
    fd = os.pidfd_open(bar_pid)
    GLibUnix.fd_add_full(GLib.PRIORITY_DEFAULT, fd, GLib.IOCondition.IN, lambda *_: loop.quit())
    address = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
    flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
    monitor = Gio.DBusConnection.new_for_address_sync(address, flags, None, None)
    monitor.connect("closed", lambda *_: loop.quit())
    monitor.add_filter(on_message, TrayFocus(bar_pid))
    # A dedicated, read-only connection receives only tray Activate calls.
    monitor.call_sync(DBUS, "/org/freedesktop/DBus", DBUS + ".Monitoring", "BecomeMonitor",
                      GLib.Variant("(asu)", ([MATCH], 0)), None, Gio.DBusCallFlags.NONE, 2000)
    loop.run()


if __name__ == "__main__":
    try:
        watch(int(sys.argv[1]))
    except (GLib.Error, OSError) as error:
        sys.exit(f"tray-focus: {error}")
