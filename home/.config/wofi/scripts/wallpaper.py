#!/usr/bin/python3
"""Pick a wallpaper or restore niri's desktop and blurred overview after login."""
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import gi
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib

ROOT = Path.home() / "Pictures/Wallpapers"
# 旧目录中的个人壁纸也可继续使用，不移动或覆盖。
ROOTS = (ROOT, Path.home() / "Pictures/Wallpaper")
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "wofi"
LOCK_BACKGROUND = CONFIG.parent / "hypr/lock-background.png"
CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "wofi/wallpaper"
LAST_IMAGE = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "wofi/wallpaper"
RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / f"wofi-wallpaper-{os.getuid()}"
OVERVIEW_FILTER = "scale=960:-2,gblur=sigma=20,eq=brightness=-0.10"
VIDEO_THUMBNAIL = ("scale=220:140:force_original_aspect_ratio=decrease,"
                   "pad=220:140:(ow-iw)/2:(oh-ih)/2:color=0x202020")
TYPES = {
    "图片": {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".avif"},
    "动图": {".gif"},
    "视频": {".mp4", ".webm", ".mkv", ".mov", ".m4v"},
}


def notify(message):
    subprocess.run(["notify-send", "壁纸", message], check=False)


def menu(entries, prompt, gallery=False):
    command = [
        "wofi", "--show", "dmenu", "--prompt", prompt,
        "--cache-file", "/dev/null", "--no-custom-entry",
        "--define", "allow_markup=false",
        "--define", "dmenu-parse_action=false",
        "--define", "dmenu-print_line_num=false",
    ]
    if gallery:
        command += [
            "--style", str(CONFIG / "css/wallpaper.css"),
            "--width", "820", "--height", "540", "--columns", "3",
            "--hide-search", "--allow-images", "--define", "image_size=220",
        ]
    else:
        command += ["--width", "420", "--height", "240", "--columns", "1",
                    "--define", "allow_images=false"]
    result = subprocess.run(command, input="\n".join(entries) + "\n",
                            text=True, stdout=subprocess.PIPE)
    if result.returncode != 0:
        return None
    selected = result.stdout.rstrip("\n")
    return selected if selected in entries else None


def cached_image(path, ffmpeg_filter=None):
    stat = path.stat()
    variant = ffmpeg_filter or "v1"
    key = hashlib.sha256(
        f"{variant}:{path}:{stat.st_mtime_ns}:{stat.st_size}".encode()
    ).hexdigest()
    target = CACHE / f"{key}.png"
    if target.exists():
        return target
    temporary = CACHE / f"{key}.{os.getpid()}.tmp.png"
    try:
        if ffmpeg_filter:
            subprocess.run([
                "ffmpeg", "-nostdin", "-loglevel", "error", "-y",
                "-i", str(path), "-map", "0:v:0", "-frames:v", "1",
                "-vf", ffmpeg_filter, "-update", "1", str(temporary),
            ], check=True, timeout=30, stderr=subprocess.PIPE, text=True)
        else:
            image = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 220, 140, True)
            canvas = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 220, 140)
            canvas.fill(0x202020FF)
            width, height = image.get_width(), image.get_height()
            image.copy_area(0, 0, width, height, canvas,
                            (220 - width) // 2, (140 - height) // 2)
            canvas.savev(str(temporary), "png", [], [])
        temporary.replace(target)
        return target
    finally:
        temporary.unlink(missing_ok=True)


def wallpaper_outputs(namespace=None, *, wait_for_image=False):
    # niri 并行启动各进程。等待实例就绪，默认实例还要等纯色占位被壁纸替换。
    command = ["awww", "query", "--json"]
    if namespace:
        command += ["-n", namespace]
    daemon = None
    deadline = time.monotonic() + 6
    while True:
        result = subprocess.run(command, capture_output=True, text=True, timeout=3)
        if result.returncode == 0:
            outputs = [o for group in json.loads(result.stdout).values() for o in group]
            if outputs and (not wait_for_image or all("image" in o["displaying"] for o in outputs)):
                return outputs
        elif namespace and daemon is None:
            daemon = subprocess.Popen(["awww-daemon", "-n", namespace], start_new_session=True,
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL)
        if time.monotonic() >= deadline:
            result.check_returncode()
            if not outputs:
                raise RuntimeError("awww 未检测到显示器")
            return outputs
        time.sleep(0.2)


def sync_lock_background(blurred):
    # Replace the link atomically so a concurrent lock never sees a partial image.
    temporary = LOCK_BACKGROUND.with_name(f".lock-background-{os.getpid()}")
    try:
        LOCK_BACKGROUND.parent.mkdir(parents=True, exist_ok=True)
        if LOCK_BACKGROUND.exists() and not LOCK_BACKGROUND.is_symlink():
            raise FileExistsError(LOCK_BACKGROUND)
        temporary.symlink_to(blurred)
        try:
            temporary.replace(LOCK_BACKGROUND)
        finally:
            temporary.unlink(missing_ok=True)
    except OSError as error:
        notify(f"锁屏背景同步失败：{error}")


def remember_image(path):
    try:
        LAST_IMAGE.parent.mkdir(parents=True, exist_ok=True)
        temporary = LAST_IMAGE.with_name(f".wallpaper-{os.getpid()}")
        try:
            temporary.write_text(str(path))
            temporary.replace(LAST_IMAGE)
        finally:
            temporary.unlink(missing_ok=True)
    except OSError as error:
        notify(f"无法保存壁纸选择：{error}")


def restore_desktop():
    saved = Path(LAST_IMAGE.read_text()) if LAST_IMAGE.is_file() else None
    if saved and not saved.is_file():
        saved = None
    # 选择器对所有屏幕生效。没有有效选择时才沿用 awww 的分屏缓存。
    outputs = wallpaper_outputs(wait_for_image=saved is None)
    images = {}
    missing = []
    for output in outputs:
        source = saved or Path(output["displaying"].get("image") or "")
        if source.is_file():
            images.setdefault(source, []).append(output["name"])
        else:
            missing.append(output["name"])
    if missing:
        fallback = next(iter(images), ROOT / "images/wallpaper1.png")
        images.setdefault(fallback, []).extend(missing)

    # 即使查询返回了路径，也显式重绘一次，避免登录时只恢复了缓存记录。
    for source, names in images.items():
        subprocess.run(["awww", "img", "-o", ",".join(names), "-t", "none", str(source)],
                       check=True, capture_output=True, text=True, timeout=15)
    sync_overview(images)


def sync_overview(images):
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        # 多屏恢复不同壁纸时，锁屏统一使用内屏的背景。
        primary = next((p for p, names in images.items()
                        if any(name.startswith("eDP") for name in names)), next(iter(images)))
        lock_image = cached_image(primary, OVERVIEW_FILTER)
        sync_lock_background(lock_image)
        wallpaper_outputs("overview")
        for source, outputs in images.items():
            blurred = lock_image if source == primary else cached_image(source, OVERVIEW_FILTER)
            target = ["-o", ",".join(outputs)] if outputs else []
            subprocess.run(["awww", "img", "-n", "overview", *target, "-t", "none", str(blurred)],
                           check=True, capture_output=True, text=True, timeout=10)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        detail = getattr(error, "stderr", None) or str(error)
        notify(f"概览背景同步失败：{detail[:300]}")


def process_identity(pid):
    # Linux start time prevents a recycled PID from matching an old player.
    return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]


