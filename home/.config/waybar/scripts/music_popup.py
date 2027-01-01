"""Waybar music station for desktop players and browser media sessions."""
import json
import os
from pathlib import Path
import subprocess

from panel import GLib, Gtk, Panel, Pango, button
from gi.repository import GdkPixbuf, Gio, GioUnix

from music import Players, Status, label, player_name, track
from music_volume import StreamVolume


def timestamp(microseconds):
    minutes, seconds = divmod(max(0, int(microseconds)) // 1_000_000, 60)
    return f"{minutes}:{seconds:02}"


def text(name):
    return Gtk.Label(name=name, xalign=0, hexpand=True, max_width_chars=24,
                     ellipsize=Pango.EllipsizeMode.END)


def workspace_count():
    try:
        data = subprocess.check_output(["niri", "msg", "-j", "workspaces"],
                                       stderr=subprocess.DEVNULL, timeout=0.15)
        spaces = json.loads(data)
        output = os.getenv("WAYBAR_OUTPUT_NAME") or next(
            w["output"] for w in spaces if w["is_focused"])
        return sum(w["output"] == output for w in spaces) or 3
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, StopIteration):
        return 3


def music_center(widget, player):
    # Waybar doesn't pass the module rectangle. Measure the same truncated
    # markup at the bar's font size, with six equal-width bars during playback.
    data = label(player)
    markup = data["text"]
    if data["class"] == "playing":
        markup = "▁" * 6 + markup[1:]
    layout = widget.create_pango_layout("")
    font = layout.get_context().get_font_description().copy()
    font.set_absolute_size(13 * Pango.SCALE)
    layout.set_font_description(font)
    layout.set_markup(markup, -1)
    # Logical pixels from style.css: bar inset, workspace box, hardware,
    # launcher, three gaps and the music label's left padding.
    left = 16 + (20 + 28 * workspace_count()) + 132 + 122 + 3 * 12
    return left + 10 + layout.get_pixel_size()[0] // 2


