"""The login flow is exercised offline, without PAM or the system service manager."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import login

RUNNER = Path("/usr/lib/qt6/bin/qmltestrunner")


class LoginTests(unittest.TestCase):
    def test_switch_next_boot(self):
        run = Mock()
        with patch.object(login, "enabled", side_effect=lambda unit: unit == login.LY):
            login.switch(login.SDDM, login.LY, run)
        self.assertEqual(run.call_args_list, [call("systemctl", "enable", login.SDDM),
                                              call("systemctl", "disable", login.LY)])

    def test_enable_failure_leaves_ly_alone(self):
        run = Mock(side_effect=subprocess.CalledProcessError(1, "systemctl"))
        with patch.object(login, "enabled", return_value=False), self.assertRaises(subprocess.CalledProcessError):
            login.switch(login.SDDM, login.LY, run)
        run.assert_called_once_with("systemctl", "enable", login.SDDM)

    def test_existing_manager(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(login, "SYSTEM", Path(tmp)):
            (Path(tmp) / "display-manager.service").symlink_to("gdm.service")
            with self.assertRaises(ValueError):
                login.check_manager()

    @unittest.skipUnless(RUNNER.is_file(), "Qt Quick Test unavailable")
    def test_theme(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            login.stage(directory)
            shutil.copyfile(ROOT / "tests/tst_login.qml", directory / "tst_login.qml")
            result = subprocess.run([RUNNER, "-input", directory],
                                    env=dict(os.environ, QT_QPA_PLATFORM="offscreen",
                                             QT_QUICK_BACKEND="software", QML_DISABLE_DISK_CACHE="1"),
                                    capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
