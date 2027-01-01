"""Music controls and spectrum framing without a display or audio server."""
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, call, patch

ROOT = Path(__file__).resolve().parents[1]
BAR = ROOT / "home/.config/waybar"
sys.path.insert(0, str(BAR / "scripts"))
try:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("GtkLayerShell", "0.1")
    gi.require_version("Playerctl", "2.0")
except (ImportError, ValueError) as error:
    raise unittest.SkipTest("需要桌面模块") from error

from gi.repository import GLib

import music
import music_popup
import music_volume
import spectrum


def player(name, state=music.Status.PLAYING):
    item = Mock()
    item.props.player_name = item.props.player_instance = name
    item.props.playback_status = state
    item.props.position = 12_000_000
    item.props.metadata = GLib.Variant("a{sv}", {
        "xesam:title": GLib.Variant("s", "A & B\n<live>"),
        "xesam:artist": GLib.Variant("as", ["甲", "乙"]),
        "mpris:length": GLib.Variant("x", 185_000_000),
    })
    return item


class StreamVolumeTests(unittest.TestCase):
    def test_only_the_selected_player_and_its_audio_process_match(self):
        def stream(index, pid, corked=False):
            return {"index": index, "properties": {"application.process.id": str(pid)},
                    "corked": corked, "mute": False, "volume": {"left": {"value": 32768}}}

        with patch.object(music_volume.Gio, "bus_get_sync") as bus, \
                patch.object(music_volume, "process_id", return_value=42) as owner, \
                patch.object(music_volume, "command") as command, \
                patch.object(Path, "read_bytes", side_effect=lambda p: {
                    "55": b"55 (audio) child) S 42 0", "99": b"99 (other) S 1 0",
                }[p.parent.name], autospec=True):
            command.return_value = json.dumps([stream(1, 99), stream(2, 42, True), stream(3, 55)])
            self.assertEqual(music_volume.read_stream("folia"), ("3", 50, False))
            owner.assert_called_once_with(bus.return_value, "org.mpris.MediaPlayer2.folia")
            command.assert_called_once_with("pactl", "-f", "json", "list", "sink-inputs")
            command.return_value = json.dumps([stream(1, 99)])
            self.assertIsNone(music_volume.read_stream("folia"))
            command.return_value = json.dumps([stream(2, 42), stream(3, 55)])
            self.assertIsNone(music_volume.read_stream("folia"))
            command.return_value = json.dumps([stream(2, 42, True)])
            self.assertEqual(music_volume.read_stream("folia"), ("2", 50, False))

    def make_volume(self):
        with patch.object(music_volume, "Gtk"), patch.object(music_volume, "button"):
            return music_volume.StreamVolume(Mock())

    def test_switch_ignores_late_response_and_missing_stream_disables_control(self):
        volume = self.make_volume()
        volume.select(player("folia"))
        old = volume.background.call_args.args[1]
        volume.select(player("browser"))
        volume.background.call_args.args[1](("8", 70, True))
        old(("4", 30, False))
        volume.scale.set_value.assert_called_with(70)
        volume.value.set_text.assert_called_with("70%")
        volume.refresh()
        volume.background.call_args.args[2](RuntimeError("gone"))
        volume.row.set_sensitive.assert_called_with(False)
        volume.background.reset_mock()
        volume.change(None, None, 60)
        volume.toggle_mute()
        volume.background.assert_not_called()
        volume.select(None)
        volume.row.set_visible.assert_called_with(False)

    def test_drag_and_mute_only_write_to_the_selected_stream(self):
        volume = self.make_volume()
        volume.select(player("folia"))
        volume.background.call_args.args[1](("7", 50, False))
        volume.change(None, None, 52)
        volume.change(None, None, 61)
        volume.change(None, None, 75)
        volume.toggle_mute()
        with patch.object(music_volume, "command") as command:
            for _ in range(2):
                work, finish, _ = volume.background.call_args.args
                finish(work())
            self.assertEqual(command.call_args_list, [
                call("pactl", "set-sink-input-volume", "7", "52%"),
                call("pactl", "set-sink-input-volume", "7", "75%"),
                call("pactl", "set-sink-input-mute", "7", "1"),
            ])


