#!/usr/bin/env python3
"""One application per session. Repeating a panel command closes it."""
import sys

from panel import CONFIG, Gdk, Gtk
from gi.repository import Gio

# Waybar doesn't pass widget coordinates to on-click. Count logical pixels
# from the right edge, so the tray, output width and scale don't shift anchors.
# Capsule widths follow group-control.jsonc with typical percentage labels.
SESSION = 16  # bar margin + padding + capsule margin
CONTROL = SESSION + 116 + 12
CONNECTIVITY = CONTROL + 118 + 12
RIGHT_CENTERS = {
    "power": SESSION + 14,
    "brightness": CONTROL + 32,
    "audio": CONTROL + 86,
    "bluetooth": CONNECTIVITY + 24,
    "wifi": CONNECTIVITY + 70,
    "notification": CONNECTIVITY + 102 + 12 + 14,
}


def panels():
    from wifi_popup import Popup
    from bluetooth_popup import Bluetooth
    from controls import Audio, Brightness, Calendar
    from music_popup import Music
    from notification_popup import Notifications
    from power_popup import Power
    return {"wifi": Popup, "bluetooth": Bluetooth, "audio": Audio,
            "notification": Notifications, "music": Music,
            "brightness": Brightness, "power": Power, "calendar": Calendar}


def toggle(app, kind, right_center=None):
    active = getattr(app, "current", None)
    if active and not active.destroyed:
        active.window.destroy()
        if type(active) is kind:
            return
    app.current = kind()
    app.current.open(app)
    if right_center is not None:
        app.current.anchor(right_center, from_right=True)


def startup(app):
    style = Gtk.CssProvider()
    style.load_from_path(str(CONFIG / "waybar/css/panel.css"))
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), style,
                                             Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def command(app, cmd):
    args = cmd.get_arguments()
    options = panels()
    if len(args) != 2 or args[1] not in options:
        return 2
    toggle(app, options[args[1]], RIGHT_CENTERS.get(args[1]))
    return 0


if __name__ == "__main__":
    app = Gtk.Application(application_id="io.github.aozu.WaybarControls",
                          flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
    app.connect("startup", startup)
    app.connect("command-line", command)
    raise SystemExit(app.run(sys.argv))
