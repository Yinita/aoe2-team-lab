"""Review receipts, compute independent checks and exchange a local proof bundle."""

import csv
import io
import json
import os
import tempfile
import zipfile
from pathlib import Path

import validation
from core import PILOT, PNGS, PRIOR, digest, evidence, load, need, plain_path, store


def available(work, mid):
    p = work / "runs" / mid
    if not p.exists():
        return None
    captured = None
    for path in sorted(p.iterdir(), reverse=True):
        if not path.is_dir() or not (path / "capture.json").is_file():
            continue
        if (path / "review.json").exists():
            return path
        if captured is None and load(path / "capture.json")["status"] == "captured":
            captured = path
    return captured


def reviewed(work, mid, lib):
    folder = available(work, mid)
    if not folder or not (folder / "review.json").is_file():
        return None
    return evidence(folder, mid, lib.games[mid], lib.replay(mid)[1])


def confirmed_pilot(work, lib):
    need(
        reviewed(work, PILOT, lib) is not None,
        "必须先通过 #493892817 游牧的游戏回放和人工复核",
    )


def prior_file(p):
    raw = p.read_bytes()
    need(digest(raw) == PRIOR, "赛前评分文件缺失或摘要不符")
    return json.loads(raw)


def summarize(work, lib, prior):
    reports = {}
    queue = {}
    for mid in lib.games:
        folder = available(work, mid)
        if folder and (folder / "review.json").exists():
            reports[mid] = reviewed(work, mid, lib)
            queue[mid] = "reviewed"
        elif folder:
            queue[mid] = "awaiting_review"
        elif (work / "runs" / mid).exists():
            queue[mid] = "incomplete"
        else:
            queue[mid] = "not_run"
    if reports:
        need(PILOT in reports, "首局未通过")
    output = validation.run(prior, reports)
    store(work / "progress.json", queue)
    store(work / "summary.json", output)
    # JSON-only application data for the maintainer. No accounts or image data.
    store(
        work / "windows-data.js",
        (
            "window.WINDOWS_AUDIT="
            + json.dumps(
                output, ensure_ascii=False, allow_nan=False, separators=(",", ":")
            )
            + ";\n"
        ).encode(),
    )
    text = io.StringIO(newline="")
    w = csv.writer(text)
    w.writerow(
        [
            "match_id",
            "player_id",
            "kills",
            "losses",
            "food",
            "wood",
            "gold",
            "stone",
            "resources_collected",
            "army_time_ms_1",
            "army_value_1",
            "army_time_ms_2",
            "army_value_2",
        ]
    )
    for mid, r in reports.items():
        for player, q in r["players"].items():
            army = sorted(q["army"].items())
            w.writerow(
                [
                    mid,
                    player,
                    *[
                        q[k]
                        for k in (
                            "kills",
                            "losses",
                            "food",
                            "wood",
                            "gold",
                            "stone",
                            "resources_collected",
                        )
                    ],
                    *[x for pair in (army + [(None, None)] * 2)[:2] for x in pair],
                ]
            )
    store(work / "players-private.csv", text.getvalue().encode("utf-8-sig"))
    print(
        f"已核验 {len(reports)}/67，待复核 {list(queue.values()).count('awaiting_review')}，可比较 {output['eligible_pairs']} 对次。"
    )
    print("汇总", work / "summary.json")
    for k, v in output["metrics"].items():
        if v["rate"] is not None:
            interval = (
                f"95% [{v['lo']:.1%}, {v['hi']:.1%}]"
                if v["lo"] is not None
                else "独立日期不足"
            )
            print(k, v["games"], "场", f"{v['rate']:.1%}", interval)
    return reports, output


