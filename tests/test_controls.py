"""Exercise panel routing, device data and actions without changing host state."""
from datetime import date
import json
from pathlib import Path
from types import SimpleNamespace
import sys
from threading import Lock
import unittest
from unittest.mock import Mock, patch

BAR = Path(__file__).resolve().parents[1] / "home/.config/waybar"
sys.path.insert(0, str(BAR / "scripts"))
try:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("GtkLayerShell", "0.1")
    gi.require_version("NM", "1.0")
except (ImportError, ValueError) as error:
    raise unittest.SkipTest("需要桌面模块") from error

import bluetooth_popup as bt
import bluez
import controls
import dropdown
from panel import GLib, Gtk, Panel
import power_popup as power


class PanelTests(unittest.TestCase):
    def test_control_panel_routes(self):
        configs = {}
        for path in (BAR / "modules").glob("*.jsonc"):
            configs.update(json.loads(path.read_text()))
        groups = ("group/connectivity", "group/control", "group/session")
        modules = [key for group in groups for key in configs[group]["modules"]]
        self.assertEqual(modules, ["network", "bluetooth", "pulseaudio", "backlight",
                                   "battery", "idle_inhibitor", "custom/power"])
        self.assertEqual(set(configs["idle_inhibitor"]["format-icons"]), {"activated", "deactivated"})
        commands = [configs[key]["on-click"] for key in modules
                    if key not in {"battery", "idle_inhibitor"}]
        commands.append(configs["clock"]["on-click"])
        commands.append(configs["custom/notification"]["on-click"])
        commands.append(configs["custom/music"]["on-click"])
        self.assertEqual(set(commands), {f'python3 "$HOME/.config/waybar/scripts/dropdown.py" {kind}'
                                        for kind in dropdown.panels()})
        self.assertIn("set-mute", configs["pulseaudio"]["on-click-right"])
        self.assertIn("brightness.sh", configs["backlight"]["on-scroll-up"])

    def test_dropdown_centers_and_edge_clamping(self):
        # Distances from the right of the bar, independent of output width.
        for name, width, gap in [
            ("notification", 380, 204), ("wifi", 352, 160),
            ("bluetooth", 352, 114), ("audio", 352, 46),
            ("brightness", 352, 10), ("power", 374, 10),
        ]:
            with self.subTest(name=name):
                cmd = Mock()
                cmd.get_arguments.return_value = ["dropdown.py", name]
                app = SimpleNamespace()
                with patch.object(Panel, "open") as opened:
                    opened.side_effect = lambda _: self.prepare_overlay(app.current, width)
                    self.assertEqual(dropdown.command(app, cmd), 0)
                panel = app.current
                panel.panel.set_halign.assert_called_once_with(Gtk.Align.END)
                panel.panel.set_margin_end.assert_called_once_with(gap)
                self.assertEqual(panel.window.connect.call_args.args[0], "size-allocate")

    @staticmethod
    def prepare_overlay(panel, width):
        panel.panel, panel.window = Mock(), Mock()
        panel.panel.get_size_request.return_value = (width, -1)
        # The initial GTK allocation is only the panel width, before the
        # compositor configures the full-screen layer surface.
        panel.panel.get_allocated_width.return_value = width
        panel.window.get_allocated_width.return_value = width
        panel.window.get_allocation.return_value = Mock(width=width)

    def test_resize_defers_margin_changes_until_after_allocation(self):
        panel = Panel()
        self.prepare_overlay(panel, 352)
        panel.anchor(344, from_right=True)
        panel.panel.set_margin_end.assert_called_once_with(168)
        resize = panel.window.connect.call_args.args[1]
        panel.panel.get_margin_end.return_value = 168
        panel.panel.set_margin_end.reset_mock()

        with patch.object(GLib, "idle_add") as idle:
            panel.panel.get_allocated_width.return_value = 400
            panel.window.get_allocated_width.return_value = 1280
            resize(panel.window, Mock(width=1280))
            panel.panel.set_margin_end.assert_not_called()
            idle.call_args.args[0]()
            panel.panel.set_margin_end.assert_called_once_with(144)

            panel.window.get_allocated_width.return_value = 480
            resize(panel.window, Mock(width=480))
            idle.call_args.args[0]()
            panel.panel.set_margin_end.assert_called_with(70)

            resize(panel.window, Mock(width=480))
            panel.closed(panel.window)
            panel.panel.set_margin_end.reset_mock()
            idle.call_args.args[0]()
            panel.panel.set_margin_end.assert_not_called()

    def test_clock_hover_and_calendar(self):
        clock = json.loads((BAR / "modules/clock.jsonc").read_text())["clock"]
        self.assertTrue(clock["tooltip"])
        self.assertNotIn("{calendar}", clock["tooltip-format"])
        self.assertTrue(clock["on-click"].endswith('dropdown.py" calendar'))
        self.assertIs(dropdown.panels()["calendar"], controls.Calendar)
        panel = controls.Calendar()
        panel.calendar = calendar = Mock()
        panel.year_label, panel.month_label = Mock(), Mock()
        with patch.object(controls, "date") as dates:
            dates.today.return_value = date(2028, 2, 29)
            panel.go_today()
            calendar.select_month.assert_called_once_with(1, 2028)
            calendar.select_day.assert_called_once_with(29)
            for year, month in [(2028, 1), (2028, 2), (2029, 1)]:
                calendar.get_date.return_value = (year, month, 1)
                panel.update_month(calendar)
                panel.year_label.set_text.assert_called_with(f"{year}年")
                panel.month_label.set_text.assert_called_with(f"{month + 1}月")
            self.assertEqual(calendar.clear_marks.call_count, 3)
            calendar.mark_day.assert_called_once_with(29)

    def test_calendar_navigation(self):
        panel = controls.Calendar()
        panel.calendar = Mock()
        for current, delta, target in [
            ((2026, 11, 31), 1, (2027, 0, 31)),
            ((2027, 0, 1), -1, (2026, 11, 1)),
            ((2028, 0, 31), 1, (2028, 1, 29)),
            ((2028, 1, 29), -12, (2027, 1, 28)),
            ((2028, 1, 29), 12, (2029, 1, 28)),
        ]:
            with self.subTest(current=current, delta=delta):
                panel.calendar.get_date.return_value = current
                panel.shift_month(delta)
                year, month, day = target
                panel.calendar.select_month.assert_called_with(month, year)
                panel.calendar.select_day.assert_called_with(day)

    def test_toggle_and_switch(self):
        class Example:
            def open(self, app):
                self.destroyed = False
                self.window = Mock()
                self.window.destroy.side_effect = lambda: setattr(self, "destroyed", True)

        class Other(Example):
            pass

        app = SimpleNamespace()
        dropdown.toggle(app, Example)
        first = app.current
        dropdown.toggle(app, Other)
        self.assertTrue(first.destroyed)
        self.assertIsInstance(app.current, Other)
        dropdown.toggle(app, Other)
        self.assertTrue(app.current.destroyed)

    def test_battery_hover_only(self):
        config = json.loads((BAR / "modules/battery.jsonc").read_text())["battery"]
        self.assertTrue(config["tooltip"])
        self.assertFalse(any(key.startswith("on-click") for key in config))
        self.assertNotIn("battery", dropdown.panels())
        for state in ("charging", "discharging", "full", "plugged"):
            tooltip = config["tooltip-format-" + state]
            self.assertIn("{health}", tooltip)
            self.assertIn("{capacity}", tooltip)
            if state in ("charging", "discharging"):
                self.assertIn("{time}", tooltip)
                self.assertIn("{power:", tooltip)
            else:
                self.assertNotIn("{time}", tooltip)
        self.assertNotIn("events", config)
        events = json.loads((BAR / "modules/battery-events.jsonc").read_text())["battery"]["events"]
        self.assertIn("on-discharging-critical", events)

    def test_backlight_presets_target_the_correct_device(self):
        panel = controls.Brightness()
        panel.rows = Mock()
        panel.slider = Mock()
        with patch.object(controls, "command", return_value="intel,backlight,800,40%,2000"), \
                patch.object(controls, "Gtk"), patch.object(controls, "button") as button:
            panel.render(panel.read())
            _, level, minimum, build = panel.slider.call_args.args
            self.assertEqual((level, minimum), (40, 1))
            self.assertEqual(build(75), ("brightnessctl", "--class=backlight", "--device", "intel", "set", "75%"))
            button.call_args_list[1].args[1]()
            panel.slider.return_value.set_value.assert_called_once_with(30)

    def test_audio_devices_and_slider_targets(self):
        def device(name):
            return {"name": name, "volume": {"left": {"value": 32768}}, "mute": False}

        devices = [device("speakers.monitor"), device("mic")]
        with patch.object(controls, "command", side_effect=[json.dumps(devices), "mic"]):
            source = controls.audio_devices("source")
        self.assertEqual(source, ("mic", [device("mic")]))
        panel = controls.Audio()
        panel.rows, panel.slider, panel.reload = Mock(), Mock(), Mock()
        with patch.object(controls, "Gtk") as gtk, patch.object(controls, "button") as button:
            panel.render({"sink": ("speakers", [device("speakers"), device("headphones")]),
                          "source": source})
            volume = panel.slider.call_args_list[0].args
            self.assertEqual(volume[1], 50)
            self.assertEqual(volume[3](75), ("pactl", "set-sink-volume", "speakers", "75%"))
            button.call_args.args[1]()
            panel.reload.assert_called_with("pactl", "set-source-mute", "mic", "toggle")
            signal, select, name = gtk.Button.return_value.connect.call_args.args
            self.assertEqual((signal, name), ("clicked", "headphones"))
            select(None, name)
            panel.reload.assert_called_with("pactl", "set-default-sink", "headphones")

    def test_power_strip(self):
        panel = power.Power()
        panel.header, panel.panel, panel.rows, panel.scroll = Mock(), Mock(), Mock(), Mock()
        panel.rows.get_children.return_value = []
        with patch.object(power, "Gtk") as gtk:
            strip = Mock()
            tiles = [Mock() for _ in power.ACTIONS]
            images = [Mock() for _ in power.ACTIONS]
            gtk.Box.side_effect = [strip] + [Mock() for _ in tiles]
            gtk.Button.side_effect = tiles
            gtk.Image.new_from_icon_name.side_effect = images
            panel.build()
            panel.header.hide.assert_called_once()
            panel.rows.add.assert_called_once_with(strip)
            layout = gtk.Box.call_args_list[0].kwargs
            self.assertEqual(layout["orientation"], gtk.Orientation.HORIZONTAL)
            self.assertTrue(layout["homogeneous"])
            self.assertEqual(strip.add.call_count, 5)
            for i, (name, icon, command) in enumerate(power.ACTIONS):
                self.assertEqual(gtk.Image.new_from_icon_name.call_args_list[i].args[0], icon)
                images[i].set_pixel_size.assert_called_once_with(32)
                self.assertEqual(gtk.Label.call_args_list[i].kwargs["label"], name)
                tiles[i].connect.assert_called_once_with("clicked", panel.select, name, command)

    def test_power_actions_require_confirmation(self):
        for name, _, args in power.ACTIONS[:3]:
            panel = power.Power()
            panel.rows, panel.scroll, panel.perform = Mock(), Mock(), Mock()
            panel.rows.get_children.return_value = []
            with patch.object(power, "Gtk"), patch.object(power, "button") as button, \
                    patch.object(panel, "build") as back:
                panel.select(None, name, args)
                panel.perform.assert_not_called()
                self.assertTrue(panel.escape())
                back.assert_called_once()
                panel.perform.assert_not_called()
                panel.select(None, name, args)
                button.call_args.args[1]()
                panel.perform.assert_called_once_with(name, args)