class MusicTests(unittest.TestCase):
    def test_only_one_music_station_per_profile(self):
        config = json.loads((BAR / "config.jsonc").read_text())
        self.assertIn("~/.config/waybar/modules/music.jsonc", config["include"])
        self.assertIn("~/.config/waybar/modules/group-launcher.jsonc", config["include"])
        launcher = json.loads((BAR / "modules/group-launcher.jsonc").read_text())["group/launcher"]
        self.assertNotIn("drawer", launcher)
        self.assertEqual(launcher["modules"], ["custom/terminal", "custom/browser",
                                               "custom/clash-verge", "custom/files"])
        for path in (ROOT / "hosts").glob("*/waybar*.jsonc"):
            profiles = json.loads(path.read_text())
            if isinstance(profiles, dict):
                profiles = [profiles]
            self.assertEqual(sum(p["modules-left"].count("custom/music") for p in profiles), 1, path)
            for p in profiles:
                self.assertNotIn("custom/music", p.get("group/launcher", launcher)["modules"])
                left = p["modules-left"]
                if "custom/music" in left:
                    self.assertEqual(left.index("custom/music"), left.index("group/launcher") + 1, path)

    def test_music_anchor_uses_local_workspaces_and_rendered_label(self):
        spaces = [{"output": "HDMI-A-1", "is_focused": True},
                  {"output": "HDMI-A-1", "is_focused": False},
                  {"output": "eDP-1", "is_focused": False}]
        widget = Mock()
        layout = widget.create_pango_layout.return_value
        layout.get_pixel_size.return_value = (155, 18)
        with patch.dict(os.environ, WAYBAR_OUTPUT_NAME=""), \
                patch.object(music_popup.subprocess, "check_output", return_value=json.dumps(spaces)):
            self.assertEqual(music_popup.music_center(widget, player("browser")), 469)
            self.assertTrue(layout.set_markup.call_args.args[0].startswith("▁" * 6))
            layout.get_pixel_size.return_value = (8, 18)
            self.assertEqual(music_popup.music_center(widget, None), 396)
        with patch.object(music_popup.subprocess, "check_output", side_effect=OSError):
            self.assertEqual(music_popup.workspace_count(), 3)

    def test_music_panel_center_and_screen_edge(self):
        panel = music_popup.Music()
        panel.panel = Mock()
        panel.panel.get_size_request.return_value = (352, -1)
        panel.panel.get_allocated_width.return_value = 352
        for width, center, left in [(1920, 497, 321), (600, 497, 238), (600, 120, 10)]:
            panel.position(center, from_right=False, available=width)
            panel.panel.set_margin_start.assert_called_with(left)

    def test_metadata_is_plain_text_and_markup_is_escaped_once(self):
        active = player("browser")
        self.assertEqual(music.label(None)["class"], "idle")
        self.assertEqual(music.track(active)[:2], ("A & B <live>", "甲 / 乙"))
        self.assertIn("A &amp; B &lt;live&gt;", music.label(active)["text"])
        self.assertEqual(music.shorten("中文歌名超出长度"), "中文歌名超出长…")
        active.props.playback_status = music.Status.PAUSED
        self.assertEqual(music.label(active)["class"], "paused")

    def test_selection_and_disappearance(self):
        players = music.Players.__new__(music.Players)
        browser, local = player("browser", music.Status.PAUSED), player("local")
        players.handlers = {local: [1, 2], browser: []}
        players.changed = Mock()
        self.assertIs(players.current(), local)
        browser.props.playback_status = music.Status.PLAYING
        self.assertIs(players.current(), browser)
        players.remove(None, browser)
        self.assertIs(players.current(), local)
        players.remove(None, local)
        self.assertEqual(local.disconnect.call_count, 2)
        self.assertIsNone(players.current())

    def test_folia_preferred_during_play_and_pause(self):
        players = music.Players.__new__(music.Players)
        browser = player("browser")
        for instance in ("folia", "folia.instance123", "folia-major"):
            folia = player(instance)
            players.handlers = {browser: [], folia: []}
            self.assertIs(players.current(), folia)
            self.assertIn("Folia", music.label(folia)["tooltip"])
            folia.props.playback_status = music.Status.PAUSED
            self.assertIs(players.current(), folia)
            folia.props.playback_status = music.Status.STOPPED
            self.assertIs(players.current(), browser)

    def test_chromium_session_must_belong_to_folia(self):
        self.addCleanup(music.is_folia.cache_clear)
        with patch.object(music.Gio, "bus_get_sync"), \
                patch.object(music, "process_id", return_value=42), \
                patch.object(Path, "readlink", side_effect=[Path("/opt/folia-major/folia-major"),
                                                          Path("/opt/google/chrome/chrome")]):
            self.assertTrue(music.is_folia("chromium.instance42"))
            self.assertFalse(music.is_folia("chromium.instance43"))

    def test_launch_folia_from_desktop_entry(self):
        panel = music_popup.Music()
        panel.window = Mock()
        with patch.object(music_popup, "GioUnix") as gio:
            lookup = gio.DesktopAppInfo.new
            panel.launch()
            lookup.assert_called_once_with("folia-major.desktop")
            lookup.return_value.launch.assert_called_once()
            panel.window.destroy.assert_called_once()

    def test_missing_folia_keeps_panel_open(self):
        panel = music_popup.Music()
        panel.window, panel.status = Mock(), Mock()
        with patch.object(music_popup, "GioUnix") as gio:
            gio.DesktopAppInfo.new.side_effect = TypeError("constructor returned NULL")
            panel.launch()
            panel.status.set_text.assert_called_with("未找到 Folia")
            panel.window.destroy.assert_not_called()

    def test_switch_during_seek_and_empty_panel(self):
        panel = music_popup.Music()
        a, b = player("one"), player("two")
        panel.players = Mock(handlers={a: [], b: []})
        panel.players.current.return_value = a
        for name in ("switch", "status", "volume", "progress", "transport", "previous", "next",
                     "toggle", "scale", "elapsed", "total", "song", "album", "artist", "artwork"):
            setattr(panel, name, Mock())
        panel.render()
        panel.total.set_text.assert_called_with("3:05")
        panel.elapsed.set_text.assert_called_with("0:12")
        panel.seek(None, None, 90_000_000)
        self.assertIsNotNone(panel.seek_timer)
        panel.cycle()
        self.assertIsNone(panel.seek_timer)
        self.assertIs(panel.player, b)
        panel.volume.select.assert_called_with(b)
        panel.players.handlers.clear()
        panel.players.current.return_value = None
        panel.render()
        panel.progress.set_visible.assert_called_with(False)
        panel.transport.set_visible.assert_called_with(False)
        panel.volume.select.assert_called_with(None)
        panel.song.set_text.assert_called_with("暂无播放")

    def test_cava_pipe_handles_partial_and_batched_frames(self):
        handle = Mock()
        stream = spectrum.Spectrum(handle)
        read, write = os.pipe()
        self.addCleanup(os.close, write)
        with patch.object(spectrum, "which", return_value="cava"), \
                patch.object(spectrum.subprocess, "Popen") as spawn:
            proc = spawn.return_value
            proc.stdout = os.fdopen(read, "rb")
            stream.start()
            self.addCleanup(stream.stop)
            os.write(write, b"\x00\x01")
            stream.read(read, None)
            handle.assert_not_called()
            os.write(write, bytes(4) + bytes([0, 32, 64, 96, 128, 255]))
            stream.read(read, None)
            handle.assert_called_once_with("▁▂▃▄▅█")
            stream.stop()
            proc.terminate.assert_called_once()
            self.assertTrue(proc.stdout.closed)

    def test_fallback_silence_and_frequency_bands(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("未安装可选的 NumPy")
        self.assertEqual(spectrum.pcm_bands(bytes(1600)), bytes(6))
        for hz, band in [(90, 0), (750, 3), (3000, 5)]:
            pcm = 20000 * np.sin(2 * np.pi * hz * np.arange(800) / 12000)
            levels = spectrum.pcm_bands(pcm.astype("<i2").tobytes())
            self.assertEqual(levels.index(max(levels)), band)
