"""Audio and backlight controls."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import subprocess

from panel import ERRORS, GLib, Gtk, Panel, button, clear, item


def command(*args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=5,
                            env={**os.environ, "LC_ALL": "C.UTF-8"})
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "设备不可用")
    return result.stdout.strip()


def line(name, text):
    box = Gtk.Box(spacing=8, name="metric")
    box.add(Gtk.Label(label=name, xalign=0, hexpand=True))
    box.add(Gtk.Label(label=text, name="value"))
    return box


class Controls(Panel):
    def build(self):
        # Serialize device writes; skip superseded slider positions.
        self.jobs = ThreadPoolExecutor(max_workers=1)
        self.refresh_button(self.reload)
        self.reload()

    def closed(self, window):
        super().closed(window)
        self.jobs.shutdown(wait=False)

    def enqueue(self, work, complete=None):
        def finish(future):
            if self.destroyed or future.cancelled():
                return
            try:
                result = future.result()
            except ERRORS as error:
                self.spinner.stop()
                self.refresh.set_sensitive(True)
                self.rows.set_sensitive(True)
                self.error(error)
            else:
                if complete:
                    complete(result)
        task = self.jobs.submit(work)
        task.add_done_callback(lambda f: GLib.idle_add(finish, f))
        return task

    def reload(self, *args):
        def load():
            if args:
                command(*args)
            return self.read()

        def render(data):
            self.spinner.stop()
            self.refresh.set_sensitive(True)
            self.rows.set_sensitive(True)
            clear(self.rows)
            self.status.set_text("")
            self.status.set_tooltip_text(None)
            self.render(data)
            self.scroll.show_all()

        self.spinner.start()
        self.refresh.set_sensitive(False)
        self.rows.set_sensitive(False)
        self.enqueue(load, render)

    def slider(self, label, value, minimum, make_command):
        header = line(label, f"{value}%")
        self.rows.add(header)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, minimum, max(100, value), 1)
        scale.set_draw_value(False)
        scale.set_value(value)
        pending = None

        def update(widget):
            nonlocal pending
            percent = round(widget.get_value())
            header.get_children()[1].set_text(f"{percent}%")
            if pending:
                pending.cancel()
            pending = self.enqueue(lambda: command(*make_command(percent)))

        scale.connect("value-changed", update)
        self.rows.add(scale)
        return scale


def audio_devices(kind):
    devices = json.loads(command("pactl", "-f", "json", "list", kind + "s"))
    devices = [d for d in devices if not d["name"].endswith(".monitor")]
    default = command("pactl", f"get-default-{kind}") if devices else None
    return default, devices


class Audio(Controls):
    title = "声音"

    def read(self):
        return {kind: audio_devices(kind) for kind in ("sink", "source")}

    def render(self, data):
        for kind, (default, devices) in data.items():
            if kind == "source":
                self.rows.add(Gtk.Separator())
            title, icon = ("输出", "󰕾") if kind == "sink" else ("麦克风", "󰍬")
            current = next((d for d in devices if d["name"] == default), None)
            if current:
                volumes = [v["value"] for v in current["volume"].values()]
                volume = round(100 * max(volumes, default=0) / 65536)
                self.slider(title, volume, 0, lambda v, k=kind, d=default:
                            ("pactl", f"set-{k}-volume", d, f"{v}%"))
                text = "取消静音" if current["mute"] else "静音"
                self.rows.add(button(text, lambda k=kind, d=default:
                                     self.reload("pactl", f"set-{k}-mute", d, "toggle"), "option"))
            else:
                self.rows.add(line(title, "请选择设备" if devices else "无可用设备"))
            for device in devices:
                name = device["name"]
                active = name == default
                option = item(device.get("description") or name, "默认设备" if active else "", icon, active)
                option.set_tooltip_text(name)
                option.connect("clicked", lambda _, k=kind, d=name:
                               self.reload("pactl", f"set-default-{k}", d))
                self.rows.add(option)


class Brightness(Controls):
    title = "屏幕亮度"

    def read(self):
        rows = command("brightnessctl", "--class=backlight", "-m").splitlines()
        if not rows:
            raise RuntimeError("没有可调节的背光设备")
        devices = []
        for row in rows:
            name, _, _, percent, _ = row.split(",", 4)
            devices.append((name, int(percent.rstrip("%"))))
        return devices

    def render(self, data):
        for name, percent in data:
            scale = self.slider("内置屏幕" if len(data) == 1 else name, percent, 1,
                                lambda v, d=name: ("brightnessctl", "--class=backlight",
                                                  "--device", d, "set", f"{v}%"))
            choices = Gtk.Box(spacing=6, homogeneous=True)
            for level in (10, 30, 50, 75, 100):
                choices.add(button(f"{level}%", lambda s=scale, v=level: s.set_value(v), "option"))
            self.rows.add(choices)
