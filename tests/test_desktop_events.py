"""Drive the real shell scripts with isolated fake desktop and power commands."""
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT / "home/.config"
IDLE = CFG / "niri/scripts/swayidle.sh"


class DesktopEvents(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="desktop events ")))
        (self.tmp / "bin").mkdir()
        self.env = dict(os.environ, PATH=f"{self.tmp}/bin:{os.environ['PATH']}",
                        XDG_RUNTIME_DIR=str(self.tmp), XDG_CONFIG_HOME=str(self.tmp),
                        NIRI_SOCKET="", WAYLAND_DISPLAY="wayland-test")
        self.log = self.tmp / "actions"
        self.log.touch()

    def stub(self, command, body):
        path = self.tmp / "bin" / command
        path.write_text("#!/bin/sh\ncd \"$XDG_RUNTIME_DIR\" || exit 1\n" + body + "\n")
        path.chmod(0o755)

    def register_idle(self):
        # Execute the very commands passed to swayidle, including their shell quoting.
        self.stub("swayidle", """
            test -n "$IDLE_SCRIPT" || exit 1
            while [ "$#" -gt 0 ]; do
                case "$1" in
                    timeout) echo "$2 $3"; shift 3 ;;
                    -w) shift ;;
                    *) echo "$1 $2"; shift 2 ;;
                esac
            done
        """)
        self.stub("systemd-ac-power", 'echo "$AC"; test "$AC" = yes')
        self.stub("loginctl", 'if test -e locked; then echo yes; else echo no; fi')
        self.stub("pgrep", "test -e locked")
        self.stub("hyprlock", 'echo lock >> actions; test -e fail || touch locked')
        self.stub("niri", 'echo "$3" >> actions')
        self.stub("systemctl", 'echo "$*" >> actions')
        self.stub("brightnessctl", """
            case "$*" in
                *-m) echo "intel,backlight,678,68%,1000" ;;
                *) echo "$*" >> actions ;;
            esac
        """)
        self.stub("sleep", "/bin/sleep 0.005")
        lines = subprocess.check_output([IDLE], env=self.env, text=True).splitlines()
        self.actions = dict(line.split(" ", 1) for line in lines)

    def idle(self, power, *events, success=True):
        if not hasattr(self, "actions"):
            self.register_idle()
        env = dict(self.env, AC=power, IDLE_SCRIPT=str(IDLE))
        for key in events:
            result = subprocess.run(["sh", "-c", self.actions[str(key)]], env=env,
                                    capture_output=True, text=True, timeout=4)
            self.assertEqual(result.returncode == 0, success, result.stderr)
        return self.log.read_text().splitlines()

    def test_battery_then_plug_in_and_resume(self):
        dim = "-q --class=backlight --device=intel set "
        expected = [dim + "200", "lock", "power-off-monitors"]
        self.assertEqual(self.idle("no", 180, 300, 600), expected)
        self.assertEqual(self.idle("yes", 1200, "resume", "resume"),
                         expected + ["power-on-monitors", dim + "678"])

    def test_ac_timeouts(self):
        self.assertEqual(self.idle("yes", 180, 300), [])
        self.assertEqual(self.idle("yes", 600), ["lock"])
        self.assertEqual(self.idle("yes", 1200), ["lock", "power-off-monitors"])

    def test_battery_suspend_and_wake(self):
        self.assertEqual(self.idle("no", 300, 600, 1200, "before-sleep", "after-resume"),
                         ["lock", "power-off-monitors", "--check-inhibitors=yes --no-block suspend",
                          "power-on-monitors"])

    def test_unconfirmed_lock_blocks_suspend(self):
        (self.tmp / "fail").touch()
        self.assertEqual(self.idle("no", 1200, success=False), ["lock"])

    def test_waybar_display_signals(self):
        (self.tmp / "waybar").mkdir()
        (self.tmp / "waybar/scripts").symlink_to(CFG / "waybar/scripts")
        (self.tmp / "niri").mkdir()
        (self.tmp / "niri/host").symlink_to(ROOT / "hosts/redmibook16")
        self.stub("gdbus", "cat events")
        self.stub("niri", 'data=$(cat outputs); echo query >> actions; echo "$data"')
        self.stub("waybar", 'touch running; basename "$2" >> actions')
        self.stub("pkill", "test -e running && rm running")
        self.stub("pgrep", "test -e running")
        os.mkfifo(self.tmp / "events")
        pipe = os.open(self.tmp / "events", os.O_RDWR)
        self.addCleanup(os.close, pipe)
        manager = subprocess.Popen([CFG / "waybar/scripts/manager.sh"], env=self.env,
                                   start_new_session=True)
        self.addCleanup(manager.wait, 3)
        self.addCleanup(os.killpg, manager.pid, signal.SIGTERM)

        def wait_for(count, timeout=3):
            deadline = time.monotonic() + timeout
            while len(self.log.read_text().splitlines()) < count:
                self.assertIsNone(manager.poll())
                self.assertLess(time.monotonic(), deadline, self.log.read_text())
                time.sleep(0.02)

        outputs = self.tmp / "outputs"
        outputs.write_text('{"eDP-1":{"current_mode":0}}')
        os.write(pipe, b"The name org.gnome.Mutter.DisplayConfig is owned by :1.1\n")
        wait_for(2)
        outputs.write_text('{"eDP-1":{"current_mode":0},"HDMI-A-1":{"current_mode":0}}')
        change = b"/org/gnome/Mutter/DisplayConfig: org.gnome.Mutter.DisplayConfig.MonitorsChanged ()\n"
        os.write(pipe, b"unrelated event\n" + change * 3)
        wait_for(4)
        self.assertEqual(self.log.read_text().splitlines(),
                         ["query", "waybar.jsonc", "query", "waybar-dual.jsonc"])
        # Missing outputs during hotplug must not switch to the generic profile.
        outputs.write_text('{}')
        os.write(pipe, change)
        wait_for(5)
        time.sleep(0.1)
        self.assertTrue((self.tmp / "running").exists())
        outputs.write_text('{"eDP-1":{"current_mode":0}}')
        # No further signal. The manager should retry the failed query on its own.
        wait_for(7, timeout=7)
        self.assertEqual(self.log.read_text().splitlines()[4:], ["query", "query", "waybar.jsonc"])
        (self.tmp / "running").unlink()  # Mod+B
        outputs.write_text('{"HDMI-A-1":{"current_mode":0}}')
        os.write(pipe, change)
        wait_for(8)
        time.sleep(0.1)
        self.assertFalse((self.tmp / "running").exists())
