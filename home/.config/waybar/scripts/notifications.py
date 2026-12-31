"""Shared Mako state for the Waybar bell and notification panel."""
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
import sys

from gi.repository import Gio, GLib, GLibUnix


@dataclass
class Snapshot:
    items: list
    dnd: bool

    def waybar(self):
        count = len(self.items)
        state = "dnd" if self.dnd else "pending" if count else "empty"
        mode = "已开启" if self.dnd else "已关闭"
        return {
            "text": f" {count}" if count else "",
            "alt": state,
            "tooltip": f"通知 {count} 条    勿扰{mode}\n左键查看历史    右键切换勿扰    中键清空",
        }


class Mako:
    def __init__(self):
        self.proxy = Gio.DBusProxy.new_for_bus_sync(
            Gio.BusType.SESSION, Gio.DBusProxyFlags.NONE, None,
            "org.freedesktop.Notifications", "/fr/emersion/Mako", "fr.emersion.Mako")
        self.proxy.set_default_timeout(2000)
        self.path = Path(GLib.get_user_runtime_dir()) / "waybar-notifications.json"

    def watch(self, callback):
        # Mako signals arrivals, expirations and mode changes. History-only removals
        # change the runtime file instead. Coalesce both events for one action.
        self.pending = None

        def refresh():
            self.pending = None
            callback()

        def changed(*_):
            if self.pending is None:
                self.pending = GLib.timeout_add(60, refresh)

        self.handlers = [self.proxy.connect(signal, changed)
                         for signal in ("g-properties-changed", "notify::g-name-owner")]
        self.monitor = Gio.File.new_for_path(str(self.path)).monitor_file(Gio.FileMonitorFlags.NONE)
        self.monitor.connect("changed", changed)
        refresh()

    def stop(self):
        self.monitor.cancel()
        for handler in self.handlers:
            self.proxy.disconnect(handler)
        if self.pending is not None:
            GLib.source_remove(self.pending)

    def hidden(self):
        # Mako can reuse IDs after restart. Scope removals to its unique bus owner.
        try:
            data = json.loads(self.path.read_text())
        except (FileNotFoundError, ValueError):
            return set()
        return set(data["ids"]) if data["owner"] == self.proxy.get_name_owner() else set()

    def entries(self):
        # Read active first so an item expiring between calls is never lost.
        active = {item["id"]: item for item in self.proxy.ListNotifications()}
        history = {item["id"]: item for item in self.proxy.ListHistory()}
        return active, history

    def read(self):
        active, history = self.entries()
        items = history | active
        ids = sorted(items.keys() - self.hidden(), reverse=True)
        return Snapshot([items[key] for key in ids], "dnd" in self.proxy.ListModes())

    def dismiss(self, key=None):
        active, history = self.entries()
        ids = active.keys() | history.keys()
        if key is not None and key not in ids:
            return
        if active and (key is None or key in active):
            target = ["-a"] if key is None else ["-n", str(key)]
            subprocess.run(["makoctl", "dismiss", "-h", *target], check=True, timeout=3)
        # Mako exposes no deletion API for expired entries. Never restore them
        # to the desktop to remove them, and never copy message text to disk.
        removed = ids if key is None else (self.hidden() & ids) | {key}
        data = {"owner": self.proxy.get_name_owner(), "ids": sorted(removed)}
        Gio.File.new_for_path(str(self.path)).replace_contents(
            json.dumps(data).encode(), None, False, Gio.FileCreateFlags.PRIVATE)


def watch():
    loop = GLib.MainLoop()
    mako = Mako()

    def publish():
        try:
            output = mako.read().waybar()
        except (GLib.Error, OSError) as error:
            print(error, file=sys.stderr)
            output = {"text": "", "alt": "offline", "tooltip": "无法读取 Mako 通知"}
        print(json.dumps(output, ensure_ascii=False), flush=True)

    GLibUnix.fd_add_full(GLib.PRIORITY_DEFAULT, sys.stdout.fileno(),
                         GLib.IOCondition.ERR | GLib.IOCondition.HUP, lambda *_: loop.quit())
    mako.watch(publish)
    loop.run()


if __name__ == "__main__":
    if sys.argv[1:] == ["watch"]:
        watch()
    elif sys.argv[1:] == ["clear"]:
        Mako().dismiss()
    else:
        sys.exit("usage: notifications.py watch|clear")
