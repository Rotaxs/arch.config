"""BlueZ access on a private D-Bus connection owned by one panel."""
from threading import Lock

from gi.repository import Gio, GLib

ADAPTER = "org.bluez.Adapter1"
DEVICE = "org.bluez.Device1"
BATTERY = "org.bluez.Battery1"
AGENT_PATH = "/org/waybar/BluetoothAgent"
AGENT_XML = """
<node><interface name="org.bluez.Agent1">
  <method name="Release"/>
  <method name="Cancel"/>
  <method name="RequestPinCode"><arg type="o" direction="in"/><arg type="s" direction="out"/></method>
  <method name="RequestPasskey"><arg type="o" direction="in"/><arg type="u" direction="out"/></method>
  <method name="DisplayPinCode"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
  <method name="DisplayPasskey"><arg type="o" direction="in"/><arg type="u" direction="in"/><arg type="q" direction="in"/></method>
  <method name="RequestConfirmation"><arg type="o" direction="in"/><arg type="u" direction="in"/></method>
  <method name="RequestAuthorization"><arg type="o" direction="in"/></method>
  <method name="AuthorizeService"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
</interface></node>
"""


def label(text):
    return " ".join(str(text).split())


class BlueZ:
    def __init__(self):
        address = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SYSTEM, None)
        flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
        self.bus = Gio.DBusConnection.new_for_address_sync(address, flags, None, None)
        self.bus.set_exit_on_close(False)
        self.discovery = Lock()
        self.owner = self.bus.call_sync(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
            "GetNameOwner", GLib.Variant("(s)", ("org.bluez",)),
            None, Gio.DBusCallFlags.NONE, 5000, None).unpack()[0]
        adapters = [(path, interfaces[ADAPTER]) for path, interfaces in self.objects().items()
                    if ADAPTER in interfaces]
        if not adapters:
            raise RuntimeError("没有找到蓝牙适配器，请检查蓝牙服务或设备")
        adapters.sort(key=lambda item: (not item[1].get("Powered", False), item[0]))
        self.adapter = adapters[0][0]

    def call(self, path, interface, method, parameters=None, timeout=30000):
        return self.bus.call_sync(self.owner, path, interface, method, parameters,
                                  None, Gio.DBusCallFlags.NONE, timeout, None)

    def objects(self):
        return self.call("/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects",
                         timeout=5000).unpack()[0]

    def properties(self, path, interface):
        return self.call(path, "org.freedesktop.DBus.Properties", "GetAll",
                         GLib.Variant("(s)", (interface,)), timeout=5000).unpack()[0]

    def set_property(self, path, interface, name, value):
        self.call(path, "org.freedesktop.DBus.Properties", "Set",
                  GLib.Variant("(ssv)", (interface, name, GLib.Variant("b", value))))

    def devices(self):
        objects = self.objects()
        batteries = {}
        for path, interfaces in objects.items():
            battery = interfaces.get(BATTERY)
            if not battery:
                continue
            percentage = battery.get("Percentage")
            if percentage is not None and 0 <= percentage <= 100:
                # Component batteries refer to their parent via Device.
                parent = battery.get("Device", path)
                batteries.setdefault(parent, {})[battery.get("Identifier", "")] = percentage

        devices = []
        for path, interfaces in objects.items():
            info = interfaces.get(DEVICE)
            if info is not None and info.get("Adapter") == self.adapter:
                devices.append({**info, "path": path,
                                "batteries": batteries.get(path, {}) if info.get("Connected") else {}})
        return sorted(devices, key=lambda d: (not d.get("Connected", False),
                      not d.get("Paired", False), label(d.get("Alias", "")).casefold()))

    def discover(self, stop, publish):
        # A fast refresh can arrive while the previous StopDiscovery is in flight.
        with self.discovery:
            if not stop.is_set():
                self._discover(stop, publish)

    def _discover(self, stop, publish):
        self.call(self.adapter, ADAPTER, "StartDiscovery")
        try:
            for _ in range(8):
                if stop.wait(1):
                    break
                publish(self.devices())
        finally:
            self.call(self.adapter, ADAPTER, "StopDiscovery")

    def register(self, handler):
        # Register on the GTK thread so the agent can present inline prompts.
        info = Gio.DBusNodeInfo.new_for_xml(AGENT_XML)
        return self.bus.register_object(AGENT_PATH, info.interfaces[0], handler, None, None)

    def pair(self, path):
        manager = "org.bluez.AgentManager1"
        self.call("/org/bluez", manager, "RegisterAgent",
                  GLib.Variant("(os)", (AGENT_PATH, "KeyboardDisplay")))
        try:
            self.call(path, DEVICE, "Pair", timeout=90000)
        except GLib.Error:
            try:
                self.call(path, DEVICE, "CancelPairing", timeout=5000)
            except GLib.Error:
                pass
            raise
        finally:
            self.call("/org/bluez", manager, "UnregisterAgent", GLib.Variant("(o)", (AGENT_PATH,)))

    def perform(self, action, device):
        path = device["path"]
        if action == "forget":
            self.call(self.adapter, ADAPTER, "RemoveDevice", GLib.Variant("(o)", (path,)))
        elif action == "trust":
            self.set_property(path, DEVICE, "Trusted", not device.get("Trusted", False))
        elif action == "disconnect":
            self.call(path, DEVICE, "Disconnect")
        elif action in ("pair", "connect"):
            if action == "pair":
                self.pair(path)
                self.set_property(path, DEVICE, "Trusted", True)
            if not self.properties(path, DEVICE).get("Connected"):
                self.call(path, DEVICE, "Connect")
        else:
            raise ValueError(action)