class BluetoothTests(unittest.TestCase):
    def test_battery_refresh_and_disconnect(self):
        controller = bluez.BlueZ.__new__(bluez.BlueZ)
        controller.adapter = "/adapter"
        info = {"Adapter": "/adapter", "Connected": True, "Paired": True, "Trusted": True}
        device = {bluez.DEVICE: info}
        controller.objects = Mock(return_value={"/mouse": device})
        panel = bt.Bluetooth()
        panel.selected = None
        panel.rows, panel.scroll = Mock(), Mock()
        panel.rows.get_children.return_value = []
        with patch.object(bt, "item") as item:
            panel.update(controller.devices())
            self.assertEqual(item.call_args.args[1], "已连接  已信任")
            for value, icon in ((100, "󰁹"), (85, "󰂁"), (0, "󰂎")):
                device[bluez.BATTERY] = {"Percentage": value}
                panel.update(controller.devices())
                self.assertEqual(item.call_args.args[1], f"已连接  已信任  {icon} {value}%")
            device[bluez.BATTERY] = {"Source": "HID"}
            panel.update(controller.devices())
            self.assertEqual(item.call_args.args[1], "已连接  已信任")
            info["Connected"] = False
            device[bluez.BATTERY] = {"Percentage": 80}
            panel.update(controller.devices())
            self.assertEqual(item.call_args.args[1], "已配对  已信任")

    def test_component_batteries(self):
        controller = bluez.BlueZ.__new__(bluez.BlueZ)
        controller.adapter = "/adapter"
        controller.objects = Mock(return_value={
            "/buds": {bluez.DEVICE: {"Adapter": "/adapter", "Connected": True}},
            "/a": {bluez.BATTERY: {"Device": "/buds", "Identifier": "case", "Percentage": 90}},
            "/b": {bluez.BATTERY: {"Device": "/buds", "Identifier": "right", "Percentage": 70}},
            "/c": {bluez.BATTERY: {"Device": "/buds", "Identifier": "left", "Percentage": 65}},
            "/d": {bluez.BATTERY: {"Device": "/other", "Identifier": "left", "Percentage": 10}},
        })
        device, = controller.devices()
        self.assertEqual(bt.device_state(device), "已连接\n左 󰁿 65%  右 󰂀 70%  盒 󰂂 90%")

    def test_cache_before_discovery(self):
        panel = bt.Bluetooth()
        panel.power, panel.rows, panel.status = Mock(), Mock(), Mock()
        panel.spinner, panel.refresh = Mock(), Mock()
        panel.update, panel.background = Mock(), Mock()
        devices = [{"Connected": True}]
        panel.loaded((Mock(), True, devices))
        panel.update.assert_called_once_with(devices)
        panel.background.assert_called_once()
        panel.stop.set()
        panel.loaded((Mock(), False, []))
        panel.background.assert_called_once()

    def test_scan_cleanup_and_device_removal(self):
        controller = bluez.BlueZ.__new__(bluez.BlueZ)
        controller.call, controller.discovery, controller.adapter = Mock(), Lock(), "/adapter"
        stop = Mock()
        stop.is_set.return_value = False
        stop.wait.return_value = False
        controller.devices = Mock(side_effect=RuntimeError("offline"))
        with self.assertRaises(RuntimeError):
            controller.discover(stop, Mock())
        self.assertEqual([c.args[2] for c in controller.call.call_args_list],
                         ["StartDiscovery", "StopDiscovery"])
        controller.perform("forget", {"path": "/adapter/device"})
        self.assertEqual(controller.call.call_args.args[2], "RemoveDevice")
        self.assertEqual(controller.call.call_args.args[3].unpack(), ("/adapter/device",))

    def test_pair_and_trust_only_after_success(self):
        controller = bluez.BlueZ.__new__(bluez.BlueZ)
        controller.set_property, controller.call = Mock(), Mock()
        controller.pair = Mock(side_effect=RuntimeError("cancelled"))
        with self.assertRaises(RuntimeError):
            controller.perform("pair", {"path": "/device"})
        controller.set_property.assert_not_called()
        controller.call.assert_not_called()
        controller.pair.side_effect = None
        controller.properties = Mock(return_value={"Connected": False})
        controller.perform("pair", {"path": "/device"})
        controller.set_property.assert_called_once_with("/device", bluez.DEVICE, "Trusted", True)
        controller.call.assert_called_once_with("/device", bluez.DEVICE, "Connect")

    def test_device_menu_toggle_and_pair_confirmation(self):
        panel = bt.Bluetooth()
        panel.selected = None
        panel.options, panel.collapse, panel.confirm, panel.operate = Mock(), Mock(), Mock(), Mock()
        row = Mock()
        event = Mock(button=3, type=bt.Gdk.EventType.BUTTON_PRESS)
        self.assertTrue(panel.right_click(row, event, {}))
        panel.options.assert_called_once_with(row, {})
        panel.selected = row
        self.assertTrue(panel.right_click(row, event, {}))
        panel.collapse.assert_called_once()
        panel.choose(row, {})
        panel.confirm.assert_called_once_with(row, "pair", {})
        panel.operate.assert_not_called()

    def test_agent_reply_and_cancellation(self):
        self.assertEqual(bt.pairing_reply("RequestPasskey", "000012").unpack(), (12,))
        self.assertEqual(bt.pairing_reply("RequestPinCode", "0012").unpack(), ("0012",))
        for value in ("", "1234567", "1e3"):
            with self.assertRaises(ValueError):
                bt.pairing_reply("RequestPasskey", value)
        panel = bt.Bluetooth()
        panel.bluez = SimpleNamespace(owner="bluez")
        panel.pair_path = "/device"
        panel.rows, panel.scroll = Mock(), Mock()
        panel.rows.get_children.return_value = []
        panel.request = None
        args = bt.GLib.Variant("(ou)", ("/device", 1234))
        invocation = Mock()
        panel.agent(None, "other", None, None, "RequestConfirmation", args, invocation)
        invocation.return_dbus_error.assert_called_once()
        invocation.reset_mock()
        with patch.object(bt, "Gtk") as gtk, patch.object(bt, "button"):
            panel.agent(None, "bluez", None, None, "RequestConfirmation", args, invocation)
            self.assertIn("001234", gtk.Label.return_value.set_text.call_args.args[0])
            invocation.return_value.assert_not_called()
            self.assertTrue(panel.escape())
            invocation.return_dbus_error.assert_called_once()
