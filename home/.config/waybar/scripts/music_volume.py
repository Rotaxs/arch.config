"""Control only the playback stream belonging to the selected MPRIS session."""
import json
from pathlib import Path

from gi.repository import Gio

from controls import command, volume_percent
from panel import Gtk, button
from tray_focus import process_id


def belongs_to(pid, owner):
    # Chromium and Electron often put audio in a separate utility process.
    while pid > 1:
        if pid == owner:
            return True
        try:
            stat = Path(f"/proc/{pid}/stat").read_bytes()
            pid = int(stat.rsplit(b") ", 1)[1].split()[1])
        except (OSError, IndexError, ValueError):
            break
    return False


def read_stream(instance):
    # Folia HiFi acknowledges MPRIS Volume writes but ignores them.
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    owner = process_id(bus, "org.mpris.MediaPlayer2." + instance)
    streams = json.loads(command("pactl", "-f", "json", "list", "sink-inputs"))
    matches = []
    for stream in streams:
        pid = stream["properties"].get("application.process.id", "")
        if str(pid).isdecimal() and belongs_to(int(pid), owner):
            matches.append(stream)
    # A paused stream may linger briefly when changing tracks.
    active = [s for s in matches if not s.get("corked")]
    candidates = active or matches
    if len(candidates) != 1 or not candidates[0].get("volume"):
        return None
    stream = candidates[0]
    return str(stream["index"]), volume_percent(stream), stream["mute"]


class StreamVolume:
    def __init__(self, background):
        self.background = background
        self.player = self.index = self.busy = None
        self.pending = {}
        self.row = Gtk.Box(spacing=4)
        self.mute = button("", self.toggle_mute)
        self.mute.set_always_show_image(True)
        self.mute.set_image(Gtk.Image())
        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.scale.set_hexpand(True)
        self.scale.set_draw_value(False)
        self.scale.set_round_digits(0)
        self.scale.set_increments(1, 5)
        self.scale.get_accessible().set_name("音源音量")
        self.scale.connect("change-value", self.change)
        self.value = Gtk.Label(name="value", width_chars=5, xalign=1)
        for widget in (self.mute, self.scale, self.value):
            self.row.add(widget)
        self.row.show_all()
        self.row.hide()

    def select(self, player):
        if player is self.player:
            return
        self.player = player
        self.busy = None
        self.pending.clear()
        self.row.set_visible(bool(player))
        self.display(None)
        self.refresh()

    def display(self, stream):
        self.index, self.percent, self.muted = stream or (None, 0, False)
        self.row.set_sensitive(bool(stream))
        self.row.set_tooltip_text("音源音量" if stream else "暂时无法识别此音源的独立播放流")
        self.scale.set_value(self.percent)
        self.update_label()

    def update_label(self):
        self.value.set_text(f"{self.percent}%" if self.index else "—")
        state = ("muted" if self.muted or not self.percent else
                 "low" if self.percent < 34 else "medium" if self.percent < 67 else "high")
        self.mute.get_image().set_from_icon_name(f"audio-volume-{state}-symbolic", Gtk.IconSize.BUTTON)
        hint = "取消音源静音" if self.muted else "音源静音"
        self.mute.set_tooltip_text(hint)
        self.mute.get_accessible().set_name(hint)

    def change(self, scale, scroll_type, value):
        percent = max(0, min(100, round(value)))
        if self.index and percent != self.percent:
            self.percent = percent
            self.update_label()
            self.pending["volume"] = f"{percent}%"
            self.refresh()
        return False

    def toggle_mute(self):
        if self.index:
            self.muted = not self.muted
            self.update_label()
            self.pending["mute"] = "1" if self.muted else "0"
            self.refresh()

    def refresh(self):
        if not self.player or self.busy:
            return True
        # Serialize writes and keep only the newest position during a drag.
        token = self.busy = object()
        instance = self.player.props.player_instance
        index = self.index
        changes, self.pending = self.pending, {}

        def work():
            if not changes:
                return read_stream(instance)
            for key, value in changes.items():
                command("pactl", f"set-sink-input-{key}", index, value)

        def finish(result):
            if self.busy is not token:
                return  # The user switched players during this operation.
            self.busy = None
            if self.pending:
                self.refresh()
            elif not changes:
                self.display(result)

        def failed(error):
            if self.busy is token:
                self.busy = None
                self.pending.clear()
                self.display(None)
                self.row.set_tooltip_text(str(error))

        self.background(work, finish, failed)
        return True
