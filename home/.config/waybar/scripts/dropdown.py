#!/usr/bin/env python3
"""One application per session. Repeating a panel command closes it."""
import sys

from panel import CONFIG, Gdk, Gtk
from gi.repository import Gio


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


def toggle(app, kind):
    active = getattr(app, "current", None)
    if active and not active.destroyed:
        active.window.destroy()
        if type(active) is kind:
            return
    app.current = kind()
    app.current.open(app)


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
    toggle(app, options[args[1]])
    return 0


if __name__ == "__main__":
    app = Gtk.Application(application_id="io.github.aozu.WaybarControls",
                          flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
    app.connect("startup", startup)
    app.connect("command-line", command)
    raise SystemExit(app.run(sys.argv))