class Music(Panel):
    title = "音乐站"
    player = None
    selected = None
    seek_timer = None
    cover_uri = None

    def build(self):
        self.panel.set_halign(Gtk.Align.START)
        self.panel.get_style_context().add_class("music")
        self.switch = button("切换音源", self.cycle)
        self.header.add(self.switch)

        card = Gtk.Box(name="metric", spacing=14)
        self.cover = Gtk.Image(name="signal", width_request=64, height_request=64)
        card.add(self.cover)
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, valign=Gtk.Align.CENTER)
        self.song, self.artist, self.album = text("song"), text("value"), text("detail")
        for widget in (self.song, self.artist, self.album):
            info.add(widget)
        card.add(info)
        self.panel.add(card)

        self.progress = Gtk.Box(spacing=4)
        self.elapsed, self.total = Gtk.Label(name="detail"), Gtk.Label(name="detail")
        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 1)
        self.scale.set_hexpand(True)
        self.scale.set_draw_value(False)
        self.scale.connect("change-value", self.seek)
        self.progress.add(self.elapsed)
        self.progress.add(self.scale)
        self.progress.add(self.total)
        self.panel.add(self.progress)

        self.transport = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER, name="transport")
        self.previous = self.control("previous", "上一首", "skip-backward")
        self.toggle = self.control("play_pause", "播放或暂停", "playback-start")
        self.toggle.set_name("play")
        self.next = self.control("next", "下一首", "skip-forward")
        self.panel.add(self.transport)

        self.volume = StreamVolume(self.background)
        self.panel.add(self.volume.row)
        self.volume_timer = GLib.timeout_add_seconds(1, self.volume.refresh)

        launch = button("打开 Folia", self.launch, "option")
        launch.set_image(Gtk.Image.new_from_icon_name("folia-major", Gtk.IconSize.BUTTON))
        launch.set_always_show_image(True)
        self.panel.add(launch)
        for widget in (card, self.progress, self.transport, launch):
            widget.show_all()
        self.players = Players()
        # Anchor once on open so changing tracks won't move a slider mid-drag.
        center = music_center(self.panel, self.players.current())
        self.panel.set_margin_start(max(10, center - self.panel.get_size_request()[0] // 2))
        self.window.connect("size-allocate", self.position, center)
        self.players.changed = self.render
        self.render()
        self.timer = GLib.timeout_add(500, self.tick)

    def position(self, window, allocation, center):
        width = max(self.panel.get_size_request()[0], self.panel.get_allocated_width())
        margin = max(10, min(center - width // 2, allocation.width - width - 10))
        if margin != self.panel.get_margin_start():
            self.panel.set_margin_start(margin)

    def launch(self):
        try:
            app = GioUnix.DesktopAppInfo.new("folia-major.desktop")
        except TypeError:  # PyGObject raises when the desktop entry is missing.
            self.status.set_text("未找到 Folia")
            self.status.set_tooltip_text("请安装 folia-major-bin")
            return
        try:
            app.launch([], self.window.get_display().get_app_launch_context())
            self.window.destroy()
        except GLib.Error as error:
            self.error(error)

    def control(self, method, name, icon):
        widget = button("", lambda: self.act(method))
        widget.set_image(Gtk.Image.new_from_icon_name(f"media-{icon}-symbolic", Gtk.IconSize.LARGE_TOOLBAR))
        widget.set_always_show_image(True)
        widget.set_tooltip_text(name)
        widget.get_accessible().set_name(name)
        self.transport.add(widget)
        return widget

    def act(self, method, *args):
        player = self.player
        if player:
            self.background(lambda: getattr(player, method)(*args), lambda _: None)

    def cycle(self):
        players = list(self.players.handlers)
        self.selected = players[(players.index(self.player) + 1) % len(players)]
        self.render()

    def artwork(self, uri):
        if uri == self.cover_uri:
            return
        self.cover_uri = uri
        self.cover.set_from_icon_name("audio-x-generic-symbolic", Gtk.IconSize.DIALOG)
        if uri.startswith("file://"):
            path = Gio.File.new_for_uri(uri).get_path()
            if path and Path(path).is_file():
                def loaded(pixbuf):
                    if uri == self.cover_uri:
                        self.cover.set_from_pixbuf(pixbuf)
                self.background(lambda: GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 64, 64, True),
                                loaded, lambda _: None)

    def render(self):
        if self.selected not in self.players.handlers:
            self.selected = None
        player = self.selected or self.players.current()
        # Never apply a pending drag to the next track or another player.
        self.cancel_seek()
        self.player = player
        self.volume.select(player)
        self.switch.set_visible(len(self.players.handlers) > 1)
        self.transport.set_visible(bool(player))
        self.status.set_tooltip_text(None)
        if player:
            title, artist, album, self.length, uri = track(player)
            props = player.props
            playing = props.playback_status == Status.PLAYING
            state = "播放中" if playing else "已暂停" if props.playback_status == Status.PAUSED else "已停止"
            self.status.set_text(f"{player_name(player)}  {state}")
            self.status.set_tooltip_text(props.player_instance)
            self.previous.set_sensitive(props.can_go_previous)
            self.next.set_sensitive(props.can_go_next)
            self.toggle.set_sensitive(props.can_pause if playing else props.can_play)
            icon = "pause" if playing else "start"
            self.toggle.get_image().set_from_icon_name(f"media-playback-{icon}-symbolic",
                                                       Gtk.IconSize.LARGE_TOOLBAR)
            self.scale.set_sensitive(props.can_seek)
        else:
            self.status.set_text("")
            title, artist, album = "暂无播放", "打开 Folia 开始收听", ""
            self.length, uri = 0, ""
        self.artwork(uri)
        for widget, value in ((self.song, title), (self.artist, artist), (self.album, album)):
            widget.set_text(value)
            widget.set_tooltip_text(value)
            widget.set_visible(bool(value))
        self.progress.set_visible(self.length > 0)
        if self.length:
            self.scale.set_range(0, self.length)
            self.scale.set_increments(5_000_000, 15_000_000)
            self.total.set_text(timestamp(self.length))
            self.tick()

    def tick(self):
        if self.length and not self.seek_timer:
            position = min(self.length, max(0, self.player.props.position))
            self.scale.set_value(position)
            self.elapsed.set_text(timestamp(position))
        return True

    def seek(self, scale, scroll_type, value):
        position = int(max(0, min(value, self.length)))
        self.elapsed.set_text(timestamp(position))
        self.cancel_seek()

        def commit():
            self.seek_timer = None
            self.act("set_position", position)

        self.seek_timer = GLib.timeout_add(180, commit)
        return False

    def cancel_seek(self):
        if self.seek_timer:
            GLib.source_remove(self.seek_timer)
            self.seek_timer = None

    def closed(self, window):
        GLib.source_remove(self.timer)
        GLib.source_remove(self.volume_timer)
        self.cancel_seek()
        self.players.close()
        super().closed(window)
