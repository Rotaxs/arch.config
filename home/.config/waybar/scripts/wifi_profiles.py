"""Resolve a scanned access point to the NetworkManager profiles it can use."""
from dataclasses import dataclass

import gi

gi.require_version("NM", "1.0")
from gi.repository import GLib, NM


@dataclass(frozen=True)
class Profile:
    uuid: str
    name: str
    automatic: bool
    active: bool


def matching_profiles(client, interface, ap):
    device = client.get_device_by_iface(interface)
    if not device or not hasattr(device, "get_access_points"):
        raise RuntimeError("无线网卡不可用，请刷新")
    point = next((p for p in device.get_access_points()
                  if p.get_bssid() and p.get_bssid().lower() == ap["bssid"].lower()), None)
    if (not point or not point.get_ssid()
            or NM.utils_ssid_to_utf8(point.get_ssid().get_data()) != ap["ssid"]):
        raise RuntimeError("热点已变化，请刷新列表")
    active = device.get_active_connection()
    profiles = []
    for saved in client.get_connections():
        # SSID alone cannot distinguish e.g. an open network from a secured one.
        if point.connection_valid(saved) and device.connection_valid(saved):
            profiles.append(Profile(saved.get_uuid(), saved.get_id(),
                                    saved.get_setting_connection().get_autoconnect(),
                                    active is not None and active.get_uuid() == saved.get_uuid()))
    return sorted(profiles, key=lambda profile: not profile.active)


def profiles_for(interface, ap):
    # Keep libnm's D-Bus callbacks off the GTK main context.
    context = GLib.MainContext.new()
    context.push_thread_default()
    try:
        return matching_profiles(NM.Client.new(None), interface, ap)
    finally:
        context.pop_thread_default()
