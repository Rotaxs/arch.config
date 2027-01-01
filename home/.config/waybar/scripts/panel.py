"""Shared GTK layer-shell window and widgets for the Waybar control group."""
from pathlib import Path
from threading import Thread
import subprocess

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gdk, GLib, Gtk, GtkLayerShell as Layer, Pango

CONFIG = Path(__file__).resolve().parents[2]
ERRORS = (OSError, RuntimeError, ValueError, subprocess.SubprocessError, GLib.Error)
EDGE_GAP = 10
BAR_INSET = 8  # 4px bar padding + 4px outer capsule margin in style.css.


def clear(box):
    for widget in box.get_children():
        widget.destroy()


def button(text, callback, name="action"):
    widget = Gtk.Button(label=text, name=name)
    widget.connect("clicked", lambda _: callback())
    return widget


def item(title, detail, icon, active=False):
    widget = Gtk.Button(name="connected" if active else "item")
    row = Gtk.Box(spacing=12)
    widget.add(row)
    row.add(Gtk.Label(label=icon, name="signal"))
    details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
    for text, name in ((title, "name"), (detail, "detail")):
        if text:
            details.add(Gtk.Label(label=text, xalign=0, name=name, max_width_chars=26,
                                  ellipsize=Pango.EllipsizeMode.END))
    row.add(details)
    return widget


class Panel:
    title = ""
    destroyed = False
    busy = False

    def open(self, app):
        window = self.window = Gtk.Window(application=app, name="panel-overlay")
        window.set_visual(window.get_screen().get_rgba_visual())
        Layer.init_for_window(window)
        Layer.set_namespace(window, "waybar-controls")
        Layer.set_layer(window, Layer.Layer.OVERLAY)
        Layer.set_keyboard_mode(window, Layer.KeyboardMode.EXCLUSIVE)
        # The transparent backdrop receives outside clicks below Waybar.
        for edge in (Layer.Edge.TOP, Layer.Edge.RIGHT, Layer.Edge.BOTTOM, Layer.Edge.LEFT):
            Layer.set_anchor(window, edge, True)
        window.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        window.connect("button-press-event", self.dismiss_outside)
        window.connect("key-press-event", self.key_press)
        window.connect("destroy", self.closed)

        self.panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, name="control-panel",
                             halign=Gtk.Align.CENTER, valign=Gtk.Align.START,
                             margin_top=6, width_request=352, spacing=8)
        window.add(self.panel)
        self.header = Gtk.Box(spacing=10, name="header")
        self.header.add(Gtk.Label(label=self.title, name="title"))
        self.spinner = Gtk.Spinner()
        self.header.add(self.spinner)
        self.status = Gtk.Label(xalign=0, hexpand=True, name="detail",
                                ellipsize=Pango.EllipsizeMode.END)
        self.header.add(self.status)
        self.panel.add(self.header)
        self.scroll = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
            max_content_height=380,
        )
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        self.scroll.add(self.rows)
        self.panel.add(self.scroll)
        window.show_all()
        self.scroll.hide()
        self.build()

    def anchor(self, center, *, from_right=False):
        self.panel.set_halign(Gtk.Align.END if from_right else Gtk.Align.START)
        # Before layer-shell's first configure the window is only as wide as
        # the panel. Use the requested width alone for the initial placement.
        self.position(center, from_right)

        def update():
            if not self.destroyed:
                self.position(center, from_right, self.window.get_allocated_width())

        # Changing margins inside size-allocate can stall subsequent GTK
        # layouts, including the rows arriving from asynchronous refreshes.
        self.window.connect("size-allocate", lambda *_: GLib.idle_add(update))

    def position(self, center, from_right, available=None):
        width = max(self.panel.get_size_request()[0], self.panel.get_allocated_width())
        margin = center - width // 2
        if available is not None:
            margin = min(margin, available - width - EDGE_GAP)
        margin = max(EDGE_GAP, margin)
        if from_right:
            if margin != self.panel.get_margin_end():
                self.panel.set_margin_end(margin)
        elif margin != self.panel.get_margin_start():
            self.panel.set_margin_start(margin)

    def refresh_button(self, callback):
        self.refresh = button("刷新", callback)
        self.header.add(self.refresh)
        self.refresh.show()

    def dismiss_outside(self, window, event):
        if event.window != window.get_window():
            return False
        box = self.panel.get_allocation()
        if not (box.x <= event.x < box.x + box.width and box.y <= event.y < box.y + box.height):
            window.destroy()
            return True
        return False

    def closed(self, window):
        self.destroyed = True

    def key_press(self, window, event):
        if event.keyval == Gdk.KEY_Escape:
            if not self.escape():
                window.destroy()
            return True
        return False

    def escape(self):
        return False

    def reveal_form(self, form):
        def reveal(widget, allocation):
            if allocation.height > 1:
                widget.disconnect(handler)
                self.scroll.get_vadjustment().clamp_page(allocation.y, allocation.y + allocation.height)
        handler = form.connect("size-allocate", reveal)

    def error(self, error):
        self.status.set_text("操作失败，请重试")
        self.status.set_tooltip_text(str(error))

    def background(self, work, complete, failed=None):
        def deliver(callback, result):
            if not self.destroyed:
                callback(result)

        def worker():
            try:
                result = work()
            except ERRORS as error:
                GLib.idle_add(deliver, failed or self.error, error)
            else:
                GLib.idle_add(deliver, complete, result)

        Thread(target=worker, daemon=True).start()
