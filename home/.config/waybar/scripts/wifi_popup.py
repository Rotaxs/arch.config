#!/usr/bin/env python3
"""Waybar Wi-Fi dropdown. Keep network selection and password entry in one panel."""
from dataclasses import replace
import subprocess
from threading import Thread

from panel import Gdk, GLib, Gtk, Panel, Pango, item
import wifi_nm as wifi
from wifi_profiles import profiles_for

ERRORS = (OSError, RuntimeError, subprocess.SubprocessError)


def scan(enable=False, on_cached=None):
    if enable:
        wifi.nm("radio", "wifi", "on")
    if wifi.nm("radio", "wifi") != "enabled":
        return None, []
    interface = wifi.devices()
    if on_cached:
        try:
            cached = wifi.networks(interface, rescan=False)
        except ERRORS:
            # A cache miss must not prevent a fresh scan.
            cached = []
        if cached:
            on_cached(interface, cached)
    return interface, wifi.networks(interface, rescan=True)


def network_button(ap):
    signal = ap["signal"]
    icon = ("󰤯", "󰤟", "󰤢", "󰤥", "󰤨")[min(signal // 20, 4)]
    security = ap["security"] if ap["security"] not in ("", "--") else "开放网络"
    state = "已连接 · " if ap["active"] else ""
    button = item(wifi.label(ap["ssid"]), state + security, icon, ap["active"])
    button.get_child().add(Gtk.Label(label=f"{signal}%"))
    return button


class Popup(Panel):
    title = "Wi-Fi"

    def __init__(self):
        self.form = None
        self.menu_button = None
        self.deferred = None
        self.busy = False
        self.displayed = None

    def build(self):
        self.refresh_button(self.start_scan)
        self.start_scan()

    def closed(self, window):
        super().closed(window)
        self.form = None
        self.menu_button = None

    def escape(self):
        if self.form is not None and not self.busy:
            self.cancel()
            return True
        return False

    def start_scan(self, enable=False):
        self.refresh.set_sensitive(False)
        # Only disable the power button. Existing networks remain selectable.
        if not self.displayed:
            self.rows.set_sensitive(False)
        self.status.set_tooltip_text(None)
        self.status.set_text("正在扫描…")
        self.spinner.start()
        Thread(target=self.worker, args=(enable, not self.displayed), daemon=True).start()

    def worker(self, enable, read_cache):
        def publish_cache(interface, aps):
            GLib.idle_add(self.show_networks, interface, aps)

        try:
            interface, aps = scan(enable, publish_cache if read_cache else None)
        except ERRORS as error:
            GLib.idle_add(self.show_results, None, [], str(error))
        else:
            GLib.idle_add(self.show_results, interface, aps)

    def show_results(self, interface, aps, error=None):
        if self.destroyed:
            return
        self.spinner.stop()
        self.refresh.set_sensitive(True)
        if not self.busy:
            self.rows.set_sensitive(True)
        self.status.set_tooltip_text(error)
        if error is not None:
            self.status.set_text("刷新失败，保留原列表" if self.displayed else "扫描失败，请重试")
            return
        if interface is None:
            self.status.set_text("已关闭")
        else:
            self.status.set_text(f"{len(aps)} 个网络" if aps else "未发现附近网络")
        self.show_networks(interface, aps)

    def show_networks(self, interface, aps):
        if self.destroyed:
            return
        # Keep the selected row and its entry intact during a background scan.
        if self.form is not None:
            self.deferred = (interface, aps)
            return
        self.rows.set_sensitive(True)
        if self.displayed == (interface, aps):
            return
        self.displayed = (interface, aps) if aps else None
        for child in self.rows.get_children():
            child.destroy()
        if interface is None:
            enable = Gtk.Button(label="开启 Wi-Fi")
            enable.connect("clicked", lambda _: self.start_scan(enable=True))
            self.rows.add(enable)
        else:
            for ap in aps:
                button = network_button(ap)
                button.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
                button.connect("button-press-event", self.context_menu, interface, ap)
                button.connect("clicked", self.choose, interface, ap)
                self.rows.add(button)
        self.scroll.show_all()
        self.scroll.set_visible(bool(self.rows.get_children()))

    def choose(self, button, interface, ap):
        if self.busy:
            return
        if ap["active"]:
            self.window.destroy()
            return
        form = self.open_form(button)
        Thread(target=self.lookup, args=(form, interface, ap), daemon=True).start()

    def open_form(self, button, *, settings=False):
        if self.form is not None:
            self.form.destroy()
        self.menu_button = button if settings else None
        form = self.form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, name="login")
        self.message = Gtk.Label(label="正在读取网络配置…", xalign=0, wrap=True, max_width_chars=24)
        form.add(self.message)
        self.rows.add(form)
        self.rows.reorder_child(form, self.rows.get_children().index(button) + 1)
        form.show_all()
        return form

    def context_menu(self, button, event, interface, ap):
        if event.button != Gdk.BUTTON_SECONDARY:
            return False
        if self.busy or event.type != Gdk.EventType.BUTTON_PRESS:
            return True
        if self.menu_button is button:
            self.cancel()
            return True
        form = self.open_form(button, settings=True)

        def read_profiles():
            try:
                profiles = profiles_for(interface, ap)
            except (GLib.Error, RuntimeError) as error:
                GLib.idle_add(self.settings_error, form, str(error))
            else:
                GLib.idle_add(self.settings, form, ap, profiles)

        Thread(target=read_profiles, daemon=True).start()
        return True

    def settings_error(self, form, error):
        if self.form is not form:
            return
        self.busy = False
        self.rows.set_sensitive(True)
        self.cancel()
        self.status.set_text("操作失败，请重试")
        self.status.set_tooltip_text(error)

    def settings(self, form, ap, profiles, index=0):
        if self.form is not form:
            return
        for child in form.get_children():
            child.destroy()
        if not profiles:
            form.add(Gtk.Label(label="尚未保存此网络，请先左键连接", xalign=0))
        else:
            if len(profiles) > 1:
                picker = Gtk.ComboBoxText()
                for item in profiles:
                    state = "当前 · " if item.active else ""
                    picker.append_text(f"{state}{wifi.label(item.name)[:16]} · {item.uuid[:8]}")
                picker.set_active(index)

                def select_profile(box):
                    selected = box.get_active()
                    if selected >= 0 and selected != index:
                        self.settings(form, ap, profiles, selected)

                picker.connect("changed", select_profile)
                form.add(picker)
            profile = profiles[index]
            line = Gtk.Box(spacing=8)
            line.add(Gtk.Label(label="自动连接", xalign=0, hexpand=True))
            toggle = Gtk.Switch(active=profile.automatic)
            toggle.connect("notify::active", lambda switch, _: self.change_profile(
                form, profiles, index, "auto", switch.get_active()))
            line.add(toggle)
            form.add(line)
            actions = Gtk.Box(spacing=4, halign=Gtk.Align.END)
            if profile.active:
                disconnect = Gtk.Button(label="断开连接")
                disconnect.connect("clicked", lambda _: self.change_profile(
                    form, profiles, index, "down"))
                actions.add(disconnect)
            forget = Gtk.Button(label="遗忘网络", name="forget")
            forget.connect("clicked", lambda _: self.confirm_forget(form, ap, profiles, index))
            actions.add(forget)
            form.add(actions)
        form.show_all()
        self.reveal_form(form)

    def confirm_forget(self, form, ap, profiles, index):
        profile = profiles[index]
        for child in form.get_children():
            child.destroy()
        target = f"“{wifi.label(ap['ssid'])}”"
        if len(profiles) > 1:
            target += f" 的配置“{wifi.label(profile.name)}”({profile.uuid[:8]})"
        warning = "当前连接会断开，" if profile.active else ""
        form.add(Gtk.Label(label=f"遗忘{target}？{warning}将删除保存的配置和密码。",
                           xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=26))
        actions = Gtk.Box(spacing=6, halign=Gtk.Align.END)
        back = Gtk.Button(label="取消")
        back.connect("clicked", lambda _: self.settings(form, ap, profiles, index))
        actions.add(back)
        confirm = Gtk.Button(label="确认遗忘", name="forget")
        confirm.connect("clicked", lambda _: self.change_profile(form, profiles, index, "delete"))
        actions.add(confirm)
        form.add(actions)
        form.show_all()
        back.grab_focus()
        self.reveal_form(form)

    def change_profile(self, form, profiles, index, action, automatic=None):
        if self.form is not form or self.busy:
            return
        profile = profiles[index]
        if action == "auto":
            if automatic == profile.automatic:
                return
            args = ("modify", "uuid", profile.uuid, "connection.autoconnect",
                    "yes" if automatic else "no")
        elif action in ("delete", "down"):
            args = (action, "uuid", profile.uuid)
        else:
            raise ValueError(action)
        self.busy = True
        self.rows.set_sensitive(False)

        def done():
            if self.form is not form:
                return
            self.busy = False
            self.rows.set_sensitive(True)
            if action == "auto":
                profiles[index] = replace(profile, automatic=automatic)
                self.status.set_text("已开启自动连接" if automatic else "已关闭自动连接")
            else:
                # Drop cached connection indicators after deleting or disconnecting.
                self.window.destroy()

        def apply_change():
            try:
                wifi.nm("connection", *args)
            except ERRORS as error:
                GLib.idle_add(self.settings_error, form, str(error))
            else:
                GLib.idle_add(done)

        Thread(target=apply_change, daemon=False).start()

    def lookup(self, form, interface, ap):
        try:
            uuid = wifi.saved_profile(ap["ssid"])
            prompt = wifi.needs_password(ap, uuid)
        except ERRORS as error:
            GLib.idle_add(self.lookup_failed, form, str(error))
        else:
            GLib.idle_add(self.ready, form, interface, ap, uuid, prompt)

    def lookup_failed(self, form, error):
        if self.form is form:
            self.cancel()
            self.status.set_text("无法连接，请查看提示")
            self.status.set_tooltip_text(error)
            wifi.notify(error[:300])

    def ready(self, form, interface, ap, uuid, prompt):
        # A different network may have been selected while nmcli was running.
        if self.form is not form:
            return
        if not prompt:
            self.submit(form, interface, ap, uuid)
            return
        self.message.hide()
        entry = Gtk.Entry(placeholder_text="输入 Wi-Fi 密码", visibility=False,
                          input_purpose=Gtk.InputPurpose.PASSWORD, truncate_multiline=True)
        form.add(entry)
        actions = Gtk.Box(spacing=6, halign=Gtk.Align.END)
        cancel = Gtk.Button(label="取消")
        cancel.connect("clicked", lambda _: self.cancel())
        actions.add(cancel)
        submit = Gtk.Button(label="连接", name="join", sensitive=False)
        entry.connect("changed", lambda field: submit.set_sensitive(bool(field.get_text())))
        entry.connect("activate", lambda _: submit.clicked())
        submit.connect("clicked", lambda _: self.submit(form, interface, ap, uuid, entry))
        actions.add(submit)
        form.add(actions)
        entry.show()
        actions.show_all()
        entry.grab_focus()
        self.reveal_form(form)

    def cancel(self):
        self.form.destroy()
        self.form = None
        self.menu_button = None
        if self.deferred is not None:
            result, self.deferred = self.deferred, None
            self.show_networks(*result)

    def submit(self, form, interface, ap, uuid, entry=None):
        if self.form is not form or self.busy:
            return
        value = entry.get_text() if entry is not None else None
        if value == "":
            return
        self.busy = True
        self.rows.set_sensitive(False)
        self.message.set_text("正在连接…")
        self.message.show()
        if entry is not None:
            entry.set_text("")

        def join():
            try:
                wifi.activate(interface, ap, uuid, value)
            except ERRORS:
                GLib.idle_add(self.finished, form, entry, False)
            else:
                GLib.idle_add(self.finished, form, entry, True)

        Thread(target=join, daemon=False).start()

    def finished(self, form, entry, success):
        if self.form is not form:
            return
        self.busy = False
        if success:
            self.window.destroy()
        else:
            self.rows.set_sensitive(True)
            if entry is not None:
                self.message.set_text("连接失败，请检查密码后重试")
                entry.grab_focus()
            else:
                self.cancel()
                self.status.set_text("连接失败，请重试")
