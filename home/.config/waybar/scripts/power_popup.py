"""Session actions. Keep the display wake and backlight restoration logic."""
import os
import re
import subprocess
import time
from pathlib import Path
from threading import Thread

from panel import CONFIG, Gtk, Panel, button, clear

LOCK_CONFIG = CONFIG / "hypr/hyprlock.conf"
ACTIONS = [
    ("关机", "system-shutdown-symbolic", ["systemctl", "poweroff"]),
    ("重启", "system-reboot-symbolic", ["systemctl", "reboot"]),
    ("注销", "system-log-out-symbolic", ["niri", "msg", "action", "quit", "--skip-confirmation"]),
    ("锁屏", "system-lock-screen-symbolic", ["hyprlock", "--config", str(LOCK_CONFIG)]),
    ("熄屏", "video-display-symbolic", ["niri", "msg", "action", "power-off-monitors"]),
]
BACKLIGHT = Path("/sys/class/backlight")
DRM = Path("/sys/class/drm")


def run(command):
    subprocess.run(command, check=True, text=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def monitor_state(connector):
    try:
        if (connector / "status").read_text().strip() != "connected":
            return None
        return (connector / "dpms").read_text().strip()
    except FileNotFoundError:
        return None


def screen_off():
    # Read raw values: saving rounded percentages loses brightness precision.
    saved = [(device.name, int((device / "brightness").read_text()))
             for device in sorted(BACKLIGHT.iterdir())
             if (device / "brightness").is_file()]
    monitors = [connector for connector in DRM.glob("card*-*")
                if monitor_state(connector) == "On"]
    if saved and not monitors:
        raise RuntimeError("无法读取显示器电源状态，未执行熄屏")
    run(["niri", "msg", "action", "power-off-monitors"])
    if not saved:
        return
    # Wait for the off transition before accepting a wake event.
    deadline = time.monotonic() + 5
    while not any(monitor_state(connector) == "Off" for connector in monitors):
        if time.monotonic() >= deadline:
            raise RuntimeError("未检测到熄屏状态，请检查显示器是否已重新点亮")
        time.sleep(0.1)
    while any(monitor_state(connector) not in ("On", None) for connector in monitors):
        # Exit with the compositor session rather than leaving a stale watcher.
        socket = os.environ.get("NIRI_SOCKET")
        if socket and not Path(socket).exists():
            return
        time.sleep(0.25)
    # Let the panel's wake transition finish before restoring its backlight.
    time.sleep(0.2)
    for name, value in saved:
        if (BACKLIGHT / name).exists():
            run(["brightnessctl", "--class=backlight", "--device", name,
                 "set", str(value)])


def execute(name, args):
    try:
        if name == "熄屏":
            screen_off()
        else:
            run(args)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        detail = getattr(error, "stderr", None) or str(error)
        detail = re.sub(r"\x1b\[[0-9;]*m", "", detail).strip()
        subprocess.run(["notify-send", "电源操作失败", detail[-500:]], check=False)


class Power(Panel):
    title = "电源"
    confirming = False

    def build(self):
        self.confirming = False
        self.header.hide()
        self.panel.set_size_request(374, -1)
        clear(self.rows)
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, homogeneous=True,
                          spacing=8, name="power-actions")
        for name, icon, args in ACTIONS:
            tile = Gtk.Button(name="shutdown" if name == "关机" else "power-action")
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7,
                              valign=Gtk.Align.CENTER)
            image = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.DIALOG)
            image.set_pixel_size(32)
            content.add(image)
            content.add(Gtk.Label(label=name))
            tile.add(content)
            tile.get_accessible().set_name(name)
            tile.connect("clicked", self.select, name, args)
            actions.add(tile)
        self.rows.add(actions)
        self.scroll.show_all()

    def escape(self):
        if self.confirming:
            self.build()
            return True
        return False

    def select(self, _button, name, args):
        if name not in ("关机", "重启", "注销"):
            self.perform(name, args)
            return
        self.confirming = True
        clear(self.rows)
        self.rows.add(Gtk.Label(label=f"确认{name}？请先保存正在编辑的内容。", margin=10))
        back = button("取消", self.build, "option")
        actions = Gtk.Box(homogeneous=True, spacing=8)
        actions.add(back)
        actions.add(button("确认" + name, lambda: self.perform(name, args), "forget"))
        self.rows.add(actions)
        self.scroll.show_all()
        back.grab_focus()

    def perform(self, name, args):
        self.window.destroy()
        Thread(target=execute, args=(name, args), daemon=False).start()
