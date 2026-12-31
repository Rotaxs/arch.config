"""Exercise the Waybar popup without a display or a real network connection."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "home/.config/waybar/scripts"))
try:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("GtkLayerShell", "0.1")
    gi.require_version("NM", "1.0")
except (ImportError, ValueError) as error:
    raise unittest.SkipTest("需要 GTK3、gtk-layer-shell、libnm 和 python-gobject") from error

import wifi_popup as popup
import wifi_profiles
from panel import CONFIG


def run_inline(target, daemon, args=()):
    return Mock(start=lambda: target(*args))


class WifiTest(unittest.TestCase):
    def test_fresh_scan(self):
        devices = "wl0:wifi:disconnected\nwl1:wifi:connected"
        networks = r"""*:宿舍\:5G:00\:00\:00\:00\:00\:01:37:WPA2
:宿舍\:5G:00\:00\:00\:00\:00\:02:90:WPA2
:Guest:00\:00\:00\:00\:00\:03:52:--
:Lab:00\:00\:00\:00\:00\:04:80:WPA3
::00\:00\:00\:00\:00\:05:99:WPA3"""
        with patch.object(popup.wifi, "nm", side_effect=["enabled", devices, networks]) as nm:
            interface, aps = popup.scan()
        self.assertEqual(interface, "wl1")
        self.assertEqual(nm.call_args.args[-4:], ("ifname", "wl1", "--rescan", "yes"))
        self.assertEqual([(ap["ssid"], ap["signal"]) for ap in aps],
                         [("宿舍:5G", 37), ("Lab", 80), ("Guest", 52)])

    def test_radio_off_requires_explicit_enable(self):
        with patch.object(popup.wifi, "nm", return_value="disabled") as nm:
            self.assertEqual(popup.scan(), (None, []))
            nm.assert_called_once_with("radio", "wifi")
        with patch.object(popup.wifi, "nm", side_effect=["", "enabled", "wl0:wifi:disconnected", ""]) as nm:
            self.assertEqual(popup.scan(enable=True), ("wl0", []))
            self.assertEqual(nm.call_args_list[0].args, ("radio", "wifi", "on"))

    def test_current_network_closes_without_connecting(self):
        panel = self.make_panel()
        panel.choose(None, "wl0", {"active": True})
        panel.window.destroy.assert_called_once()
        popup.wifi.nm.assert_not_called()

    def test_inline_password(self):
        panel = self.make_panel()
        button = Mock()
        panel.rows.get_children.return_value = [button]
        ap = {"active": False, "ssid": "Home", "security": "WPA2", "bssid": "AP"}
        with patch.object(popup.wifi, "saved_profile", return_value=None), \
                patch.object(popup, "Thread", side_effect=run_inline), \
                patch.object(popup, "Gtk") as gtk:
            gtk.Box.side_effect = [Mock(), Mock()]
            cancel, join = Mock(), Mock()
            gtk.Button.side_effect = [cancel, join]
            panel.choose(button, "wl0", ap)
            panel.rows.reorder_child.assert_called_once_with(panel.form, 1)
            self.assertFalse(gtk.Entry.call_args.kwargs["visibility"])
            entry = gtk.Entry.return_value
            entry.grab_focus.assert_called_once()
            panel.window.destroy.assert_not_called()
            callbacks = dict(call.args for call in entry.connect.call_args_list)
            join.clicked.side_effect = lambda: join.connect.call_args.args[1](join)
            entry.get_text.return_value = ""
            callbacks["activate"](entry)
            popup.wifi.nm.assert_not_called()
            entry.get_text.return_value = "test password"
            callbacks["changed"](entry)
            join.set_sensitive.assert_called_with(True)
            popup.wifi.nm.side_effect = [RuntimeError("failed"), ""]
            callbacks["activate"](entry)
            panel.window.destroy.assert_not_called()
            entry.set_text.assert_called_with("")
            self.assertFalse(panel.busy)
            join.clicked()
            popup.wifi.nm.assert_called_with("--ask", "device", "wifi", "connect", "AP",
                                             "ifname", "wl0", secret="test password\n")
            panel.window.destroy.assert_called_once()

    def test_enterprise_network_requires_setup(self):
        with self.assertRaisesRegex(RuntimeError, "nmtui"):
            popup.wifi.needs_password({"security": "WPA2 802.1X"}, None)

    def test_cancel_applies_deferred_scan(self):
        panel = self.make_panel()
        form = panel.form = Mock()
        panel.rows.get_children.return_value = [form]
        panel.show_results("wl0", [{"ssid": "Home"}])
        form.destroy.assert_not_called()
        self.assertTrue(panel.key_press(panel.window, Mock(keyval=popup.Gdk.KEY_Escape)))
        self.assertEqual(panel.displayed, ("wl0", [{"ssid": "Home"}]))
        self.assertIsNone(panel.form)
        panel.window.destroy.assert_not_called()
        with patch.object(panel, "submit") as submit:
            panel.ready(form, "wl0", {}, "profile", False)
            submit.assert_not_called()

    def test_automatic_connections(self):
        for security, uuid in [("WPA2", "saved"), ("--", None)]:
            with self.subTest(security=security):
                panel = self.make_panel()
                panel.form = Mock()
                ap = {"security": security, "ssid": "Lab"}
                with patch.object(popup.wifi, "saved_profile", return_value=uuid), \
                        patch.object(panel, "submit") as submit:
                    panel.lookup(panel.form, "wl0", ap)
                    submit.assert_called_once_with(panel.form, "wl0", ap, uuid)

    def make_panel(self):
        panel = popup.Popup()
        panel.window = Mock()
        panel.rows, panel.scroll, panel.status = Mock(), Mock(), Mock()
        panel.spinner, panel.refresh = Mock(), Mock()
        panel.rows.get_children.return_value = []
        self.enterContext(patch.object(popup.GLib, "idle_add", side_effect=lambda f, *a: f(*a)))
        self.enterContext(patch.object(popup, "network_button", side_effect=lambda ap: Mock()))
        self.enterContext(patch.object(popup.wifi, "nm", return_value="enabled"))
        self.enterContext(patch.object(popup.wifi, "devices", return_value="wl0"))
        return panel

    def test_matching_profiles_only_for_selected_access_point(self):
        client, device, point = Mock(), Mock(), Mock()
        client.get_device_by_iface.return_value = device
        device.get_access_points.return_value = [point]
        point.get_bssid.return_value = "AA:BB"
        point.get_ssid.return_value.get_data.return_value = "校园网".encode()
        device.get_active_connection.return_value.get_uuid.return_value = "active"
        client.get_connections.return_value = [Mock() for _ in range(4)]
        for saved, uuid in zip(client.get_connections(), ["old", "other", "excluded", "active"]):
            saved.get_uuid.return_value = uuid
            saved.get_id.return_value = "校园网"
            saved.get_setting_connection.return_value.get_autoconnect.return_value = uuid == "old"
        point.connection_valid.side_effect = lambda c: c.get_uuid() != "other"
        device.connection_valid.side_effect = lambda c: c.get_uuid() != "excluded"
        ap = {"ssid": "校园网", "bssid": "aa:bb"}
        profiles = wifi_profiles.matching_profiles(client, "wl0", ap)
        self.assertEqual(profiles, [wifi_profiles.Profile("active", "校园网", False, True),
                                    wifi_profiles.Profile("old", "校园网", True, False)])
        with self.assertRaises(RuntimeError):
            wifi_profiles.matching_profiles(client, "wl0", dict(ap, ssid="different"))

    def test_right_click_opens_settings_without_connecting(self):
        panel = self.make_panel()
        button, ap = Mock(), {"ssid": "Home"}
        event = Mock(button=1, type=popup.Gdk.EventType.BUTTON_PRESS)
        with patch.object(panel, "open_form") as open_form, patch.object(panel, "settings") as settings, \
                patch.object(popup, "Thread", side_effect=run_inline), \
                patch.object(popup, "profiles_for", return_value=[]):
            self.assertFalse(panel.context_menu(button, event, "wl0", ap))
            open_form.assert_not_called()
            event.button = 3
            self.assertTrue(panel.context_menu(button, event, "wl0", ap))
            settings.assert_called_once_with(open_form.return_value, ap, [])
            popup.wifi.nm.assert_not_called()

    def test_right_click_toggles_and_switches_rows(self):
        panel = self.make_panel()
        home, lab = Mock(), Mock()
        panel.rows.get_children.return_value = [home, lab]
        event = Mock(button=3, type=popup.Gdk.EventType.BUTTON_PRESS)
        with patch.object(popup, "Gtk") as gtk, patch.object(popup, "Thread") as thread, \
                patch.object(popup, "profiles_for", return_value=[]):
            first, second, third = Mock(), Mock(), Mock()
            gtk.Box.side_effect = [first, second, third]
            panel.context_menu(home, event, "wl0", {"ssid": "Home"})
            late_result = thread.call_args.kwargs["target"]
            panel.context_menu(home, event, "wl0", {"ssid": "Home"})
            first.destroy.assert_called_once()
            self.assertIsNone(panel.form)
            self.assertEqual(thread.call_count, 1)
            late_result()
            first.get_children.assert_not_called()
            panel.context_menu(home, event, "wl0", {"ssid": "Home"})
            panel.context_menu(lab, event, "wl0", {"ssid": "Lab"})
            second.destroy.assert_called_once()
            self.assertIs(panel.form, third)
            panel.context_menu(lab, event, "wl0", {"ssid": "Lab"})
            third.destroy.assert_called_once()
            panel.window.destroy.assert_not_called()
            popup.wifi.nm.assert_not_called()

    def test_autoconnect_and_disconnect_use_selected_uuid(self):
        panel = self.make_panel()
        form = panel.form = Mock()
        form.get_children.return_value = []
        profiles = [wifi_profiles.Profile("id1", "Home", False, True),
                    wifi_profiles.Profile("id2", "Home", True, False)]
        with patch.object(popup, "Gtk") as gtk, patch.object(popup, "Thread", side_effect=run_inline):
            panel.settings(form, {"ssid": "Home"}, profiles)
            toggle = gtk.Switch.return_value
            notify = toggle.connect.call_args.args[1]
            for state in (True, False):
                toggle.get_active.return_value = state
                notify(toggle, None)
                popup.wifi.nm.assert_called_with("connection", "modify", "uuid", "id1",
                                                "connection.autoconnect", "yes" if state else "no")
                self.assertEqual(profiles[0].automatic, state)
            self.assertTrue(profiles[1].automatic)
            panel.change_profile(form, profiles, 0, "down")
            popup.wifi.nm.assert_called_with("connection", "down", "uuid", "id1")

    def test_forget_only_after_confirmation(self):
        panel = self.make_panel()
        form = panel.form = Mock()
        form.get_children.return_value = []
        profiles = [wifi_profiles.Profile("id1", "Home", True, True),
                    wifi_profiles.Profile("id2", "Home", False, False)]
        ap = {"ssid": "Home"}
        with patch.object(popup, "Gtk") as gtk, patch.object(popup, "Thread", side_effect=run_inline):
            back, delete = Mock(), Mock()
            gtk.Button.side_effect = [back, delete, back, delete]
            panel.confirm_forget(form, ap, profiles, 1)
            self.assertIn("id2", gtk.Label.call_args.kwargs["label"])
            with patch.object(panel, "settings") as settings:
                back.connect.call_args.args[1](back)
                settings.assert_called_once_with(form, ap, profiles, 1)
            popup.wifi.nm.assert_not_called()
            panel.confirm_forget(form, ap, profiles, 1)
            delete.connect.call_args.args[1](delete)
            popup.wifi.nm.assert_called_once_with("connection", "delete", "uuid", "id2")

    def test_unsaved_and_failed_profile_update(self):
        panel = self.make_panel()
        form = panel.form = Mock()
        form.get_children.return_value = []
        with patch.object(popup, "Gtk") as gtk, patch.object(popup, "Thread", side_effect=run_inline):
            panel.settings(form, {"ssid": "Home"}, [])
            gtk.Switch.assert_not_called()
            gtk.Button.assert_not_called()
            profiles = [wifi_profiles.Profile("id", "Home", False, True)]
            popup.wifi.nm.side_effect = RuntimeError("denied")
            panel.change_profile(form, profiles, 0, "auto", True)
            self.assertFalse(profiles[0].automatic)
            self.assertFalse(panel.busy)
            panel.status.set_tooltip_text.assert_called_with("denied")

    def test_cache_is_clickable_before_rescan_finishes(self):
        panel = self.make_panel()
        cached, fresh = [{"ssid": "Home"}], [{"ssid": "Lab"}]

        def networks(interface, rescan):
            if not rescan:
                return cached
            panel.rows.add.assert_called_once()
            panel.rows.set_sensitive.assert_called_with(True)
            panel.spinner.stop.assert_not_called()
            button = panel.rows.add.call_args.args[0]
            button.connect.assert_any_call("button-press-event", panel.context_menu, "wl0", cached[0])
            button.connect.assert_any_call("clicked", panel.choose, "wl0", cached[0])
            panel.rows.get_children.return_value = [button]
            return fresh

        with patch.object(popup.wifi, "networks", side_effect=networks):
            panel.worker(False, True)
        self.assertEqual(panel.displayed, ("wl0", fresh))
        panel.rows.get_children.return_value[0].destroy.assert_called_once()
        panel.spinner.stop.assert_called_once()

    def test_cache_miss_still_scans(self):
        for result in ([], RuntimeError("cache unavailable")):
            with self.subTest(result=result):
                panel = self.make_panel()
                fresh = [{"ssid": "Lab"}]
                with patch.object(popup.wifi, "networks", side_effect=[result, fresh]):
                    panel.worker(False, True)
                self.assertEqual(panel.displayed, ("wl0", fresh))

    def test_retry_after_scan_failure(self):
        panel = self.make_panel()
        cached = [{"ssid": "Home"}]
        with patch.object(popup.wifi, "networks", side_effect=[cached, RuntimeError("offline"), []]) as networks:
            panel.worker(False, True)
            panel.refresh.set_sensitive.assert_called_with(True)
            panel.status.set_tooltip_text.assert_called_with("offline")
            self.assertEqual(panel.displayed, ("wl0", cached))
            panel.rows.set_sensitive.reset_mock()
            with patch.object(popup, "Thread") as thread:
                panel.start_scan()
                panel.rows.set_sensitive.assert_not_called()
                panel.worker(*thread.call_args.kwargs["args"])
            networks.assert_called_with("wl0", rescan=True)
            panel.status.set_tooltip_text.assert_called_with(None)
            panel.status.set_text.assert_called_with("未发现附近网络")
            self.assertIsNone(panel.displayed)

    def test_dismiss(self):
        panel, window = self.make_panel(), Mock()
        panel.panel = Mock()
        panel.panel.get_allocation.return_value = Mock(x=800, y=6, width=352, height=400)
        event = Mock(window=window.get_window(), x=950, y=150)
        self.assertFalse(popup.Popup.dismiss_outside(panel, window, event))
        window.destroy.assert_not_called()
        event.x = 100
        self.assertTrue(popup.Popup.dismiss_outside(panel, window, event))
        window.destroy.assert_called_once()
        window.reset_mock()
        self.assertTrue(popup.Popup.key_press(panel, window, Mock(keyval=popup.Gdk.KEY_Escape)))
        window.destroy.assert_called_once()

    def test_stylesheet(self):
        provider = popup.Gtk.CssProvider()
        provider.load_from_path(str(CONFIG / "waybar/css/panel.css"))
