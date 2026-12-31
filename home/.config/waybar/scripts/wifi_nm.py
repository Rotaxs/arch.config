"""NetworkManager queries and connection commands for the Waybar Wi-Fi panel."""
import os
import subprocess

ENV = {**os.environ, "LC_ALL": "C.UTF-8"}


def notify(message):
    subprocess.run(["notify-send", "Wi-Fi", message], check=False)


def nm(*args, secret=None):
    result = subprocess.run(
        ["nmcli", "--colors", "no", "--wait", "30", *args],
        input=secret, text=True, capture_output=True, env=ENV, timeout=40,
    )
    if result.returncode:
        if secret is not None:
            raise RuntimeError("连接失败，请检查密码或网络状态")
        # Do not include argv or input: password input must never enter notices.
        raise RuntimeError((result.stderr or result.stdout).strip() or "操作失败")
    return result.stdout.rstrip("\n")


def fields(line):
    """Split nmcli terse rows, respecting escaped colons and backslashes."""
    result, current, escaped = [], [], False
    for char in line:
        if escaped:
            current.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == ":":
            result.append("".join(current))
            current = []
        else:
            current.append(char)
    if escaped:
        current.append("\\")
    return result + ["".join(current)]


def label(text):
    return " ".join(text.split())


def devices():
    rows = [fields(line) for line in nm("-t", "-f", "DEVICE,TYPE,STATE",
                                         "device", "status").splitlines()]
    wireless = [row for row in rows if len(row) == 3 and row[1] == "wifi"]
    if not wireless:
        raise RuntimeError("没有找到无线网卡")
    # Prefer a connected interface; never hard-code wlan0.
    wireless.sort(key=lambda row: row[2] != "connected")
    return wireless[0][0]


def networks(interface, rescan=False):
    output = nm("-t", "-f", "IN-USE,SSID,BSSID,SIGNAL,SECURITY",
                "device", "wifi", "list", "ifname", interface,
                "--rescan", "yes" if rescan else "no")
    unique = {}
    for line in output.splitlines():
        row = fields(line)
        if len(row) != 5 or not row[1] or not row[3].isdigit():
            continue
        active, ssid, bssid, strength, security = row
        ap = {"active": active == "*", "ssid": ssid, "bssid": bssid,
              "signal": int(strength), "security": security}
        key = (ssid, security)
        old = unique.get(key)
        if old is None or (ap["active"], ap["signal"]) > (old["active"], old["signal"]):
            unique[key] = ap
    return sorted(unique.values(), key=lambda ap: (not ap["active"], -ap["signal"]))


def saved_profile(ssid):
    for line in nm("-t", "-f", "UUID,TYPE", "connection", "show").splitlines():
        row = fields(line)
        if len(row) != 2 or row[1] != "802-11-wireless":
            continue
        stored = nm("--escape", "no", "-g", "802-11-wireless.ssid",
                    "connection", "show", "uuid", row[0])
        if stored == ssid:
            return row[0]
    return None


def needs_password(ap, uuid):
    if uuid:
        return False
    security = ap["security"].upper()
    if "802.1X" in security or "EAP" in security:
        raise RuntimeError("此网络需要企业认证，请在终端运行 nmtui 配置")
    return security not in ("", "--", "OWE")


def activate(interface, ap, uuid, value=None):
    if uuid:
        nm("connection", "up", "uuid", uuid, "ifname", interface, "ap", ap["bssid"])
    else:
        args = ["device", "wifi", "connect", ap["bssid"], "ifname", interface]
        if value is not None:
            # nmcli --ask reads the secret from stdin rather than argv.
            nm("--ask", *args, secret=value + "\n")
        else:
            nm(*args)
