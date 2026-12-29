"""Offline return bundle for manually checked AoE II 4v4 statistics. Python 3.10+.

Run python results.py WORKDIR. The script never sends anything. The local ZIP
contains numbered original screenshots if present. Review them before sharing.
"""

import argparse
import csv
import hashlib
import io
import json
import os
import re
import stat
import struct
import sys
import zipfile
import zlib
from pathlib import Path

from team_lab import scorecard

ARMY = (*scorecard.IDENTITY, "game_time_ms", "army_value")
KIT = Path(__file__).resolve().parent


def check(ok, message):
    if not ok:
        raise ValueError(message)


def local(path):
    """Refuse network paths, symlinks and Windows junctions, including parents."""
    path = Path(os.path.abspath(path.expanduser()))
    check(not str(path).startswith(("//", "\\\\")), "请使用本机目录")
    for p in (*reversed(path.parents), path):
        try:
            info = p.lstat()
        except FileNotFoundError:
            continue
        check(
            not stat.S_ISLNK(info.st_mode)
            and not getattr(info, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            "不支持链接或重解析点",
        )
    return path


def read(path, limit):
    check(
        local(path).is_file() and 0 < path.stat().st_size <= limit,
        "文件为空、过大或不是普通文件",
    )
    with path.open("rb") as f:
        data = f.read(limit + 1)
    check(0 < len(data) <= limit, "文件大小异常")
    return data


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify_replay(work, mid, entry):
    expected = f"AgeIIDE_Replay_{mid}.aoe2record"
    files = list(work.rglob(expected))
    check(len(files) == 1, f"#{mid} 须有且仅有一份原录像")
    check(
        digest(read(files[0], 72_000_000)) == entry["sha256"],
        f"#{mid} 原录像 SHA-256 不符",
    )


def decode(data):
    text = data.decode("utf-8-sig")
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    fields = next(reader, [])
    check(fields and len(set(fields)) == len(fields), "缺少表头或列名重复")
    rows = []
    for line, row in enumerate(reader, 2):
        check(len(row) == len(fields), f"第 {line} 行列数不符")
        rows.append(dict(zip(fields, row)))
    return text, fields, rows


def roster(data, mid, entry):
    text, fields, rows = decode(data)
    check(
        set(scorecard.IDENTITY) < set(fields) <= set(scorecard.FIELDS),
        "请保留计分板模板表头",
    )
    check(
        len(rows) == 8 and all(r["match_id"] == mid for r in rows), "需要同场八人的结算"
    )
    ids = sorted((r["team"], r["player_id"]) for r in rows)
    teams = [[{"id": uid} for side, uid in ids if side == team] for team in ("1", "2")]
    check(
        [len(team) for team in teams] == [4, 4] and len({u for _, u in ids}) == 8,
        "需要两支各四名不同玩家的队伍",
    )
    encoded = json.dumps(ids, separators=(",", ":")).encode()
    check(digest(encoded) == entry["roster_sha256"], "对局账号或分队与清单不符")
    if not any(row.get(k) for row in rows for k in scorecard.METRICS):
        return set(ids), False
    scorecard.attach({"id": mid, "teams": teams}, text)
    return set(ids), True


def army_table(data, mid, seats, duration):
    """Keep only complete observations. Never promote a nearby time to 20:00."""
    _, fields, rows = decode(data)
    check(set(fields) == set(ARMY), "军队表表头应为 " + ",".join(ARMY))
    frames = {}
    for row in rows:
        key = row["team"], row["player_id"]
        check(row["match_id"] == mid and key in seats, "军队表账号或分队不符")
        stamp, val = row["game_time_ms"], row["army_value"]
        if not stamp and not val:
            continue
        check(
            re.fullmatch("[0-9]{1,12}", stamp) and int(stamp) <= duration,
            "军队表游戏毫秒超出范围",
        )
        check(
            not val or re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,6})?", val),
            "军队价值须为非负数或留空",
        )
        frame = frames.setdefault(int(stamp), {})
        check(key not in frame, "同一时刻军队表账号重复")
        frame[key] = val
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(ARMY)
    times = []
    for stamp, frame in sorted(frames.items()):
        if not any(frame.values()):
            continue
        check(
            set(frame) == seats and all(frame.values()),
            f"{stamp} 毫秒的军队价值未填齐八人",
        )
        times.append(stamp)
        for (team, uid), val in sorted(frame.items()):
            writer.writerow([mid, team, uid, stamp, val])
    return times, output.getvalue().encode("utf-8-sig")


