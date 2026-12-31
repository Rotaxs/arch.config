"""Six output bands for the Waybar music label, active only during playback."""
import os
from pathlib import Path
from shutil import which
import subprocess

from gi.repository import GLib, GLibUnix

BARS = "▁▂▃▄▅▆▇█"
CONFIG = Path(__file__).resolve().parents[1] / "modules/cava.conf"


def pcm_bands(frame):
    # 800 samples at 12 kHz give 15 Hz bins and 15 updates/s.
    import numpy as np
    samples = np.frombuffer(frame, dtype="<i2") / 32768
    bins = np.abs(np.fft.rfft(samples * np.hanning(800))) / 200
    edges = (3, 8, 16, 33, 67, 160, 401)
    peaks = [bins[a:b].max() for a, b in zip(edges, edges[1:])]
    db = 20 * np.log10(np.maximum(peaks, 1e-4))
    return np.clip((db + 65) * 255 / 55, 0, 255).astype("uint8").tobytes()


class Spectrum:
    def __init__(self, update):
        self.update = update
        self.process = None
        self.source = None

    def start(self):
        if self.process:
            return
        if which("cava"):
            command = ["cava", "-p", str(CONFIG)]
            self.size = 6
        else:
            # Existing desktops without cava can use the Pulse output monitor.
            try:
                import numpy
            except ImportError:
                return
            command = ["parec", "--device=@DEFAULT_MONITOR@", "--format=s16le",
                       "--channels=1", "--rate=12000", "--latency-msec=66"]
            self.size = 1600
        try:
            self.process = subprocess.Popen(command, stdout=subprocess.PIPE)
        except OSError:
            return
        self.pending = b""
        self.source = GLibUnix.fd_add_full(
            GLib.PRIORITY_DEFAULT, self.process.stdout.fileno(),
            GLib.IOCondition.IN | GLib.IOCondition.HUP | GLib.IOCondition.ERR, self.read)

    def read(self, fd, condition):
        data = os.read(fd, 8192)
        if not data:
            self.source = None
            self.stop()
            self.update("")
            return False
        self.pending += data
        # Pipes can split frames or deliver several at once. Keep the latest.
        end = len(self.pending) // self.size * self.size
        if end:
            frame = self.pending[end - self.size:end]
            self.pending = self.pending[end:]
            levels = frame if self.size == 6 else pcm_bands(frame)
            self.update("".join(BARS[value >> 5] for value in levels))
        return True

    def stop(self):
        if self.source:
            GLib.source_remove(self.source)
            self.source = None
        if self.process:
            self.process.stdout.close()
            self.process.terminate()
            try:
                self.process.wait(timeout=0.3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.process = None
