#!/usr/bin/env python3
"""Install the Niri greeter for the next boot without touching the active login."""
import argparse
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "etc/sddm"
THEME = Path("/usr/share/sddm/themes/arch-niri")
DROPIN = Path("/etc/sddm.conf.d/90-arch-niri.conf")
SYSTEM = Path("/etc/systemd/system")
LY = "ly@tty2.service"
SDDM = "sddm.service"


def check_manager():
    alias = SYSTEM / "display-manager.service"
    if (alias.exists() or alias.is_symlink()) and alias.resolve().name != SDDM:
        raise ValueError(f"保留已有登录管理器 {alias.resolve()}，未切换。")
    for unit in (SYSTEM / "multi-user.target.wants").glob("ly@*.service"):
        if unit.name != LY:
            raise ValueError(f"检测到 {unit.name}，未切换。")


def enabled(unit):
    return subprocess.run(["systemctl", "--root=/", "is-enabled", "--quiet", unit],
                          stderr=subprocess.DEVNULL).returncode == 0


def switch(target, old, run):
    # Enable the replacement first. Never stop the service owning the live TTY.
    already_enabled = enabled(target)
    if not already_enabled:
        run("systemctl", "enable", target)
    if enabled(old):
        try:
            run("systemctl", "disable", old)
        except subprocess.CalledProcessError:
            if not already_enabled and enabled(old):
                run("systemctl", "disable", target)
            raise


def stage(directory):
    for name in ("Main.qml", "Style.qml", "metadata.desktop"):
        shutil.copyfile(SOURCE / name, directory / name)
    # Copy as the invoking user. SDDM must not load code from a user-writable tree.
    image = Path.home() / ".config/hypr/lock-background.png"
    if image.is_file():
        shutil.copyfile(image, directory / "background.png")
    else:
        print("未找到锁屏背景，暂用深色底。首次设置壁纸后运行 python3 scripts/login.py --theme。")


def main():
    parser = argparse.ArgumentParser(description="为下次开机安装 SDDM 主题并从 Ly 切换到 SDDM。")
    opts = parser.add_mutually_exclusive_group()
    opts.add_argument("--theme", action="store_true", help="仅更新主题和模糊背景")
    opts.add_argument("--preview", action="store_true", help="用已安装的 SDDM 预览，不切换服务")
    opts.add_argument("--restore-ly", action="store_true", help="下次开机恢复 Ly")
    parser.add_argument("--dry-run", action="store_true", help="只列出系统操作")
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error("请以普通用户运行，脚本只在系统操作时调用 sudo")

    def run(*command):
        print(shlex.join(["sudo", *map(str, command)]), flush=True)
        if not args.dry_run:
            subprocess.run(["sudo", *command], check=True)

    if not args.preview and not args.theme:
        check_manager()
    if args.restore_ly:
        if not Path("/usr/lib/systemd/system/ly@.service").is_file():
            run("pacman", "-S", "--needed", "ly")
        switch(LY, SDDM, run)
        return

    if not args.preview and not args.theme:
        if not Path("/usr/share/wayland-sessions/niri.desktop").is_file():
            raise ValueError("请先安装 Niri，未切换登录管理器。")
        target = subprocess.check_output(["systemctl", "--root=/", "get-default"], text=True).strip()
        if target != "graphical.target":
            raise ValueError(f"当前开机目标为 {target}，需要 graphical.target 才能启动 SDDM。")
    if not shutil.which("sddm-greeter-qt6"):
        if args.preview or args.theme:
            raise ValueError("未安装 SDDM，请先运行 sudo pacman -S --needed sddm")
        run("pacman", "-S", "--needed", "sddm")

    with tempfile.TemporaryDirectory(prefix="arch-niri-") as tmp:
        directory = Path(tmp)
        stage(directory)
        if args.preview:
            subprocess.run(["sddm-greeter-qt6", "--test-mode", "--theme", tmp], check=True)
            return
        if not args.dry_run:
            subprocess.run(["/usr/lib/qt6/bin/qmllint", "--unqualified", "disable",
                            str(directory / "Main.qml")], check=True)
        run("install", "-d", "-m755", THEME)
        run("install", "-m644", *sorted(directory.iterdir()), THEME)
        run("install", "-Dm644", SOURCE / "arch-niri.conf", DROPIN)

    if not args.theme:
        switch(SDDM, LY, run)
    if not args.dry_run:
        print("主题已安装。服务切换在下次开机生效，当前会话未中断。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"登录界面配置失败：{exc}")
