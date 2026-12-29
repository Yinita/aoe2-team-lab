"""Windows handoff. Run Start.cmd. Network-free, no game binary or admin privileges."""

import argparse
import datetime as dt
import shutil
import sys
import traceback
from pathlib import Path

import results
from core import PILOT, Library, clock, load, need, plain_path, store

BASE = Path(__file__).resolve().parent
DEFAULT = Path.home() / "AoE2-replay-lab"
PACK = "AoE2-Windows-67.zip"


def dialog(message, folder=False):
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        path = (
            filedialog.askdirectory(title=message, parent=root)
            if folder
            else filedialog.askopenfilename(
                title=message, parent=root, filetypes=[("ZIP", "*.zip")]
            )
        )
    finally:
        root.destroy()
    need(path, "你已取消选择")
    return Path(path)


def locate(a, work):
    if a.library:
        return Library(a.library)
    pin = work / "locations.json"
    settings = load(pin) if pin.exists() else {}
    candidates = [
        BASE / PACK,
        BASE.parent / PACK,
        BASE / "AoE2-Windows-67",
        BASE.parent / "AoE2-Windows-67",
    ]
    if settings.get("library"):
        candidates.append(Path(settings["library"]))
    for entry in candidates:
        if entry.exists():
            return Library(entry)
    path = dialog("请选择私人包 " + PACK)
    library = Library(path)
    store(pin, {**settings, "library": str(path)})
    return library


def locations(work, folder):
    cache = work / "locations.json"
    old = load(cache) if cache.exists() else {}
    choice = (
        folder
        or old.get("savegame")
        or dialog("请选择这台电脑上当前游戏账号的 savegame 文件夹", True)
    )
    target = plain_path(choice)
    need(
        target.is_dir() and target.name.lower() == "savegame",
        "请使用游戏中的打开文件夹功能，选择实际 savegame",
    )
    store(cache, {**old, "savegame": str(target)})
    return target


def plan(lib, work, build, mid=None):
    if not build and not mid:
        return [PILOT]
    if build or (mid and mid != PILOT):
        results.confirmed_pilot(work, lib)
    if mid:
        need(mid in lib.games, "局号不在这批比赛")
        return [mid]
    need(build in lib.builds, "构建号不在批次中")
    return [m for m, r in lib.games.items() if r["build"] == build and m != PILOT]


def manual_review(lib, work, mids):
    from review import review

    for mid in mids:
        folder = results.available(work, mid)
        if (
            folder
            and not (folder / "review.json").exists()
            and not review(folder, lib.games[mid], lib.replay(mid)[1])
        ):
            break


def capture(lib, work, a, mids):
    import calibrate
    from runner import Session, key_event
    from winocr import OCR

    todo = [m for m in mids if not results.available(work, m)]
    if not todo:
        print("没有需要重新回放的录像。选择复核或导出即可。")
        return
    build = lib.games[todo[0]]["build"]
    need(all(lib.games[m]["build"] == build for m in todo), "不允许混跑游戏版本")
    folder = locations(work, a.savegame)
    for mid in todo:
        lib.install(mid, folder)
    profile = work / "layout.json"
    learn = not profile.exists() or a.learn
    print(f"已装入 {len(todo)} 场，要求游戏构建 {build}。首局 #{todo[0]}")
    print(
        "请启动兼容版本及录像浏览器，刷新文件列表。固定窗口和分辨率。全程保持前台，不操作其他应用。"
    )
    need(
        input("请从游戏主菜单核对实际构建，输入构建号继续，空行退出  ").strip()
        == str(build),
        "构建未确认，停止",
    )
    with OCR(a.ocr) as ocr:
        session = Session(ocr, profile, learn)
        if not learn:
            calibrate.prompt("切到录像浏览器，确保搜索框可见，按 F8 启动自动批次。")
            key_event()
        for i, mid in enumerate(todo, 1):
            rule = lib.games[mid]
            need(shutil.disk_usage(work).free > 500_000_000, "本机空间不足，暂停")
            lib.install(mid, folder)
            dest = (
                work
                / "runs"
                / mid
                / dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
            )
            print(
                f"[{i}/{len(todo)}] #{mid} {rule['map']} {clock(rule['duration_ms'] // 1000)}",
                flush=True,
            )
            session.run(mid, rule, dest)
            if mid == PILOT:
                break
    if todo[0] == PILOT:
        manual_review(lib, work, [PILOT])
    elif a.build:
        print("这批截图和 OCR 已采集。回到菜单复核，确认后才会计入报告。")


def status(work, lib):
    from collections import Counter

    print("工作目录", work)
    for build, total in lib.builds.items():
        states = Counter()
        for mid, r in lib.games.items():
            if r["build"] != build:
                continue
            path = results.available(work, mid)
            states[
                "已确认"
                if path and (path / "review.json").exists()
                else "待复核"
                if path
                else "中断"
                if (work / "runs" / mid).exists()
                else "未采集"
            ] += 1
        print(
            f"  {build}   {total:2} 场   "
            + "   ".join(f"{k} {n}" for k, n in states.items())
        )