def pack(work, lib, prior):
    reports, _ = summarize(work, lib, prior)
    need(PILOT in reports, "空批次不能打包为实测结果")
    target = work / "results-private.zip"
    names = {"summary.json": work / "summary.json"}
    for mid in reports:
        folder = available(work, mid)
        for name in (
            "capture.json",
            "review.json",
            *load(folder / "capture.json")["proof"],
        ):
            names[f"{mid}/{name}"] = folder / name
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        dst = Path(tmp) / target.name
        hashes = {}
        with zipfile.ZipFile(dst, "x", compression=zipfile.ZIP_DEFLATED) as z:
            for key, path in names.items():
                raw = plain_path(path).read_bytes()
                hashes[key] = digest(raw)
                z.writestr(
                    key,
                    raw,
                    compress_type=zipfile.ZIP_STORED
                    if key.endswith(".png")
                    else zipfile.ZIP_DEFLATED,
                )
            z.writestr("sha256.json", json.dumps(hashes))
        with zipfile.ZipFile(dst) as z:
            need(z.testzip() is None, "回传包损坏")
        os.replace(dst, target)
    print("私人结果包含游戏画面，仅私下传递。", target)
    return target


def verify_package(package, lib, prior):
    """Import only the fixed allowlist. Never run supplied code or use its summary as input."""
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(package) as z:
        keys = z.namelist()
        need(
            len(keys) <= 67 * 9 + 2
            and len(set(keys)) == len(keys)
            and all(0 < x.file_size <= 45_000_000 for x in z.infolist()),
            "返回包重复条目或大小异常",
        )
        need(sum(x.file_size for x in z.infolist()) <= 10_000_000_000, "返回包过大")
        checks = json.loads(z.read("sha256.json"))
        need(
            set(keys) == set(checks) | {"sha256.json"} and "summary.json" in checks,
            "校验表不符",
        )
        mids = set()
        reports = {}
        for name in checks:
            if name == "summary.json":
                continue
            mid, _, file = name.partition("/")
            need(
                mid in lib.games and file in PNGS | {"capture.json", "review.json"},
                "返回包含未知条目",
            )
            mids.add(mid)
        need(PILOT in mids, "缺少游牧实测")
        for mid in sorted(mids):
            folder = Path(tmp) / mid
            found = set()
            for name in checks:
                if not name.startswith(mid + "/"):
                    continue
                raw = z.read(name)
                need(checks[name] == digest(raw), "文件摘要不符 " + name)
                file = name.split("/")[1]
                found.add(file)
                if file.endswith(".png"):
                    win_png(raw)
                store(folder / file, raw)
            need(
                found
                == set(load(folder / "capture.json")["proof"])
                | {"capture.json", "review.json"},
                "图证名不符",
            )
            reports[mid] = evidence(folder, mid, lib.games[mid], lib.replay(mid)[1])
            for p in folder.iterdir():
                p.unlink()
        summary = validation.run(prior, reports)
        encoded = z.read("summary.json")
        need(
            checks["summary.json"] == digest(encoded)
            and json.loads(encoded) == summary,
            "独立复算不一致",
        )
        return reports, summary


def win_png(raw):
    from winui import _scanlines

    _scanlines(raw)


def drafts(work, lib):
    """Keep detected numbers separate. No automatic assignment or model scoring."""
    text = io.StringIO(newline="")
    w = csv.writer(text)
    w.writerow(
        [
            "match_id",
            "status",
            "screen",
            "row",
            "colour_candidate",
            "clock_s",
            "kills",
            "losses",
            "food",
            "wood",
            "gold",
            "stone",
            "army",
        ]
    )
    for mid in lib.games:
        folder = available(work, mid)
        if not folder:
            continue
        for kind, t in load(folder / "capture.json")["tables"].items():
            for i, r in enumerate(t["rows"], 1):
                w.writerow(
                    [
                        mid,
                        "ocr_only",
                        kind,
                        i,
                        r["slot"],
                        t.get("time_s"),
                        *[
                            r.get(k)
                            for k in (
                                "kills",
                                "losses",
                                "food",
                                "wood",
                                "gold",
                                "stone",
                                "army",
                            )
                        ],
                    ]
                )
    store(work / "drafts-do-not-score.csv", text.getvalue().encode("utf-8-sig"))
