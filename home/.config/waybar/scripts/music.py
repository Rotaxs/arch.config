"""Share MPRIS player selection between Waybar, shortcuts and the music panel."""
from functools import lru_cache
import json
from pathlib import Path
import signal
import sys
import unicodedata

import gi

gi.require_version("Playerctl", "2.0")
from gi.repository import Gio, GLib, GLibUnix, Playerctl

from spectrum import Spectrum
from tray_focus import process_id

Status = Playerctl.PlaybackStatus
ORDER = (Status.PLAYING, Status.PAUSED, Status.STOPPED)


@lru_cache(maxsize=32)
def is_folia(instance):
    # HiFi registers folia[.instancePID]. For Electron media sessions, verify
    # the D-Bus owner rather than treating all Chromium tabs as music.
    name = instance.partition(".")[0].casefold()
    if name in {"folia", "folia-major"}:
        return True
    if name not in {"chromium", "electron"}:
        return False
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        pid = process_id(bus, "org.mpris.MediaPlayer2." + instance)
        return Path(f"/proc/{pid}/exe").readlink().name == "folia-major"
    except (GLib.Error, OSError):
        return False


def player_name(player):
    return "Folia" if is_folia(player.props.player_instance) else player.props.player_name


def clean(value):
    return " ".join((value or "").split())


def track(player):
    metadata = player.props.metadata
    data = metadata.unpack() if metadata else {}
    artists = data.get("xesam:artist", [])
    artist = artists if isinstance(artists, str) else " / ".join(artists)
    return (clean(data.get("xesam:title")) or player_name(player),
            clean(artist), clean(data.get("xesam:album")),
            max(0, int(data.get("mpris:length") or 0)), data.get("mpris:artUrl", ""))


def shorten(text, width=14):
    # CJK titles should take about the same space as Latin ones.
    used = 0
    for i, char in enumerate(text):
        used += 2 if unicodedata.east_asian_width(char) in "WF" else 1
        if used > width:
            return text[:i] + "…"
    return text


def label(player):
    if not player:
        return {"text": "󰎆", "class": "idle", "tooltip": "点击打开音乐站"}
    title, artist, album, _, _ = track(player)
    playing = player.props.playback_status == Status.PLAYING
    icon = "󰎆" if playing else "󰏤"
    lines = [title, "  /  ".join(filter(None, (artist, album))), player_name(player),
             "左键打开音乐站    右键播放或暂停    滚轮切歌"]
    return {"text": icon + "  " + GLib.markup_escape_text(shorten(title)),
            "class": "playing" if playing else "paused",
            "tooltip": GLib.markup_escape_text("\n".join(filter(None, lines)))}


class Players:
    def __init__(self):
        self.manager = Playerctl.PlayerManager.new()
        self.handlers = {}
        self.changed = None
        self.signals = (self.manager.connect("name-appeared", self.add),
                        self.manager.connect("player-vanished", self.remove))
        for name in self.manager.props.player_names:
            self.add(self.manager, name)

    def add(self, manager, name):
        try:
            player = Playerctl.Player.new_from_name(name)
        except GLib.Error:  # A browser tab may close during discovery.
            return
        self.handlers[player] = [player.connect(event, self.update)
                                 for event in ("playback-status", "metadata")]
        manager.manage_player(player)
        self.update()

    def remove(self, manager, player):
        is_folia.cache_clear()
        for handler in self.handlers.pop(player, []):
            player.disconnect(handler)
        self.update()

    def update(self, *_):
        if self.changed:
            self.changed()

    def current(self):
        # Keep pause/resume on Folia even when a browser starts playing.
        def priority(player):
            props = player.props
            preferred = props.playback_status != Status.STOPPED and is_folia(props.player_instance)
            return (not preferred, ORDER.index(props.playback_status), props.player_instance)

        return min(self.handlers, default=None, key=priority)

    def close(self):
        self.changed = None
        for handler in self.signals:
            self.manager.disconnect(handler)
        for player in list(self.handlers):
            self.remove(self.manager, player)


def watch(players):
    loop = GLib.MainLoop()
    previous = None
    output = {}
    last_bars = ""

    def frame(bars):
        nonlocal previous, last_bars
        last_bars = bars
        value = output.copy()
        if bars:
            value["text"] = bars + value["text"][1:]
        if value != previous:
            print(json.dumps(value, ensure_ascii=False), flush=True)
            previous = value

    def publish():
        nonlocal output
        output = label(players.current())
        if output["class"] == "playing":
            spectrum.start()
            frame(last_bars)
        else:
            spectrum.stop()
            frame("")

    spectrum = Spectrum(frame)
    players.changed = publish
    GLibUnix.fd_add_full(GLib.PRIORITY_DEFAULT, sys.stdout.fileno(),
                         GLib.IOCondition.ERR | GLib.IOCondition.HUP, lambda *_: loop.quit())
    GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, loop.quit)
    try:
        publish()
        loop.run()
    finally:
        spectrum.stop()
        players.close()


if __name__ == "__main__":
    players = Players()
    if sys.argv[1:] == ["watch"]:
        watch(players)
    elif sys.argv[1:] in (["play-pause"], ["previous"], ["next"]):
        player = players.current()
        if player:
            getattr(player, sys.argv[1].replace("-", "_"))()
    else:
        sys.exit("usage: music.py watch|play-pause|previous|next")
