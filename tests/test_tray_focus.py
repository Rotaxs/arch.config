"""Exercise tray routing with synthetic D-Bus messages and niri windows."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "home/.config/waybar/scripts"))
try:
    import tray_focus as tray
except ImportError as error:
    raise unittest.SkipTest("需要 python-gobject") from error


class TrayFocusTest(unittest.TestCase):
    window = dict(pid=20, id=7, app_id="wechat", title="微信", is_focused=False, workspace_id=3)

    def setUp(self):
        self.handler = tray.TrayFocus(10)

    def test_left_click_only(self):
        with patch.object(tray.GLib, "idle_add") as schedule:
            for method in ("ContextMenu", "SecondaryActivate", "Activate"):
                msg = tray.Gio.DBusMessage.new_method_call(":1.2", "/StatusNotifierItem",
                                                          tray.SNI, method)
                msg.set_sender(":1.1")
                tray.on_message(None, msg, True, self.handler)
            schedule.assert_called_once_with(self.handler.activated, ":1.1", ":1.2", "/StatusNotifierItem")

    def test_only_waybar_and_latest_click(self):
        with patch.object(tray.Gio, "bus_get_sync"), \
                patch.object(tray, "process_id", side_effect=[11, 10, 21, 10, 20]), \
                patch.object(tray, "app_names", side_effect=[{"qq"}, {"chatgpt"}]), \
                patch.object(tray.GLib, "source_remove") as cancel, \
                patch.object(tray.GLib, "timeout_add", side_effect=[100, 101]) as schedule:
            for _ in range(3):
                self.handler.activated(":1.1", ":1.2", "/StatusNotifierItem")
            self.assertEqual(schedule.call_count, 2)
            cancel.assert_called_once_with(100)
            schedule.assert_called_with(60, self.handler.focus, 20, {"chatgpt"})
            self.assertEqual(self.handler.pending, 101)

    def test_input_method_keeps_native_action(self):
        with patch.object(tray.Gio, "bus_get_sync"), \
                patch.object(tray, "process_id", side_effect=[10, 21]), \
                patch.object(tray, "app_names", return_value={"fcitx5"}), \
                patch.object(tray.GLib, "timeout_add") as schedule:
            self.handler.activated(":1.1", ":1.2", "/StatusNotifierItem")
            schedule.assert_not_called()

    def test_desktop_id_from_separate_tray_process(self):
        with patch.object(tray.Gio, "bus_get_sync") as get_bus, \
                patch.object(tray.os, "readlink", return_value="/usr/bin/electron"):
            bus = get_bus()
            bus.call_sync.return_value = tray.GLib.Variant("(v)", (tray.GLib.Variant("s", "ChatGPT.desktop"),))
            names = tray.app_names(bus, ":1.2", "/StatusNotifierItem", 22)
        self.assertEqual(names, {"chatgpt"})
        target = dict(self.window, app_id="Chatgpt", title="新对话")
        unrelated = dict(self.window, pid=23, app_id="chatgpt-helper", title="ChatGPT")
        self.assertEqual(tray.main_window([unrelated, target], 22, names), target)
        self.assertIsNone(tray.main_window([target, dict(target, pid=33)], 22, names))

    def test_any_app_by_pid(self):
        for name in ["QQ", "Chatgpt", "clash-verge", "new-app", None]:
            with self.subTest(name=name):
                target = dict(self.window, app_id=name, title="Document")
                other = dict(self.window, pid=99, app_id="other")
                self.assertEqual(tray.main_window([target, other], 20, {"other"}), target)

    def test_focus_main_across_workspaces(self):
        windows = [dict(self.window, id=1, pid=88), dict(self.window, id=2, app_id="other"),
                   dict(self.window, id=3, title="设置", is_floating=True), self.window]
        with patch.object(tray.subprocess, "check_output", return_value=json.dumps(windows)), \
                patch.object(tray.subprocess, "run") as run:
            self.handler.focus(20, {"wechat"})
            self.assertEqual(run.call_args.args[0], ["niri", "msg", "action", "focus-window", "--id", "7"])

    def test_wait_for_restored_window(self):
        with patch.object(tray.subprocess, "check_output", side_effect=["[]", json.dumps([self.window])]), \
                patch.object(tray.subprocess, "run") as run, patch.object(tray.GLib, "timeout_add") as timer:
            self.handler.focus(20, {"wechat"})
            run.assert_not_called()
            _, callback, *args = timer.call_args.args
            callback(*args)
            run.assert_called_once()

    def test_focused_or_still_closed(self):
        focused = json.dumps([dict(self.window, is_focused=True)])
        with patch.object(tray.subprocess, "check_output", side_effect=[focused, "[]"]), \
                patch.object(tray.subprocess, "run") as run, patch.object(tray.GLib, "timeout_add") as timer:
            self.handler.focus(20, {"wechat"})
            self.handler.focus(20, {"wechat"}, retries=0)
            run.assert_not_called()
            timer.assert_not_called()