def screenshot(path):
    """Check the PNG container, not the truth of what the screenshot shows."""
    raw = read(path, 64 * 1024**2)
    check(raw.startswith(b"\x89PNG\r\n\x1a\n"), "截图不是 PNG")
    pos, has_data = 8, False
    while pos + 12 <= len(raw):
        size, kind = struct.unpack_from(">I4s", raw, pos)
        end = pos + 8 + size
        check(
            end + 4 <= len(raw)
            and zlib.crc32(raw[pos + 4 : end]) == struct.unpack_from(">I", raw, end)[0],
            "截图数据损坏",
        )
        if pos == 8:
            check(kind == b"IHDR" and size == 13, "PNG 头无效")
        pos = end + 4
        if kind == b"IDAT" and size:
            has_data = True
        if kind == b"IEND":
            check(pos == len(raw) and not size and has_data, "PNG 内容无效")
            return raw
    raise ValueError("PNG 不完整")


def package(work, archive, manifest):
    report = {
        "schema": 1,
        "source": "manual",
        "status": "unverified",
        "games": {},
        "files": {},
    }

    def add(name, data):
        archive.writestr(name, data)
        report["files"][name] = digest(data)

    folder = local(work / "scorecards")
    cards = sorted(folder.glob("match-*.csv"))
    check(cards, "scorecards 下没有 match-对局号.csv")
    for card in cards:
        match = re.fullmatch(r"match-([1-9][0-9]{0,11})\.csv", card.name)
        check(match and match[1] in manifest, "计分板文件名或对局号不在清单中")
        mid = match[1]
        entry = manifest[mid]
        duration = entry["duration_ms"]
        check(type(duration) is int and duration > 0, "清单应包含游戏时长（毫秒）")
        try:
            data = read(card, 32768)
            seats, filled = roster(data, mid, entry)
            army = local(work / "army" / card.name)
            times = []
            if army.exists():
                times, values = army_table(
                    read(army, 8 * 1024**2), mid, seats, duration
                )
            if not filled:
                check(not times, "请先填写本局结算再附军队表")
                print(f"跳过空白计分板 #{mid}")
                continue
            verify_replay(work, mid, entry)
            add("scorecards/" + card.name, data)
            if times:
                add("army/" + card.name, values)
            proof = local(work / "proof" / mid)
            shots = sorted(p for p in proof.glob("*") if p.suffix.lower() == ".png")
            for n, path in enumerate(shots, 1):
                add(f"proof/{mid}/{n:03d}.png", screenshot(path))
            report["games"][mid] = {
                "sha256": entry["sha256"],
                "roster_sha256": entry["roster_sha256"],
                "duration_ms": duration,
                "army_times_ms": times,
                "proof_count": len(shots),
            }
            flags = "含 20:00" if 1200000 in times else "缺 20:00"
            print(
                f"#{mid} 军队记录 {len(times)} 个时点（{flags}），截图 {len(shots)} 张，手填待核实"
            )
        except (ValueError, csv.Error) as exc:
            raise ValueError(f"#{mid} {exc}") from exc
    check(report["games"], "没有已填写的结算表，未生成结果包")
    archive.writestr(
        "report.json", json.dumps(report, ensure_ascii=False, indent=2).encode()
    )


def build(workdir):
    work = local(Path(workdir))
    check(work.is_dir(), "请选择已经准备好的工作目录")
    manifest = json.loads(read(KIT / "manifest.json", 2 * 1024**2).decode("utf-8-sig"))[
        "games"
    ]
    check(isinstance(manifest, dict), "清单格式不符")
    for n in range(1, 10001):
        dest = work / ("results.zip" if n == 1 else f"results-{n}.zip")
        try:
            handle = os.open(
                dest,
                os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                0o600,
            )
        except FileExistsError:
            continue
        try:
            with (
                os.fdopen(handle, "w+b") as stream,
                zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as z,
            ):
                package(work, z, manifest)
            with zipfile.ZipFile(dest) as z:
                check(z.testzip() is None, "压缩包复核失败")
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
        return dest
    raise ValueError("同名结果包过多，请整理目录")


def main():
    parser = argparse.ArgumentParser(
        description="离线核对结算、原录像与可选军队表。不会上传。"
    )
    parser.add_argument("workdir", type=Path)
    args = parser.parse_args()
    try:
        output = build(args.workdir)
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        csv.Error,
        zipfile.BadZipFile,
    ) as exc:
        print(f"核对失败。{exc}", file=sys.stderr)
        return 1
    print(f"已保存在本机 {output}")
    print(
        "表格为手填待复核。原截图可能包含聊天与个人信息，请检查后再私下传送，勿公开发布。"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
