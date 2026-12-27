"""Arch post-install entry point. Run as the owner of the target home."""
import argparse
from datetime import datetime
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

import deploy
from theme import ROOT, generate

MODULES = {
    "base": "基础工具与网络", "desktop": "Niri 桌面、Ly、音频与蓝牙",
    "terminal": "WezTerm、Fish 与 Oh My Fish", "fonts": "字体", "ime": "Fcitx5 与雾凇拼音",
    "development": "C++、Neovim 与 VS Code", "embedded": "ARM GCC 和 OpenOCD",
    "office": "办公、浏览器、通讯与排版", "multimedia": "影音与录屏",
    "virtualization": "QEMU 和 libvirt", "printing": "CUPS 和 HP 打印",
    "ai": "本地模型与开发工具", "gaming": "Steam",
}
DESKTOP = {"base", "desktop", "terminal", "fonts", "ime"}
OMF = {
    "": "oh-my-fish/oh-my-fish",
    "themes/default": "oh-my-fish/theme-default",
    "themes/kovial": "sokryptk/kovial",
    "themes/kawasaki": "hastinbe/theme-kawasaki",
}
HOME = Path.home().resolve()
STATE = Path(os.getenv("XDG_STATE_HOME") or HOME / ".local/state") / "arch-config"


def arguments():
    p = argparse.ArgumentParser(prog="./install.sh", description="恢复已安装的 Arch Linux。默认交互选择模块。")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--desktop", action="store_true", help="日常桌面五件套")
    group.add_argument("--full", action="store_true", help="全部模块（包括 Steam）")
    group.add_argument("--modules", help="按逗号选择 " + ",".join(MODULES))
    p.add_argument("--host", choices=["auto", "generic", "redmibook16"], default="auto")
    p.add_argument("--config-only", action="store_true", help="只部署用户文件，不联网、不提权")
    p.add_argument("--no-services", action="store_true", help="不启用系统服务")
    p.add_argument("--setup-repos", action="store_true", help="备份后按需追加 archlinuxcn 或 multilib，安装所需密钥环")
    p.add_argument("--ly-theme", action="store_true", help="同时合并 Ly 的四种颜色")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="预览变更，不写入")
    mode.add_argument("--check", action="store_true", help="检查差异，有差异返回 1")
    args = p.parse_args()
    if args.setup_repos and args.config_only:
        p.error("--config-only 不修改软件源")
    args.interactive = not (args.desktop or args.full or args.modules is not None
                            or args.check or args.dry_run or args.config_only)
    if args.host == "auto":
        product = Path("/sys/class/dmi/id/product_name")
        try:
            model = product.read_text().strip()
        except OSError:
            model = ""
        args.host = "redmibook16" if model == "REDMI Book Pro 16 2025" else "generic"
    if args.full:
        chosen = set(MODULES)
    elif args.modules is not None:
        chosen = {name.strip() for name in args.modules.split(",")}
        if not chosen <= MODULES.keys():
            p.error("未知或空模块 " + ", ".join(chosen - MODULES.keys()))
    elif args.desktop or args.check or args.dry_run or args.config_only:
        chosen = DESKTOP.copy()
        if args.config_only and not args.desktop:
            chosen.add("development")
    else:
        if not sys.stdin.isatty():
            p.error("非交互安装请指定 --desktop、--modules 或 --full")
        print(f"设备 {args.host}，默认选择 1–5，选 desktop 时自动包含其依赖。")
        for index, (name, title) in enumerate(MODULES.items(), 1):
            print(f"{index:2}  {name:<15} {title}")
        raw = input("输入编号，以空格分隔。回车使用默认，all 全选，q 退出 > ").strip()
        if raw == "q":
            raise SystemExit(0)
        if raw == "all":
            chosen = set(MODULES)
        elif not raw:
            chosen = DESKTOP.copy()
        else:
            ids = raw.replace(",", " ").split()
            if not ids or not all(i.isdecimal() and 1 <= int(i) <= len(MODULES) for i in ids):
                p.error("模块编号无效")
            chosen = {list(MODULES)[int(i)-1] for i in ids}
    if "desktop" in chosen:
        chosen.update(DESKTOP)
    if chosen & {"terminal", "ime"}:
        chosen.add("fonts")
    if args.ly_theme and (args.config_only or "desktop" not in chosen):
        p.error("--ly-theme 仅适用于包含桌面的软件安装")
    args.modules = [name for name in MODULES if name in chosen]
    return args


def lines(path):
    return [value for row in path.read_text().splitlines()
            if (value := row.partition("#")[0].strip())]


