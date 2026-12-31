"""Grouped notification history for the shared Waybar dropdown."""
from html import unescape
import re
import subprocess

from notifications import Mako
from panel import Gtk, Panel, Pango, button, clear


def groups(items):
    grouped = {}
    for item in items:
        app = item.get("app-name") or item.get("desktop-entry") or "其他应用"
        grouped.setdefault(app, []).append(item)
    return grouped.items()


def body_text(body):
    # Strip notification markup before passing plain text to Gtk.Label.
    return unescape(re.sub(r"</?(?:b|i|u|a|img|span)\b[^>]*>", "", body, flags=re.I)).strip()


def label(text, name, lines=1):
    widget = Gtk.Label(label=text, xalign=0, hexpand=True, name=name,
                       max_width_chars=28, ellipsize=Pango.EllipsizeMode.END)
    if lines > 1:
        widget.set_line_wrap(True)
        widget.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        widget.set_lines(lines)
    widget.set_tooltip_text(text)
    return widget


class Notifications(Panel):
    title = "通知中心"
    mako = None
    snapshot = None
    pending = False

    def build(self):
        self.panel.get_style_context().add_class("notifications")
        self.panel.set_size_request(380, -1)
        self.scroll.set_max_content_height(460)
        self.rows.set_spacing(6)
        self.dnd = button("勿扰", self.toggle_dnd)
        self.clear_all = button("清空", lambda: self.run(self.mako.dismiss), "forget")
        for action in (self.dnd, self.clear_all):
            action.set_sensitive(False)
            self.header.add(action)
            action.show()
        self.background(Mako, self.connected)

    def connected(self, mako):
        self.mako = mako
        mako.watch(self.run)

    def closed(self, window):
        if self.mako:
            self.mako.stop()
        super().closed(window)

    def toggle_dnd(self):
        self.run(lambda: subprocess.run(["makoctl", "mode", "-t", "dnd"],
                                        check=True, timeout=3))

    def run(self, action=None):
        if self.busy:
            self.pending = True
            return
        self.busy = True
        self.panel.set_sensitive(False)

        def work():
            if action:
                action()
            return self.mako.read()

        def finish(result):
            self.busy = False
            self.panel.set_sensitive(True)
            if isinstance(result, Exception):
                self.error(result)
            else:
                self.render(result)
            if self.pending:
                self.pending = False
                self.run()

        self.background(work, finish, finish)

    def render(self, snapshot):
        self.status.set_text(f"{len(snapshot.items)} 条")
        self.status.set_tooltip_text(None)
        self.clear_all.set_sensitive(bool(snapshot.items))
        self.dnd.set_sensitive(True)
        self.dnd.set_label("勿扰已开" if snapshot.dnd else "勿扰已关")
        self.dnd.set_name("dnd-on" if snapshot.dnd else "action")
        if self.snapshot and snapshot.items == self.snapshot.items:
            return
        self.snapshot = snapshot
        clear(self.rows)
        if not snapshot.items:
            self.rows.add(Gtk.Label(label="暂无通知", name="detail", margin=24))
        for app, entries in groups(snapshot.items):
            heading = Gtk.Box(spacing=8, name="notification-group")
            icon = entries[0].get("app-icon") or entries[0].get("desktop-entry")
            if not icon or "/" in icon or not Gtk.IconTheme.get_default().has_icon(icon):
                icon = "dialog-information-symbolic"
            heading.add(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON))
            heading.add(label(app, "value"))
            heading.add(Gtk.Label(label=str(len(entries)), name="detail"))
            self.rows.add(heading)
            for entry in entries:
                self.rows.add(self.card(entry))
        self.scroll.show_all()

    def card(self, entry):
        row = Gtk.Box(spacing=6, name="notification-card")
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        row.add(content)
        summary = entry.get("summary", "").strip()
        body = body_text(entry.get("body", ""))
        if summary or not body:
            name = "critical" if entry.get("urgency") == 2 else "summary"
            content.add(label(summary or "通知", name))
        if body:
            content.add(label(body, "message", 4))
        close = Gtk.Button(name="close", valign=Gtk.Align.START)
        close.add(Gtk.Image.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU))
        close.set_tooltip_text("移除此通知")
        close.get_accessible().set_name("移除此通知")
        close.connect("clicked", lambda _: self.run(lambda: self.mako.dismiss(entry["id"])))
        row.add(close)
        return row
