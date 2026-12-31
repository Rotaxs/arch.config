"""Bluetooth discovery, device management and BlueZ pairing prompts."""
from threading import Event

from bluez import ADAPTER, BlueZ, label
from panel import Gdk, GLib, Gtk, Panel, button, clear, item

BATTERY_ICONS = "󰂎󰁺󰁻󰁼󰁽󰁾󰁿󰂀󰂁󰂂󰁹"


def paired(device):
    return bool(device.get("Paired") or device.get("Bonded"))


def name(device):
    return label(device.get("Alias") or device.get("Address") or "未知设备")


def battery_level(value):
    return f"{BATTERY_ICONS[value // 10]} {value}%"


def device_state(device):
    state = "已连接" if device.get("Connected") else "已配对" if paired(device) else "未配对"
    if device.get("Trusted"):
        state += "  已信任"
    batteries = device.get("batteries", {}).copy()
    total = batteries.pop("", None)
    if total is not None:
        state += f"  {battery_level(total)}"
    if batteries:
        levels = []
        for key, title in (("left", "左"), ("right", "右"), ("case", "盒")):
            if key in batteries:
                levels.append(f"{title} {battery_level(batteries.pop(key))}")
        levels.extend(f"{label(key)} {battery_level(value)}" for key, value in sorted(batteries.items()))
        state += "\n" + "  ".join(levels)
    return state


def pairing_reply(method, code):
    if method == "RequestPasskey":
        if not code.isascii() or not code.isdigit() or len(code) > 6:
            raise ValueError("请输入 1 至 6 位数字")
        return GLib.Variant("(u)", (int(code),))
    if method == "RequestPinCode":
        if not 1 <= len(code.encode()) <= 16:
            raise ValueError("PIN 长度应为 1 至 16 字节")
        return GLib.Variant("(s)", (code,))
    return GLib.Variant("()", ())


