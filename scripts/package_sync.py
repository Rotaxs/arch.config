"""Interactively update only selected package lists. Never run the installer."""
from collections import defaultdict
from difflib import unified_diff
import os
import re
import stat
import subprocess
import tempfile


def sources(names):
    # Use the first matching local sync database, in pacman order.
    found = {}
    if names:
        rows = subprocess.check_output(["pacman", "-Sl"], text=True)
        for row in rows.splitlines():
            repo, name, *_ = row.split()
            if name in names:
                found.setdefault(name, repo)
    return found


def ask(prompt):
    answer = input(prompt).strip()
    if answer.lower() == "q":
        raise EOFError
    return answer


def choose(labels, prompt, *, multiple=False):
    """Accept one-based indices or unique names, never arbitrary paths."""
    while True:
        raw = ask(prompt)
        if not raw:
            return []
        words = raw.replace(",", " ").replace("，", " ").split() if multiple else [raw]
        chosen = []
        for word in words:
            if word.isdecimal() and 1 <= int(word) <= len(labels):
                index = int(word) - 1
            elif labels.count(word) == 1:
                index = labels.index(word)
            else:
                print(f"找不到唯一的「{word}」，请按编号重选。")
                break
            if index not in chosen:
                chosen.append(index)
        else:
            return chosen


def select(titles, paths, extra, missing):
    repos = sources(set(extra))
    labels = []
    print("只改仓库清单，不装卸软件。回车跳过，输入 q 取消本次同步。")
    if extra:
        print("\n＋ 可加入清单的显式安装包（含系统包，按需选择）")
        for name in extra:
            labels.append(name)
            print(f"  {len(labels):2}  {name}  [{repos.get(name, '来源待确认')}]")
    if missing:
        print("\n－ 可从清单移除的记录（含未安装的可选模块，默认保留）")
        for path, pkg in missing:
            labels.append(pkg.split("/")[-1])
            print(f"  {len(labels):2}  {pkg}  [{path}]")

    selected = choose(labels, "\n选择要处理的编号或包名，多个用空格分隔 > ", multiple=True)
    additions, removals = defaultdict(list), defaultdict(set)
    targets = []
    for i in selected:
        if i >= len(extra):
            path, pkg = missing[i - len(extra)]
            removals[path].add(pkg)
            continue
        name = extra[i]
        if not re.fullmatch(r"[A-Za-z0-9][a-zA-Z0-9@+.\-_]*", name):
            print(f"跳过不支持的包名 {name}")
            continue
        repo = repos.get(name)
        if repo is None:
            if ask(f"{name} 不在本地同步库中，确认来自 AUR？[y/N] ").lower() not in ("y", "yes"):
                continue
            repo = "aur"
        elif repo not in ("core", "extra", "multilib", "archlinuxcn"):
            print(f"跳过 {name}。安装器尚不支持 {repo} 源。")
            continue
        pkg = name if repo in ("core", "extra") else f"{repo}/{name}"
        if not targets:
            print("\n目标清单（设备专用包请选择 hosts 下的文件）")
            for number, path in enumerate(paths, 1):
                module = path.stem if path.parts[0] == "packages" else str(path)
                targets.append(module)
                print(f"  {number:2}  {module}  {titles.get(module, '')}")
        target = choose(targets, f"{pkg} → 模块名或编号 > ")
        if target:
            additions[paths[target[0]]].append(pkg)
    return additions, removals


def edit(text, add, remove):
    # Preserve comments, ordering, whitespace and the original newline convention.
    rows = [line for line in text.splitlines(keepends=True)
            if line.partition("#")[0].strip() not in remove]
    newline = "\r\n" if "\r\n" in text else "\n"
    if add and rows and not rows[-1].endswith("\n"):
        rows[-1] += newline
    return "".join(rows) + "".join(pkg + newline for pkg in add)


def save(root, originals, changes):
    # Prepare every file before replacing any. Abort on concurrent edits.
    staged = {}
    try:
        for path, content in changes.items():
            dest = root / path
            with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as f:
                staged[path] = f.name
                f.write(content.encode())
                os.fchmod(f.fileno(), stat.S_IMODE(dest.stat().st_mode))
        for path, original in originals.items():
            dest = root / path
            if dest.resolve() != dest or dest.read_bytes() != original.encode():
                raise ValueError(f"同步期间 {path} 发生变化，未写入。请重新运行 --sync")
        for path, tmp in staged.items():
            os.replace(tmp, root / path)
            print("已更新", path)
    finally:
        for tmp in staged.values():
            if os.path.exists(tmp):
                os.unlink(tmp)


def run(root, titles, entries, extra, missing, dry_run):
    if not extra and not missing:
        print("软件清单与本机一致。")
        return
    originals = {}
    for path, _, _ in entries:
        dest = root / path
        if dest.resolve() != dest or not dest.is_file():
            raise ValueError(f"拒绝写入非普通文件或软链接 {path}")
        originals[path] = dest.read_bytes().decode()
    try:
        add, remove = select(titles, list(originals), extra, missing)
        changes = {}
        for path, old in originals.items():
            new = edit(old, add[path], remove[path])
            if new != old:
                changes[path] = new
                print("\n".join(unified_diff(old.splitlines(), new.splitlines(),
                                             f"a/{path}", f"b/{path}", lineterm="")))
        if not changes or dry_run:
            print("预览结束，未写入。" if dry_run else "没有选择变更，清单保持不变。")
            return
        if ask(f"确认写入以上 {len(changes)} 份清单？[y/N] ").lower() not in ("y", "yes"):
            print("已取消，未写入。")
            return
    except (EOFError, KeyboardInterrupt):
        print("\n已取消，未写入。")
        return
    save(root, originals, changes)
