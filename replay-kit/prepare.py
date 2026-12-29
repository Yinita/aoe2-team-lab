"""Offline AoE II DE replay staging for the verified 11-game handoff. Python 3.9+."""

import argparse
import csv
import hashlib
import io
import os
import stat
import struct
import sys
import zipfile
import zlib
from pathlib import Path

SIZE = 22_902_250
DIGEST = "24fb1e3d054fe65286cd2e22eeb89b8926864db317dffcc84bfc23d0893ba8d0"
NOMAD = "493892817"
BUILDS = {
    **dict.fromkeys((NOMAD, "504224673", "504218574"), 180059),
    **dict.fromkeys(
        (
            "522754180",
            "522282595",
            "522258839",
            "521403076",
            "519163973",
            "519159532",
            "518465698",
            "518456111",
        ),
        188329,
    ),
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def local(path):
    path = Path(os.path.abspath(path.expanduser()))
    require(not path.drive.startswith("\\\\"), "请使用本机路径")
    for item in [*reversed(path.parents), path]:
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        require(
            not stat.S_ISLNK(info.st_mode)
            and not (
                getattr(info, "st_file_attributes", 0)
                & stat.FILE_ATTRIBUTE_REPARSE_POINT
            ),
            f"不接受链接或重解析点 {item}",
        )
    return path


def read_package(path, everything):
    require(path.is_file() and path.stat().st_size == SIZE, "录像包大小或文件类型不符")
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == DIGEST, "录像包 SHA-256 不匹配")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        names = {"replays.csv", "说明.txt"}
        for mid, build in BUILDS.items():
            names.add(f"build-{build}/AgeIIDE_Replay_{mid}.aoe2record")
            names.add(f"scorecards/match-{mid}.csv")
        require(
            len(archive.infolist()) == len(names) and set(archive.namelist()) == names,
            "录像包包含重复、缺失或未列明的文件",
        )
        rows = list(
            csv.reader(io.StringIO(archive.read("replays.csv").decode("utf-8-sig")))
        )[1:]
        require(
            len(rows) == len(BUILDS)
            and all(len(r) == 9 for r in rows)
            and {r[0] for r in rows} == BUILDS.keys(),
            "对局清单不符",
        )
        games = []
        for row in rows:
            mid = row[0]
            build = BUILDS[mid]
            require(str(build) == row[7], f"#{mid} 清单版本不符")
            if not everything and mid != NOMAD:
                continue
            record = Path(f"build-{build}") / f"AgeIIDE_Replay_{mid}.aoe2record"
            form = Path("scorecards") / f"match-{mid}.csv"
            data = archive.read(record.as_posix())
            require(hashlib.sha256(data).hexdigest() == row[8], f"#{mid} 录像摘要错误")
            end = struct.unpack_from("<I", data)[0]
            prefix = zlib.decompressobj(-15).decompress(data[8:end], 20)
            version, sentinel, save, actual = struct.unpack("<8sfII", prefix)
            require(
                version == b"VER 9.4\x00"
                and sentinel == -1
                and actual == build
                and round(save / 65536, 1) == float(row[6]),
                f"#{mid} 录像内部版本不符",
            )
            games.append((record, data, form, archive.read(form.as_posix())))
        return games


def prepare(package, workdir, savegame=None, everything=False):
    games = read_package(local(package), everything)
    workdir = local(workdir)
    if savegame is not None:
        savegame = local(savegame)
        require(savegame.is_dir(), "--savegame 必须是已存在的本机目录")
    pending = {}
    for record, data, form, template in games:
        targets = [(workdir / record, data, False), (workdir / form, template, True)]
        if savegame is not None:
            targets.append((savegame / record.name, data, False))
        for dst, content, editable in targets:
            dst = local(dst)
            require(
                all(not parent.exists() or parent.is_dir() for parent in dst.parents),
                f"目标目录冲突 {dst}",
            )
            if dst.exists():
                require(dst.is_file(), f"目标文件类型不符 {dst}")
                require(
                    editable
                    or (
                        dst.stat().st_size == len(content)
                        and dst.read_bytes() == content
                    ),
                    f"同名录像内容不同，已保留原文件 {dst}",
                )
                print("保留", dst)
            else:
                pending[dst] = content
    for dst, content in pending.items():
        dst.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        local(dst)
        with dst.open("xb") as f:
            f.write(content)
        require(dst.read_bytes() == content, f"写入校验失败 {dst}")
        print("已准备", dst)
    print(f"核验通过，共 {len(games)} 局。录像可能含原始聊天，请保留在本机。")
    return len(games)


def main():
    parser = argparse.ArgumentParser(
        description="在本机校验并准备 AoE II DE 录像。默认只处理游牧局 #493892817。"
    )
    parser.add_argument("package", type=Path, help="原始 yo-xuanlv-4v4.zip")
    parser.add_argument(
        "--workdir",
        type=Path,
        default=Path.home() / "AoE2-private",
        help="私有工作目录，默认用户主目录下的 AoE2-private",
    )
    parser.add_argument("--all", action="store_true", help="准备全部 11 场")
    parser.add_argument(
        "--savegame", type=Path, help="额外复制选中录像至已存在的游戏存档目录"
    )
    args = parser.parse_args()
    try:
        prepare(args.package, args.workdir, args.savegame, args.all)
    except (OSError, ValueError, struct.error, zipfile.BadZipFile, zlib.error) as exc:
        print(f"准备失败。{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