def stop_video():
    state = RUNTIME / "video.json"
    if not state.exists():
        return
    try:
        data = json.loads(state.read_text())
        pid = int(data["pid"])
        executable = Path(f"/proc/{pid}/exe").resolve().name
        if executable == "mpvpaper" and process_identity(pid) == data["start"]:
            os.kill(pid, signal.SIGTERM)
    except (OSError, ValueError, KeyError, IndexError):
        pass
    state.unlink(missing_ok=True)


def apply_wallpaper(path, category):
    if category == "视频":
        if not shutil.which("mpvpaper"):
            raise RuntimeError("视频壁纸需要安装 mpvpaper")
        stop_video()
        log = RUNTIME / "mpvpaper.log"
        with log.open("wb") as output:
            player = subprocess.Popen([
                "mpvpaper", "-o",
                "no-audio loop-file=inf hwdec=auto-safe panscan=1",
                "ALL", str(path),
            ], stdin=subprocess.DEVNULL, stdout=output, stderr=output,
               start_new_session=True)
        try:
            code = player.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            (RUNTIME / "video.json").write_text(json.dumps({
                "pid": player.pid, "start": process_identity(player.pid),
            }))
        else:
            raise RuntimeError(f"视频壁纸启动失败（退出码 {code}），详情：{log}")
    else:
        # Only stop our video after awww successfully accepts the new wallpaper.
        subprocess.run([
            "awww", "img", str(path), "--transition-type", "grow",
            "--transition-duration", "1",
        ], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        stop_video()
        remember_image(path)
    sync_overview({path: []})


def main():
    if sys.argv[1:] == ["--restore"]:
        restore_desktop()
        return
    if not any(root.is_dir() for root in ROOTS):
        notify(f"壁纸目录不存在：{ROOT}")
        return
    category = menu(list(TYPES), "壁纸类型")
    if category is None:
        return
    if category == "视频" and not all(shutil.which(c) for c in ("ffmpeg", "mpvpaper")):
        notify("视频壁纸需要 ffmpeg 和 mpvpaper")
        return
    CACHE.mkdir(parents=True, exist_ok=True)
    RUNTIME.mkdir(mode=0o700, parents=True, exist_ok=True)
    paths = sorted((p for root in ROOTS for p in root.rglob("*")
                    if p.is_file() and p.suffix.lower() in TYPES[category]),
                   key=lambda p: str(p).casefold())
    if not paths:
        notify(f"{ROOT} 中没有{category}文件")
        return
    choices = {}
    skipped = 0
    preview_filter = VIDEO_THUMBNAIL if category == "视频" else None
    for path in paths:
        try:
            # Keep the full input as the action; never map by basename.
            choices[f"img:{cached_image(path, preview_filter)}"] = path
        except (OSError, GLib.Error, subprocess.SubprocessError):
            skipped += 1
    if skipped:
        notify(f"有 {skipped} 个文件无法生成预览，已跳过")
    if not choices:
        notify("没有可以预览的壁纸")
        return
    selected = menu(list(choices), category, gallery=True)
    if selected is not None:
        apply_wallpaper(choices[selected], category)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        detail = getattr(error, "stderr", None) or str(error)
        notify(f"壁纸切换失败：{detail[:300]}")
