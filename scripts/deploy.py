"""Plan individual links, preserve conflicts and never traverse an unrelated symlink."""
from configparser import ConfigParser, Error as ConfigError
from dataclasses import dataclass
from io import StringIO
import os
from pathlib import Path
import shutil
import tempfile
import tomllib

from theme import ROOT, settings

SOURCE = ROOT / "home"


@dataclass
class Change:
    dest: Path
    source: Path | str
    existed: bool


def qt_config(dest):
    # qt6ct stores an absolute path and rewrites this file on exit.
    values = settings()
    config = ConfigParser(interpolation=None, delimiters=("=",))
    config.optionxform = str
    if dest.is_file() and not dest.is_symlink():
        try:
            config.read_string(dest.read_text())
        except ConfigError as error:
            raise ValueError(f"无法合并已有的 Qt 配置 {dest}") from error
    for section in ("Appearance", "Fonts"):
        if section not in config:
            config.add_section(section)
    config["Appearance"].update({
        "color_scheme_path": str(dest.parent / "colors/aozu.conf"),
        "custom_palette": "true", "style": "Fusion", "icon_theme": values["icon_theme"],
    })
    for key, font in [("general", values["ui"]), ("fixed", values["mono"])]:
        config["Fonts"][key] = f'"{font},11,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"'
    out = StringIO()
    config.write(out, space_around_delimiters=False)
    return out.getvalue()


def link_groups():
    return tomllib.loads((ROOT / "packages/links.toml").read_text())


def targets(modules, host):
    if "desktop" in modules:
        yield Path(".config/niri/host"), ROOT / "hosts" / host
        yield Path(".config/arch-config/session.sh"), ROOT / "scripts/session.sh"
    for module, patterns in link_groups().items():
        if module not in modules:
            continue
        for pattern in patterns:
            matches = sorted(SOURCE.glob(pattern))
            if not matches:
                raise ValueError(f"配置缺失 {pattern}")
            for src in matches:
                if not src.is_file() or not src.resolve().is_relative_to(SOURCE):
                    raise ValueError(f"无效源文件 {src}")
                yield src.relative_to(SOURCE), src
    if "ime" in modules:
        yield Path(".config/fcitx5/conf/classicui.conf"), ROOT / "themes/classicui.conf"
    if "desktop" in modules:
        yield Path(".config/qt6ct/qt6ct.conf"), None


def plan(home, modules, host):
    changes = []
    for relative, source in targets(modules, host):
        dest = home / relative
        if source and dest.resolve() == source.resolve(strict=True):
            # 包括旧版整个目录已链接到本仓库的情况。
            continue
        if (relative == Path(".config/niri/host") and dest.parent.is_symlink()
                and dest.parent.resolve() == SOURCE / ".config/niri"
                and dest.parent.parent.resolve() == dest.parent.parent):
            # Do not change the repository's fallback host on old directory links.
            changes.append(Change(dest, source, True))
            continue
        if dest.parent.resolve() != dest.parent:
            raise ValueError(f"上层目录是其他链接，未写入 {dest}。请先检查其指向。")
        if dest.exists() and not dest.is_file() and not dest.is_symlink():
            raise ValueError(f"目标不是普通文件，已保留 {dest}")
        if source is None:
            source = qt_config(dest)
            if not dest.is_symlink() and dest.is_file() and dest.read_text() == source:
                continue
        changes.append(Change(dest, source, os.path.lexists(dest)))
    return changes


def migrate_niri(change, run_dir):
    """Switch an old ~/.config/niri directory link without editing the source."""
    directory = change.dest.parent
    if directory.resolve() != SOURCE / ".config/niri" or not directory.is_symlink():
        raise ValueError(f"链接已改变 {directory}")
    saved = run_dir / "backup/.config/niri"
    saved.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(directory, saved, follow_symlinks=False)
    with tempfile.TemporaryDirectory(dir=directory.parent) as scratch:
        new = Path(scratch) / "niri"
        new.mkdir()
        for path in directory.resolve().iterdir():
            (new / path.name).symlink_to(change.source if path.name == "host" else path)
        original = directory.readlink()
        directory.unlink()
        try:
            new.rename(directory)
        except BaseException:
            directory.symlink_to(original)
            raise


def apply(home, changes, run_dir, log):
    for change in changes:
        dest = change.dest
        if dest == home / ".config/niri/host" and dest.parent.is_symlink():
            migrate_niri(change, run_dir)
            log(f"备份旧目录链接并切换 {dest} → {change.source}")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.parent.resolve() != dest.parent:
            raise ValueError(f"目标父目录已改变 {dest}")
        if change.existed:
            saved = run_dir / "backup" / dest.relative_to(home)
            saved.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dest, saved, follow_symlinks=False)
            log(f"备份 {dest} → {saved}")
        # 先准备完整的新文件，写入失败时原文件仍在。
        with tempfile.TemporaryDirectory(dir=dest.parent) as work:
            tmp = Path(work) / "new"
            if isinstance(change.source, Path):
                tmp.symlink_to(change.source)
            else:
                tmp.write_text(change.source)
            if change.existed:
                os.replace(tmp, dest)
            else:
                # Create without overwriting a file another program just created.
                os.link(tmp, dest, follow_symlinks=False)
        log(f"部署 {dest}")