def read_manifest(modules, host):
    pkgs, services = [], []
    for name in modules:
        pkgs += lines(ROOT / "packages" / f"{name}.txt")
        units = ROOT / "packages" / f"{name}.services"
        if units.exists():
            services += lines(units)
    if "desktop" in modules or "gaming" in modules or "ai" in modules:
        pkgs += lines(ROOT / "hosts" / host / "packages.txt")
    games = ROOT / "hosts" / host / "gaming.txt"
    if "gaming" in modules and games.is_file():
        pkgs += lines(games)
    for item in pkgs + services:
        if not re.fullmatch(r"(?:(?:archlinuxcn|multilib|aur)/)?[A-Za-z0-9][a-zA-Z0-9@+.\-_]*", item):
            raise ValueError(f"清单条目无效 {item}")
    return list(dict.fromkeys(pkgs)), services


def query(*command):
    return set(subprocess.check_output(command, text=True).splitlines())


def package_plan(packages):
    installed = query("pacman", "-Qq")
    repos = query("pacman-conf", "--repo-list")
    needed = [pkg for pkg in packages if pkg.split("/")[-1] not in installed]
    aur = [pkg[4:] for pkg in needed if pkg.startswith("aur/")]
    native = [pkg for pkg in needed if not pkg.startswith("aur/")]
    commands = []
    helper = "paru" if shutil.which("paru") else "yay" if shutil.which("yay") else None
    if aur:
        native.extend(pkg for pkg in ("base-devel", "git") if pkg not in installed)
        if not helper:
            native.append("archlinuxcn/paru")
            helper = "paru"
    absent = {pkg.split("/")[0] for pkg in native if "/" in pkg} - repos
    if any(pkg.startswith("archlinuxcn/") for pkg in native) and "archlinuxcn-keyring" not in installed:
        commands.append(["sudo", "pacman", "-Syu", "--needed", "archlinuxcn/archlinuxcn-keyring"])
    if native:
        commands.append(["sudo", "pacman", "-Syu", "--needed", *dict.fromkeys(native)])
    if aur:
        commands.append([helper, "-S", "--needed", "--aur", *aur])
    return absent, commands


def repo_setup(absent, commands, args):
    keyring = any("archlinuxcn/archlinuxcn-keyring" in c for c in commands)
    if not absent and not keyring:
        return ""
    additions = {
        "multilib": "[multilib]\nInclude = /etc/pacman.d/mirrorlist",
        "archlinuxcn": "[archlinuxcn]\nServer = https://repo.archlinuxcn.org/$arch",
    }
    text = "".join(f"\n{entry}\n" for repo, entry in additions.items() if repo in absent)
    if text:
        print("需要备份并追加到 /etc/pacman.conf", text)
    if keyring:
        print("需要安装第三方仓库 archlinuxcn 的密钥环。")
    if args.interactive:
        if not args.setup_repos and input("允许以上软件源设置？[y/N] ").lower() not in {"y", "yes"}:
            raise ValueError("未更改软件源")
    elif not args.setup_repos:
        raise ValueError("请先手动准备软件源，或使用 --setup-repos 允许自动配置。")
    return text


def omf_plan():
    commands = []
    for subdir, repo in OMF.items():
        target = HOME / ".local/share/omf" / subdir
        if target.exists():
            expected = target / ("functions" if subdir else "init.fish")
            if not expected.exists():
                raise ValueError(f"已有目录缺少 {expected}，请检查后重试")
            continue
        if target.resolve() != target:
            raise ValueError(f"OMF 路径含有外部链接 {target}")
        commands.append(["git", "clone", "--depth=1", f"https://github.com/{repo}.git", str(target)])
    return commands


def service_plan(units):
    if not units:
        return []
    missing = [u for u in units if subprocess.run(
        ["systemctl", "--root=/", "is-enabled", "--quiet", u], stderr=subprocess.DEVNULL
    ).returncode]
    if "ly@tty2.service" in missing:
        system = Path("/etc/systemd/system")
        if (system / "display-manager.service").exists() or any(
                (system / "multi-user.target.wants").glob("ly@*.service")):
            raise ValueError("已有其他登录管理器。请使用 --no-services，保留现有登录设置。")
    commands = [["sudo", "systemctl", "enable", *missing]] if missing else []
    if "ly@tty2.service" in units:
        tty = subprocess.run(["systemctl", "--root=/", "is-enabled", "getty@tty2.service"],
                             text=True, capture_output=True)
        if tty.stdout.strip() == "enabled":
            commands.append(["sudo", "systemctl", "disable", "getty@tty2.service"])
    return commands


def ly_plan():
    # 固定键和值格式，不从仓库复制服务命令、认证选项或完整的 /etc 文件。
    keys = {"bg", "fg", "border_fg", "error_fg"}
    conf = Path("/etc/ly/config.ini")
    if conf.is_symlink():
        raise ValueError("Ly 配置是软链接，跳过系统主题操作")
    entries = dict(row.split(" = ") for row in lines(ROOT / "etc/ly/colors.ini"))
    if set(entries) != keys or not all(re.fullmatch("0x[0-9a-fA-F]{8}", v) for v in entries.values()):
        raise ValueError("Ly 配色文件异常")
    result = ["sudo", "sed", "-i"]
    text = conf.read_text() if conf.exists() else None
    for key, value in entries.items():
        pattern = f"^{key} = .*"
        if text is not None:
            if not re.search(pattern, text, re.M):
                raise ValueError(f"本机 Ly 配置不包含 {key}，不修改")
            if f"{key} = {value}" in text.splitlines():
                continue
        result += ["-e", f"s/{pattern}/{key} = {value}/"]
    return [result + [str(conf)]] if len(result) > 3 else []


