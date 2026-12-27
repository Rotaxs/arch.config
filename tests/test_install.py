"""Offline checks. Only the config-only installer runs against temporary homes."""
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import install
import theme


class InstallTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="arch-config test ")
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name)
        self.conf = self.home / ".config"
        self.env = {"HOME": str(self.home), "PATH": os.environ["PATH"], "LANG": "C.UTF-8"}
        self.state = self.home / ".local/state/arch-config"

    def run_config(self, *args, code=0):
        proc = subprocess.run([ROOT / "install.sh", "--config-only", *args],
                              cwd=self.home, env=self.env, text=True, capture_output=True)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        return proc.stdout

    def test_preview_is_read_only(self):
        self.run_config("--dry-run")
        self.run_config("--check", code=1)
        self.run_config("--modules", "unknown", code=2)
        self.run_config("--setup-repos", code=2)
        self.assertFalse(list(self.home.iterdir()))

    def test_hosts_and_idempotence(self):
        for host in ("generic", "redmibook16", "generic"):
            self.run_config("--host", host)
            self.run_config("--host", host, "--check")
            runs = set(self.state.iterdir())
            self.run_config("--host", host)
            self.assertEqual(set(self.state.iterdir()), runs)
            self.assertEqual((self.conf / "niri/host").resolve(), ROOT / "hosts" / host)
            self.assertTrue((self.conf / "wezterm/theme.lua").is_symlink())
            self.assertTrue((self.conf / "fcitx5/conf/classicui.conf").is_symlink())
            self.assertFalse((self.conf / "fish/fish_variables").exists())
            self.assertFalse((self.state / "session-pending").exists())
            for path in (self.conf, self.home / ".local/share", self.home / "Pictures"):
                self.assertFalse([p for p in path.rglob("*") if p.is_symlink() and not p.exists()])

    def test_backup_and_private_data(self):
        data = self.home / ".local/share/fcitx5/rime"
        data.mkdir(parents=True)
        (data / "default.custom.yaml").write_text("old")
        (data / "personal.userdb").write_text("private")
        (data / "luna_pinyin_simp.custom.yaml").symlink_to("missing")
        qt = self.conf / "qt6ct/qt6ct.conf"
        qt.parent.mkdir(parents=True)
        qt.write_text("[SettingsWindow]\ngeometry=keep\n")
        self.run_config("--desktop")
        backup = next(self.state.iterdir()) / "backup"
        old = backup / data.relative_to(self.home)
        self.assertEqual((old / "default.custom.yaml").read_text(), "old")
        self.assertEqual((old / "luna_pinyin_simp.custom.yaml").readlink(), Path("missing"))
        self.assertEqual((data / "personal.userdb").read_text(), "private")
        self.assertIn("geometry=keep", qt.read_text())
        self.assertIn(str(qt.parent), qt.read_text())
        self.run_config("--desktop", "--check")

    def test_legacy_directory_links(self):
        self.conf.mkdir()
        niri = self.conf / "niri"
        niri.symlink_to(ROOT / "home/.config/niri")
        original = (niri / "host").readlink()
        self.run_config("--host", "generic")
        self.assertFalse(niri.is_symlink())
        self.assertEqual((niri / "host").resolve(), ROOT / "hosts/generic")
        self.assertEqual((ROOT / "home/.config/niri/host").readlink(), original)
        self.assertTrue((next(self.state.iterdir()) / "backup/.config/niri").is_symlink())
        self.run_config("--host", "generic", "--check")

    def test_unknown_parent_link_is_not_followed(self):
        other = self.home / "unmanaged"
        other.mkdir()
        self.conf.mkdir()
        (self.conf / "fish").symlink_to(other)
        self.run_config("--desktop", code=1)
        self.assertFalse(list(other.iterdir()))
        self.assertFalse(self.state.exists())

    def test_modules(self):
        self.run_config("--modules", "terminal")
        self.assertTrue((self.conf / "wezterm/wezterm.lua").is_symlink())
        self.assertFalse((self.conf / "niri").exists())
        self.assertFalse((self.conf / "fcitx5").exists())

    @unittest.skipUnless(shutil.which("jq"), "需要 jq")
    def test_waybar(self):
        fake = self.home / "niri"
        fake.write_text('#!/bin/sh\nprintf "%s" "$OUTPUTS"\n')
        fake.chmod(0o755)
        self.env["PATH"] = str(self.home) + ":" + self.env["PATH"]
        self.run_config("--host", "redmibook16")
        for outputs, result in [
            ({"eDP-1": {"current_mode": 0}}, "redmibook16/waybar.jsonc"),
            ({"eDP-1": {"current_mode": 1}, "HDMI-A-1": {"current_mode": 0}},
             "redmibook16/waybar-dual.jsonc"),
            ({"eDP-1": {"current_mode": None}, "HDMI-A-1": {"current_mode": 0}},
             "generic/waybar.jsonc"),
        ]:
            proc = subprocess.check_output([self.conf / "waybar/scripts/start.sh", "--profile"],
                                           env=dict(self.env, OUTPUTS=json.dumps(outputs)), text=True)
            self.assertEqual(Path(proc.strip()).resolve(), ROOT / "hosts" / result)

    def test_package_sources(self):
        pkgs, services = install.read_manifest(install.MODULES, "redmibook16")
        self.assertIn("ly@tty2.service", services)
        self.assertNotIn("greetd.service", services)
        with patch.object(install, "query", side_effect=[set(), {"extra", "core"}]), \
                patch.object(shutil, "which", return_value=None):
            missing, commands = install.package_plan(pkgs)
        self.assertEqual(missing, {"multilib", "archlinuxcn"})
        self.assertIn("archlinuxcn/archlinuxcn-keyring", commands[0])
        self.assertIn("archlinuxcn/paru", commands[1])
        self.assertIn("neovim", commands[1])
        self.assertIn("babry-bin", commands[2])
        self.assertEqual(commands[2][0], "paru")
        self.assertNotIn("sudo", commands[2])
        self.assertNotIn("ly", commands[2])
        with patch.object(install, "query", side_effect=[{p.split("/")[-1] for p in pkgs}, set()]):
            self.assertEqual(install.package_plan(pkgs), (set(), []))

    def test_repo_setup_requires_opt_in(self):
        args = install.argparse.Namespace(interactive=False, setup_repos=False)
        missing = {"multilib", "archlinuxcn"}
        with patch("builtins.print"):
            with self.assertRaises(ValueError):
                install.repo_setup(missing, [], args)
            args.setup_repos = True
            text = install.repo_setup(missing, [], args)
        self.assertIn("[multilib]", text)
        self.assertIn("https://repo.archlinuxcn.org/$arch", text)
        self.assertNotIn("SigLevel", text)
        self.assertEqual("", install.repo_setup(set(), [], args))

    def test_service_plan(self):
        def check(command, **kwargs):
            self.assertEqual(command[:3], ["systemctl", "--root=/", "is-enabled"])
            unit = command[-1]
            return subprocess.CompletedProcess(command, int(unit == "cups.service"), stdout="enabled")
        with patch.object(subprocess, "run", side_effect=check):
            commands = install.service_plan(["ly@tty2.service", "bluetooth.service", "cups.service"])
        self.assertEqual(commands, [["sudo", "systemctl", "enable", "cups.service"],
                                    ["sudo", "systemctl", "disable", "getty@tty2.service"]])

    def test_package_failure_then_retry(self):
        # Keep package managers, systemd, Git and any network out of this test.
        installed = {"archlinuxcn-keyring"}
        calls = []

        def query(name, *args):
            return installed if name == "pacman" else {"core", "extra", "archlinuxcn"}

        def execute(command, **kw):
            calls.append(command)
            if command[:2] == ["sudo", "pacman"]:
                installed.update(p.split("/")[-1] for p in command[4:])
            elif command[0] == "paru":
                if len([c for c in calls if c[0] == "paru"]) == 1:
                    raise subprocess.CalledProcessError(1, command)
                installed.update(command[4:])
            elif command[0] != "niri":
                self.fail(f"unexpected command {command}")
            return subprocess.CompletedProcess(command, 0)

        with patch.object(install, "HOME", self.home), patch.object(install, "STATE", self.state), \
                patch.dict(os.environ, self.env | {"XDG_CONFIG_HOME": "", "XDG_DATA_HOME": ""}), \
                patch.object(install, "query", side_effect=query), \
                patch.object(install, "omf_plan", return_value=[]), \
                patch.object(subprocess, "run", side_effect=execute), \
                patch.object(shutil, "which", return_value="/test"), \
                patch.object(sys, "stdout", io.StringIO()), \
                patch.object(sys, "argv", ["install.sh", "--desktop", "--no-services"]):
            with self.assertRaises(subprocess.CalledProcessError):
                install.main()
            self.assertFalse(self.conf.exists())
            self.assertIn("中断", (next(self.state.iterdir()) / "install.log").read_text())
            self.assertEqual(install.main(), 0)
            self.assertTrue((self.conf / "niri/config.kdl").is_symlink())
            self.assertTrue((self.state / "session-pending").is_file())
            self.assertEqual(install.main(), 0)
        self.assertEqual(len([c for c in calls if c[:2] == ["sudo", "pacman"]]), 1)
        self.assertEqual(len([c for c in calls if c[0] == "paru"]), 2)

    def test_theme(self):
        self.assertTrue(theme.generate(check=True))
        colors = theme.settings()
        colors.update({"accent": "#abcdef", "accent.hex": "abcdef"})
        with patch.object(theme, "settings", return_value=colors):
            outputs = theme.render()
        for subpath in ["niri/colors.kdl", "wofi/css/menu.css", "waybar/css/color.css",
                        "wezterm/theme.lua", "hypr/hyprlock.conf", "qt6ct/colors/aozu.conf"]:
            self.assertIn("abcdef", outputs[ROOT / "home/.config" / subpath])
        self.assertIn("abcdef", outputs[ROOT / "home/.local/share/fcitx5/themes/aozu/theme.conf"])

    def test_config_syntax(self):
        cfg = ROOT / "home/.config"
        for path in [*cfg.glob("waybar/**/*.jsonc"), *ROOT.glob("hosts/*/*.jsonc")]:
            json.loads(re.sub(r"^\s*//.*$", "", path.read_text(), flags=re.M))
        for path in [cfg / "Thunar/uca.xml", cfg / "fontconfig/fonts.conf"]:
            ET.parse(path)
        for interpreter, args, paths in [
            ("bash", ["-n"], [ROOT / "install.sh", *ROOT.glob("scripts/*.sh"), *cfg.glob("**/*.sh")]),
            ("luac", ["-p"], cfg.glob("wezterm/*.lua")),
            ("fish", ["-n"], cfg.glob("fish/**/*.fish")),
        ]:
            if shutil.which(interpreter):
                for path in paths:
                    subprocess.run([interpreter, *args, path], check=True, env=self.env)
        for path in cfg.glob("wofi/scripts/*.py"):
            compile(path.read_text(), str(path), "exec")


if __name__ == "__main__":
    unittest.main()
