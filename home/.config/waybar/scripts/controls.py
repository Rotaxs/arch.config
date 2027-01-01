"""Calendar, audio and backlight controls."""
from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import json
import os
import subprocess

from panel import ERRORS, GLib, Gtk, Panel, Pango, button, clear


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


class Calendar(Panel):
    title = "日历"

    def build(self):
        self.panel.set_halign(Gtk.Align.CENTER)
        self.panel.set_margin_end(0)
        self.calendar = Gtk.Calendar(show_heading=False, show_week_numbers=False)
        nav = Gtk.Box(name="calendar-nav", homogeneous=True, spacing=16)
        self.year_label = self.selector(nav, "年", 12)
        self.month_label = self.selector(nav, "月", 1)
        self.panel.add(nav)
        nav.show_all()
        self.panel.add(self.calendar)
        today = button("今天", self.go_today)
        self.header.add(today)
        today.show()
        self.go_today()
        self.calendar.connect("month-changed", self.update_month)
        self.update_month(self.calendar)
        self.calendar.show()
        self.calendar.grab_focus()

    def selector(self, nav, unit, step):
        group = Gtk.Box(spacing=4)
        nav.add(group)
        label = Gtk.Label(hexpand=True)
        group.add(self.arrow("go-previous-symbolic", "上一" + unit, -step))
        group.add(label)
        group.add(self.arrow("go-next-symbolic", "下一" + unit, step))
        return label

    def arrow(self, icon, description, delta):
        image = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
        image.set_pixel_size(22)
        arrow = Gtk.Button()
        arrow.add(image)
        arrow.get_accessible().set_name(description)
        arrow.connect("clicked", lambda _: self.shift_month(delta))
        return arrow

    def shift_month(self, delta):
        year, month, day = self.calendar.get_date()
        year, month = divmod(year * 12 + month + delta, 12)
        if 1 <= year <= 9999:
            self.calendar.select_month(month, year)
            self.calendar.select_day(min(day, monthrange(year, month + 1)[1]))

    def update_month(self, calendar):
        # GTK numbers months from zero. Marks persist when browsing months.
        year, month, _ = calendar.get_date()
        self.year_label.set_text(f"{year}年")
        self.month_label.set_text(f"{month + 1}月")
        today = date.today()
        calendar.clear_marks()
        if (year, month + 1) == (today.year, today.month):
            calendar.mark_day(today.day)

    def go_today(self):
        today = date.today()
        self.calendar.select_month(today.month - 1, today.year)
        self.calendar.select_day(today.day)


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


def volume_percent(device):
    volumes = [v["value"] for v in device["volume"].values()]
    return round(100 * max(volumes, default=0) / 65536)


def audio_devices(kind):
    devices = json.loads(command("pactl", "-f", "json", "list", kind + "s"))
    devices = [d for d in devices if not d["name"].endswith(".monitor")]
    default = command("pactl", f"get-default-{kind}") if devices else None
    return default, devices


class Audio(Controls):
    title = "声音"
    expanded = None

    def read(self):
        return {kind: audio_devices(kind) for kind in ("sink", "source")}

    def render(self, data):
        self.expanded = None
        for kind, (default, devices) in data.items():
            if kind == "source":
                self.rows.add(Gtk.Separator())
            title, icon = ("输出", "󰕾") if kind == "sink" else ("麦克风", "󰍬")
            current = next((d for d in devices if d["name"] == default), None)
            if current:
                self.slider(title, volume_percent(current), 0, lambda v, k=kind, d=default:
                            ("pactl", f"set-{k}-volume", d, f"{v}%"))
                text = "取消静音" if current["mute"] else "静音"
                self.rows.add(button(text, lambda k=kind, d=default:
                                     self.reload("pactl", f"set-{k}-mute", d, "toggle"), "option"))
            elif not devices:
                self.rows.add(line(title, "无可用设备"))
                continue
            self.device_selector(kind, title, icon, current, devices)

    def device_selector(self, kind, title, icon, current, devices):
        def label(device):
            name = device["name"]
            text = device.get("description") or name
            return Gtk.Label(label=text, xalign=0, hexpand=True, max_width_chars=26,
                             ellipsize=Pango.EllipsizeMode.MIDDLE,
                             tooltip_text=f"{text}\n{name}" if text != name else text)

        row = Gtk.Box(spacing=8)
        row.add(Gtk.Label(label=icon, name="signal"))
        row.add(label(current) if current else Gtk.Label(label=f"选择{title}", xalign=0, hexpand=True))
        choices = [device for device in devices if device is not current]
        if not choices:
            row.set_name("metric")
            self.rows.add(row)
            return

        selector = Gtk.ToggleButton(name="option")
        selector.add(row)
        arrow = Gtk.Image.new_from_icon_name("pan-down-symbolic", Gtk.IconSize.BUTTON)
        row.add(arrow)
        self.rows.add(selector)

        def select(_, name):
            selector.set_active(False)
            self.reload("pactl", f"set-default-{kind}", name)

        menu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, no_show_all=True)
        self.rows.add(menu)
        for device in choices:
            option = Gtk.Button()
            option.add(label(device))
            option.connect("clicked", select, device["name"])
            menu.add(option)
            option.show_all()

        def toggle(widget):
            opened = widget.get_active()
            if opened and self.expanded:
                self.expanded.set_active(False)
            self.expanded = widget if opened else None
            arrow.set_from_icon_name("pan-up-symbolic" if opened else "pan-down-symbolic",
                                     Gtk.IconSize.BUTTON)
            if opened:
                self.reveal_form(menu)
            menu.set_visible(opened)

        selector.connect("toggled", toggle)

    def escape(self):
        if self.expanded:
            self.expanded.set_active(False)
            return True
        return False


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