def check_config():
    if not generate(check=True):
        raise ValueError("主题输出不同步，请检查改动后执行 python3 scripts/theme.py")
    if shutil.which("niri"):
        subprocess.run(["niri", "validate", "-c", str(ROOT / "home/.config/niri/config.kdl")], check=True)


def main():
    args = arguments()
    preview = args.check or args.dry_run
    if not preview and os.geteuid() == 0:
        raise ValueError("请以目标普通用户运行，系统操作会单独调用 sudo")
    for key, subdir in [("XDG_CONFIG_HOME", ".config"), ("XDG_DATA_HOME", ".local/share")]:
        if Path(os.getenv(key) or HOME / subdir) != HOME / subdir:
            raise ValueError(f"本配置使用 ~/{subdir}，检测到不同的 {key}，未写入")
    print(f"设备 {args.host} · 模块 {' '.join(args.modules)}", flush=True)
    check_config()
    packages, units = read_manifest(args.modules, args.host)
    changes = deploy.plan(HOME, args.modules, args.host)
    commands, services, ly = [], [], []
    additions = ""
    if not args.config_only:
        absent, commands = package_plan(packages)
        additions = repo_setup(absent, commands, args)
        if "terminal" in args.modules:
            commands += omf_plan()
        if not args.no_services:
            services = service_plan(units)
        if args.ly_theme:
            ly = ly_plan()
    for command in commands + services + ly:
        print("计划", shlex.join(command))
    for change in changes:
        print("备份并替换" if change.existed else "新增", change.dest.relative_to(HOME))
    count = len(commands + services + ly) + bool(additions)
    first_session = ("desktop" in args.modules and not args.config_only
                     and any(c.dest == HOME / ".config/arch-config/session.sh" for c in changes))
    if first_session:
        print("下次进入 Niri 时同步 GTK 偏好、Bennu 默认文件管理器并部署 Rime。")
    print(f"待执行命令 {count} 组，待部署文件 {len(changes)} 个。", flush=True)
    if preview:
        return int(args.check and bool(count or changes))
    if not count and not changes:
        print("当前选择已部署。")
        return 0
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-"), dir=STATE))
    print(f"日志与备份 {run_dir}", flush=True)

    with (run_dir / "install.log").open("w") as audit:
        def log(message):
            print(message, file=audit, flush=True)

        def execute(command):
            log(shlex.join(command))
            subprocess.run(command, check=True)

        log(f"{args.host} {args.modules}")
        try:
            if additions:
                conf = Path("/etc/pacman.conf")
                if conf.is_symlink() or query("pacman-conf", "--repo-list") & absent:
                    raise ValueError("软件源配置已变更或为链接，请检查后重试")
                shutil.copy2(conf, run_dir / "pacman.conf")
                log(f"追加到 {conf} {additions}")
                subprocess.run(["sudo", "tee", "-a", str(conf)], input=additions, text=True,
                               stdout=subprocess.DEVNULL, check=True)
                if not absent <= query("pacman-conf", "--repo-list"):
                    raise ValueError("软件源写入后未生效，请检查 /etc/pacman.conf")
            for command in commands:
                execute(command)
            if commands:
                missing = {p.split("/")[-1] for p in packages} - query("pacman", "-Qq")
                if missing:
                    raise ValueError(f"仍缺少软件包 {sorted(missing)}")
                check_config()
                changes = deploy.plan(HOME, args.modules, args.host)
            deploy.apply(HOME, changes, run_dir, log)
            if "desktop" in args.modules and shutil.which("niri"):
                execute(["niri", "validate", "-c", str(HOME / ".config/niri/config.kdl")])
            if first_session:
                (STATE / "session-pending").touch(mode=0o600, exist_ok=True)
            if ly:
                # 首次安装 Ly 时重新检查发行版提供的文件。
                for actual in ly_plan():
                    shutil.copy2("/etc/ly/config.ini", run_dir / "ly-config.ini")
                    execute(actual)
            for command in services:
                execute(command)
            log("完成")
        except (Exception, KeyboardInterrupt) as err:
            log(f"中断 {err!r}")
            raise
    print("部署完成。可重跑同一命令检查剩余项。")
    if "desktop" in args.modules:
        print("下次登录选择 Niri。需要手动同步桌面偏好时运行 bash scripts/session.sh。")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError, RuntimeError) as error:
        sys.exit(f"未完成 {error}")