class Bluetooth(Panel):
    title = "蓝牙"

    def build(self):
        self.bluez = None
        self.selected = self.prompt = self.request = None
        self.devices = []
        self.stop = Event()
        self.power = button("开启", self.toggle_power)
        self.header.add(self.power)
        self.refresh_button(self.load)
        self.load()

    def load(self):
        self.spinner.start()
        self.refresh.set_sensitive(False)
        self.power.set_sensitive(False)

        def read():
            bluez = self.bluez or BlueZ()
            enabled = bluez.properties(bluez.adapter, ADAPTER)["Powered"]
            return bluez, enabled, bluez.devices() if enabled else []

        self.background(read, self.loaded, self.failed)

    def loaded(self, snapshot):
        self.bluez, self.enabled, devices = snapshot
        self.status.set_tooltip_text(None)
        self.power.set_label("关闭" if self.enabled else "开启")
        self.power.set_sensitive(True)
        self.power.show()
        self.rows.set_sensitive(True)
        self.update(devices)
        if not self.enabled:
            self.spinner.stop()
            self.status.set_text("已关闭")
            self.refresh.set_sensitive(True)
            return

        self.status.set_text("正在扫描…")
        stop = self.stop = Event()

        def publish(devices):
            if not stop.is_set() and not self.destroyed:
                self.update(devices)

        def discover():
            self.bluez.discover(stop, lambda devices: GLib.idle_add(publish, devices))

        def finished(error=None):
            if stop.is_set():
                return
            self.spinner.stop()
            self.refresh.set_sensitive(True)
            if error:
                self.error(error)
            else:
                count = sum(bool(d.get("Connected")) for d in self.devices)
                self.status.set_text(f"已连接 {count} 台" if self.devices else "未发现设备")

        self.background(discover, finished, finished)

    def update(self, devices):
        self.devices = devices
        if self.selected is not None:
            return
        # RSSI changes alone should not replace buttons under the pointer.
        signature = [(d["path"], name(d), paired(d), d.get("Connected"),
                      d.get("Trusted"), d.get("batteries")) for d in devices]
        if getattr(self, "signature", None) == signature:
            return
        self.signature = signature
        clear(self.rows)
        for device in devices:
            connected = device.get("Connected", False)
            state = device_state(device)
            row = item(name(device), state, "󰂱" if connected else "󰂯", connected)
            row.set_tooltip_text(device.get("Address", ""))
            row.connect("clicked", self.choose, device)
            row.connect("button-press-event", self.right_click, device)
            self.rows.add(row)
        self.scroll.show_all()
        self.scroll.set_visible(bool(devices))

    def right_click(self, row, event, device):
        if event.button != Gdk.BUTTON_SECONDARY:
            return False
        if not self.busy and event.type == Gdk.EventType.BUTTON_PRESS:
            if self.selected is row:
                self.collapse()
            else:
                self.options(row, device)
        return True

    def choose(self, row, device):
        if self.busy:
            return
        if device.get("Connected"):
            self.options(row, device)
        elif paired(device):
            self.operate("connect", device)
        else:
            self.confirm(row, "pair", device)

    def expand(self, row, widgets):
        if self.prompt is not None:
            self.prompt.destroy()
        self.selected = row
        self.prompt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, name="login", spacing=5)
        for widget in widgets:
            self.prompt.add(widget)
        self.rows.add(self.prompt)
        self.rows.reorder_child(self.prompt, self.rows.get_children().index(row) + 1)
        self.prompt.show_all()
        self.reveal_form(self.prompt)

    def collapse(self):
        if self.prompt is not None:
            self.prompt.destroy()
        self.selected = self.prompt = None
        self.update(self.devices)

    def options(self, row, device):
        actions = []
        if device.get("Connected"):
            actions.append(button("断开连接", lambda: self.operate("disconnect", device)))
        elif paired(device):
            actions.append(button("连接", lambda: self.operate("connect", device)))
        else:
            actions.append(button("配对并连接", lambda: self.confirm(row, "pair", device)))
        if paired(device):
            text = "取消信任" if device.get("Trusted") else "信任此设备"
            actions.append(button(text, lambda: self.operate("trust", device)))
            actions.append(button("遗忘设备", lambda: self.confirm(row, "forget", device), "forget"))
        self.expand(row, actions)

    def confirm(self, row, action, device):
        pairing = action == "pair"
        text = "配对并信任" if pairing else "遗忘"
        cancel = button("取消", self.collapse)
        self.expand(row, [Gtk.Label(label=f"确认{text}“{name(device)}”？", wrap=True, max_width_chars=24),
                          cancel, button("确认" + text, lambda: self.operate(action, device),
                                         "join" if pairing else "forget")])
        cancel.grab_focus()

    def toggle_power(self):
        self.operate("power", None)

    def operate(self, action, device):
        if self.busy:
            return
        self.busy = True
        self.stop.set()
        self.spinner.start()
        self.refresh.set_sensitive(False)
        self.power.set_sensitive(False)
        self.rows.set_sensitive(False)
        self.status.set_text("正在配对…" if action == "pair" else "正在处理…")
        self.pair_path = device["path"] if action == "pair" else None
        if self.pair_path:
            try:
                self.registration = self.bluez.register(self.agent)
            except GLib.Error as error:
                self.busy = False
                self.pair_path = None
                self.failed(error)
                return
            self.collapse()
            self.scroll.hide()

        def work():
            if action == "power":
                self.bluez.set_property(self.bluez.adapter, ADAPTER, "Powered", not self.enabled)
            else:
                self.bluez.perform(action, device)

        def done(error=None):
            self.busy = False
            if self.pair_path:
                self.reject()
                self.bluez.bus.unregister_object(self.registration)
                self.pair_path = None
                self.signature = None
            self.collapse()
            if error:
                self.failed(error)
            else:
                self.load()

        self.background(work, done, done)

    def failed(self, error):
        self.spinner.stop()
        self.power.set_sensitive(True)
        self.refresh.set_sensitive(True)
        self.rows.set_sensitive(True)
        if self.bluez is not None and self.bluez.bus.is_closed():
            self.bluez = None
            self.power.hide()
            self.scroll.hide()
            self.signature = None
        self.error(error)

    def agent(self, connection, sender, path, interface, method, parameters, invocation):
        if sender != self.bluez.owner:
            invocation.return_dbus_error("org.bluez.Error.Rejected", "Unexpected sender")
            return
        args = parameters.unpack()
        if method in ("Release", "Cancel"):
            self.reject()
            invocation.return_value(GLib.Variant("()", ()))
            return
        if self.destroyed or not self.pair_path or args[0] != self.pair_path:
            invocation.return_dbus_error("org.bluez.Error.Rejected", "Unexpected device")
            return
        self.reject()
        clear(self.rows)
        self.rows.set_sensitive(True)
        message = Gtk.Label(wrap=True, max_width_chars=24, margin=8)
        self.rows.add(message)
        if method in ("DisplayPinCode", "DisplayPasskey"):
            code = args[1] if method == "DisplayPinCode" else f"{args[1]:06d}"
            message.set_text(f"请在蓝牙设备上输入 {code} 并确认")
            invocation.return_value(GLib.Variant("()", ()))
            self.scroll.show_all()
            return
        self.request = invocation
        entry = None
        if method in ("RequestPasskey", "RequestPinCode"):
            message.set_text("请输入设备配对码")
            entry = Gtk.Entry(max_length=6 if method == "RequestPasskey" else 16)
            self.rows.add(entry)
        elif method == "RequestConfirmation":
            message.set_text(f"请核对配对码 {args[1]:06d} 是否一致")
        else:
            message.set_text("允许连接此蓝牙服务？" if method == "AuthorizeService" else "允许配对？")

        def accept():
            if self.request is not invocation:
                return
            try:
                reply = pairing_reply(method, entry.get_text() if entry else "")
            except ValueError as error:
                message.set_text(str(error))
                return
            self.request = None
            self.rows.set_sensitive(False)
            invocation.return_value(reply)

        cancel = button("拒绝", self.reject)
        self.rows.add(cancel)
        self.rows.add(button("确认", accept, "option"))
        self.scroll.show_all()
        if entry is not None:
            entry.connect("activate", lambda _: accept())
            entry.grab_focus()
        else:
            cancel.grab_focus()

    def reject(self):
        if self.request is not None:
            self.request.return_dbus_error("org.bluez.Error.Rejected", "Pairing rejected")
            self.request = None

    def escape(self):
        if self.request is not None:
            self.reject()
            return True
        if self.selected is not None and not self.busy:
            self.collapse()
            return True
        return False

    def closed(self, window):
        super().closed(window)
        self.stop.set()
        self.reject()
        if self.bluez:
            self.bluez.bus.close(None, None, None)