def parse(argv):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "op",
        nargs="?",
        default="menu",
        choices=[
            "menu",
            "check",
            "status",
            "diagnose",
            "prepare",
            "capture",
            "review",
            "summary",
            "export",
            "verify",
            "retry",
        ],
    )
    p.add_argument("--library", type=Path, help="私人 67 场 ZIP 或解压后的目录")
    p.add_argument("--work", type=Path, default=DEFAULT)
    p.add_argument("--prior", type=Path, default=BASE / "windows-prior.json")
    p.add_argument("--savegame", type=Path)
    p.add_argument("--ocr", choices=["auto", "windows", "tesseract"], default="auto")
    p.add_argument("--learn", action="store_true")
    p.add_argument("--package", type=Path)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--build", type=int)
    g.add_argument("--match")
    return p.parse_args(argv)


def execute(a, lib, work, prior):
    if a.op == "diagnose":
        import preflight

        preflight.check(a.ocr)
        return
    if a.op == "check":
        for mid in lib.games:
            lib.replay(mid)
        print("67 份录像的版本、压缩包、原件、阵容、分队及席位已校验。未启动游戏。")
        print("历史可比上限", results.validation.run(prior, {})["capacity"])
        return
    if a.op == "verify":
        need(a.package, "请指定 --package")
        _, summary = results.verify_package(a.package, lib, prior)
        store(work / "verified-summary.json", summary)
        print("返回件通过复算", summary["reported_games"], "场。")
        return
    if a.op == "status":
        return status(work, lib)
    if a.op == "export":
        results.drafts(work, lib)
        return results.pack(work, lib, prior)
    if a.op == "summary":
        return results.summarize(work, lib, prior)
    if a.op == "retry":
        need(a.match in lib.games, "指定要重新采集的局号")
        path = results.available(work, a.match)
        need(path and not (path / "review.json").exists(), "仅可重跑待复核记录")
        archived = work / "replaced" / a.match
        archived.mkdir(parents=True, exist_ok=True)
        path.rename(archived / path.name)
        print("已保留旧图证。现在可再次执行回放。")
        return
    if a.op == "review":
        mids = (
            [a.match]
            if a.match
            else [
                m for m, v in lib.games.items() if not a.build or v["build"] == a.build
            ]
        )
        if a.match:
            need(a.match in lib.games, "局号不存在")
        manual_review(lib, work, mids)
    else:
        mids = plan(lib, work, a.build, a.match)
        if a.op == "prepare":
            save = locations(work, a.savegame)
            for mid in mids:
                lib.install(mid, save)
            print("已校验并复制", len(mids), "份。")
            return
        capture(lib, work, a, mids)
    results.summarize(work, lib, prior)
    results.drafts(work, lib)


def dialog_prior():
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    try:
        chosen = filedialog.askopenfilename(
            title="请选择私人包内的 windows-prior.json",
            filetypes=[("赛前配对清单", "windows-prior.json")],
        )
        need(chosen, "需要配套的 windows-prior.json，请使用私人启动包")
        return Path(chosen)
    finally:
        root.destroy()


def main(argv=None):
    a = parse(argv)
    work = plain_path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    lib = locate(a, work)
    prior = results.prior_file(a.prior if a.prior.exists() else dialog_prior())
    if a.op != "menu":
        execute(a, lib, work, prior)
        return
    print(
        "帝国时代 II · 团战录像采集   本机离线版\n请先核对游牧，再分版本运行。截图与包内录像不可公开。"
    )
    while True:
        status(work, lib)
        print("\n1  游牧首局     2  按版本批量回放     3  复核并验证     4  打包回传")
        print(
            "5  原件自检     6  查看模型复验       7  重新定位       8  更换录像目录     9  截图识别自检     0  退出"
        )
        cmd = input("选择  ").strip()
        if cmd in ("0", ""):
            break
        try:
            if cmd == "8":
                locations(work, dialog("更换至实际 savegame 目录", True))
                continue
            if cmd not in ("1", "2", "3", "4", "5", "6", "7", "9"):
                continue
            a.build = a.match = None
            a.learn = cmd == "7"
            a.op = {
                "1": "capture",
                "2": "capture",
                "3": "review",
                "4": "export",
                "5": "check",
                "6": "summary",
                "7": "capture",
                "9": "diagnose",
            }[cmd]
            if cmd == "2":
                a.build = int(input("本轮游戏构建号  "))
            if cmd == "7":
                a.match = input("输入未采集的目标局号，回车默认游牧  ").strip() or PILOT
            execute(a, lib, work, prior)
        except Exception as e:  # noqa: BLE001 - leave progress intact when the UI is closed
            print("已停止。本机保留进度。", e)
            store(work / "last-error.txt", traceback.format_exc().encode())


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001 - CLI error boundary
        print("停止", exc, file=sys.stderr)
        sys.exit(1)
