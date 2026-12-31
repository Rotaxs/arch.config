"""Exercise login restoration without a Wayland session."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "home/.config/wofi/scripts"))
try:
    import wallpaper as wp
except (ImportError, ValueError) as error:
    raise unittest.SkipTest("需要 GdkPixbuf") from error


class WallpaperTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.state = root / "state/wallpaper"
        self.default = root / "images/wallpaper1.png"
        self.default.parent.mkdir()
        self.default.touch()
        self.choice = root / "D'Urville Island.jpg"
        self.choice.touch()
        self.enterContext(patch.multiple(wp, ROOT=root, LAST_IMAGE=self.state))
        self.sync = self.enterContext(patch.object(wp, "sync_overview"))
        self.run_command = self.enterContext(patch.object(wp.subprocess, "run"))

    def restore(self, *displays):
        outputs = [dict(name=f"screen{i}", displaying=d) for i, d in enumerate(displays)]
        self.run_command.return_value = subprocess.CompletedProcess(
            [], 0, json.dumps({"": outputs}))
        with patch.object(wp.time, "monotonic", side_effect=[0, 7]):
            wp.restore_desktop()
        return [c.args[0] for c in self.run_command.call_args_list if c.args[0][1] == "img"]

    def test_empty_cache(self):
        commands = self.restore({"color": "black"})
        self.assertEqual(commands, [["awww", "img", "-o", "screen0", "-t", "none", str(self.default)]])
        self.sync.assert_called_once_with({self.default: ["screen0"]})

    def test_saved_selection_after_cache_cleanup(self):
        wp.remember_image(self.choice)
        commands = self.restore({"color": "black"}, {"image": "/missing"})
        self.assertEqual(commands[0][-1], str(self.choice))
        self.assertEqual(commands[0][3], "screen0,screen1")

    def test_saved_selection_beats_stale_cache(self):
        wp.remember_image(self.choice)
        commands = self.restore({"image": str(self.default)})
        self.assertEqual(commands[0][-1], str(self.choice))
        self.assertEqual(self.state.read_text(), str(self.choice))

    def test_temporarily_missing_selection_is_preserved(self):
        wp.remember_image(self.choice)
        self.choice.unlink()
        self.assertEqual(self.restore({"color": "black"})[0][-1], str(self.default))
        self.assertEqual(self.state.read_text(), str(self.choice))

    def test_distinct_displays(self):
        commands = self.restore({"image": str(self.default)}, {"image": str(self.choice)})
        self.assertEqual([cmd[-1] for cmd in commands], [str(self.default), str(self.choice)])
        self.assertFalse(self.state.exists())
