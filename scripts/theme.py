#!/usr/bin/env python3
"""Render the checked-in desktop theme. Templates use {{key}} and {{key.hex}}."""
import argparse
import os
from pathlib import Path
import re
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
THEMES = ROOT / "themes"
TEMPLATES = THEMES / "templates"


def settings():
    colors = tomllib.loads((THEMES / "colors.toml").read_text())
    fonts = tomllib.loads((THEMES / "fonts.toml").read_text())
    values = {}
    for name, color in colors.items():
        if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError(f"{name} 需要 #rrggbb 色值")
        values[name] = color
        values[name + ".hex"] = color[1:]
        values[name + ".rgb"] = ", ".join(str(n) for n in bytes.fromhex(color[1:]))
    for name, font in fonts.items():
        if not isinstance(font, str) or not re.fullmatch(r"[\w .+-]+", font) or name in values:
            raise ValueError(f"字体或主题名称无效 {name}")
        values[name] = font
    appearance = tomllib.loads((THEMES / "appearance.toml").read_text())
    if not isinstance(appearance.get("radius"), dict):
        raise ValueError("appearance.toml 需要 [radius] 表")
    for name, radius in appearance["radius"].items():
        if type(radius) is not int or radius < 0:
            raise ValueError(f"radius.{name} 需要非负整数，单位为 px")
        values[f"radius.{name}"] = str(radius)
    return values


def render():
    values = settings()
    outputs = {}
    for src in sorted(TEMPLATES.rglob("*.in")):
        dest = ROOT / src.relative_to(TEMPLATES).with_suffix("")
        data = re.sub(r"\{\{([\w.]+)\}\}", lambda m: values[m[1]], src.read_text())
        if "{{" in data:
            raise ValueError(f"未能展开模板 {src}")
        outputs[dest] = data
    # Wofi passes CSS bytes to GTK, so a relative @import has no source path.
    wofi = ROOT / "home/.config/wofi/css"
    for path in outputs:
        if path.parent == wofi and path.name != "style.css":
            outputs[path] = outputs[wofi / "style.css"] + "\n" + outputs[path]
    return outputs


def generate(check=False):
    # 先完全展开所有模板，错误的色值或占位符不会造成部分更新。
    diff = {p: text for p, text in render().items()
            if not p.is_file() or p.read_text() != text}
    for path, data in diff.items():
        relative = path.relative_to(ROOT)
        if check:
            print(f"主题差异 {relative} ← {TEMPLATES.relative_to(ROOT) / relative}.in")
            continue
        print("生成", relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
            f.write(data)
            os.fchmod(f.fileno(), 0o644)
        os.replace(f.name, path)
    return not (check and diff)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只检查生成结果是否同步")
    try:
        raise SystemExit(0 if generate(parser.parse_args().check) else 1)
    except (ValueError, KeyError, OSError) as exc:
        raise SystemExit(f"主题错误 {exc}")
