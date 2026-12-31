"""Check the notification center without touching the desktop session."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
BAR = ROOT / "home/.config/waybar"
sys.path.insert(0, str(BAR / "scripts"))
try:
    import notification_popup as popup
    import notifications as center
except (ImportError, ValueError) as error:
    raise unittest.SkipTest("需要桌面模块") from error


class NotificationTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.proxy = Mock()
        self.proxy.get_name_owner.return_value = ":1.22"
        self.proxy.ListNotifications.return_value = [dict(id=4, summary="active")]
        self.proxy.ListHistory.return_value = [
            {"id": 3, "app-name": "聊天", "body": "private"},
            {"id": 2, "app-name": "邮件"},
            {"id": 1, "app-name": "聊天"},
        ]
        self.proxy.ListModes.return_value = ["default"]
        self.enterContext(patch.object(center.Gio.DBusProxy, "new_for_bus_sync", return_value=self.proxy))
        self.enterContext(patch.object(center.GLib, "get_user_runtime_dir", return_value=temp))
        self.command = self.enterContext(patch.object(center.subprocess, "run"))
        self.mako = center.Mako()

    def test_profiles_and_actions(self):
        self.assertIn("~/.config/waybar/modules/notification.jsonc",
                      json.loads((BAR / "config.jsonc").read_text())["include"])
        for path in ROOT.glob("hosts/*/waybar*.jsonc"):
            profiles = json.loads(path.read_text())
            for config in profiles if isinstance(profiles, list) else [profiles]:
                right = config["modules-right"]
                if isinstance(profiles, list) and config["output"] == "eDP-1":
                    self.assertEqual(right, [])
                else:
                    self.assertEqual(right, ["tray", "custom/notification", "group/connectivity",
                                             "group/control", "group/session"])
        module = json.loads((BAR / "modules/notification.jsonc").read_text())["custom/notification"]
        self.assertEqual(module["on-click-right"], "makoctl mode -t dnd")
        self.assertTrue(module["on-click-middle"].endswith('notifications.py" clear'))
        self.assertIn("[mode=dnd]\ninvisible=1", (BAR.parent / "mako/config").read_text())

    def test_expiring_notification_counted_once(self):
        self.proxy.ListHistory.return_value.insert(0, {"id": 4, "summary": "expired"})
        data = self.mako.read()
        self.assertEqual(data.items[0]["summary"], "active")
        self.assertEqual(data.waybar()["alt"], "pending")
        self.assertIn("4 条", data.waybar()["tooltip"])
        self.proxy.ListNotifications.return_value = []
        self.proxy.ListModes.return_value.append("dnd")
        data = self.mako.read()
        self.assertEqual(data.waybar()["alt"], "dnd")
        self.assertIn("勿扰已开启", data.waybar()["tooltip"])
        self.assertEqual(data.waybar()["text"], " 4")

    def test_remove_history_and_restart(self):
        self.mako.dismiss(3)
        self.command.assert_not_called()
        self.assertNotIn("private", self.mako.path.read_text())
        self.assertEqual([item["id"] for item in center.Mako().read().items], [4, 2, 1])
        self.proxy.get_name_owner.return_value = ":1.23"
        self.assertEqual(len(self.mako.read().items), 4)

    def test_dismiss_live_then_clear(self):
        self.mako.dismiss(4)
        self.command.assert_called_once_with(["makoctl", "dismiss", "-h", "-n", "4"],
                                             check=True, timeout=3)
        self.assertEqual(len(self.mako.read().items), 3)
        self.mako.dismiss()
        self.command.assert_called_with(["makoctl", "dismiss", "-h", "-a"], check=True, timeout=3)
        self.assertEqual(self.mako.read().waybar()["alt"], "empty")
        self.proxy.ListNotifications.return_value = [{"id": 5}]
        self.assertEqual(self.mako.read().items, [{"id": 5}])

    def test_panel_buttons_and_empty_state(self):
        panel = popup.Notifications()
        panel.panel, panel.rows, panel.scroll, panel.header, panel.status = [Mock() for _ in range(5)]
        panel.rows.get_children.return_value = []
        panel.background = lambda work, done, failed=None: done(work())
        panel.mako = self.mako
        with patch.object(popup, "Gtk") as gtk, patch.object(popup, "button") as button, \
                patch.object(center.Mako, "watch", lambda _, callback: callback()), \
                patch.object(center.Mako, "stop") as stop:
            button.side_effect = [Mock(), Mock()]
            panel.build()
            panel.status.set_text.assert_called_with("4 条")
            panel.clear_all.set_sensitive.assert_called_with(True)
            _, close = gtk.Button.return_value.connect.call_args_list[0].args
            close(None)
            self.command.assert_called_once_with(["makoctl", "dismiss", "-h", "-n", "4"],
                                                 check=True, timeout=3)
            panel.status.set_text.assert_called_with("3 条")
            button.call_args_list[0].args[1]()
            self.command.assert_called_with(["makoctl", "mode", "-t", "dnd"], check=True, timeout=3)
            button.call_args_list[1].args[1]()
            panel.status.set_text.assert_called_with("0 条")
            panel.clear_all.set_sensitive.assert_called_with(False)
            panel.closed(None)
            stop.assert_called_once()

    def test_group_order_and_markup(self):
        groups = dict(popup.groups(self.proxy.ListHistory.return_value))
        self.assertEqual(list(groups), ["聊天", "邮件"])
        self.assertEqual([item["id"] for item in groups["聊天"]], [3, 1])
        self.assertEqual(popup.body_text('<b>你好</b> &amp; <a href="abc">1 &lt; 2</a>'),
                         "你好 & 1 < 2")
