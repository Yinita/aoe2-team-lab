"""Private replay inputs, process-independent receipts and strict evidence checks."""

import csv
import hashlib
import io
import json
import os
import re
import struct
import tempfile
import unicodedata
import zipfile
import zlib
from collections import Counter
from pathlib import Path

PILOT = "493892817"
MANIFEST = "c035620e909835371b70a32452c8f7efd9a0ca174065937f8ef80b360504de66"
ROSTER = "ab88f202ba3150543f85f0c617e5ddfe41f88dfb2ec77827c4847837edfa6ef1"
PRIOR = "599bff72cf8d3e7f7ce32829e52250836287e9285937ce73de777577a500cecd"
FIELDS = {
    "military": ("kills", "losses"),
    "economy": ("food", "wood", "gold", "stone"),
    "army20": ("army",),
    "army30": ("army",),
}
LABELS = {
    "slot": "颜色号",
    "kills": "单位击杀",
    "losses": "单位损失",
    "food": "采集食物",
    "wood": "采集木材",
    "gold": "采集黄金",
    "stone": "采集石料",
    "army": "存活军队价值",
}
SCREENS = {
    "military": "军事结算",
    "economy": "经济结算",
    "army20": "军队价值 · 20 分钟附近",
    "army30": "军队价值 · 30 分钟附近",
}
PNGS = {"browser.png", "clock.png", "finish.png", *(k + ".png" for k in FIELDS)}


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def store(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (
        obj
        if isinstance(obj, bytes)
        else json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False).encode()
    )
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(raw)
    os.replace(f.name, path)


def load(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def valid_clock(s):
    parts = unicodedata.normalize("NFKC", s).strip().replace(" ", "").split(":")
    if (
        len(parts) not in (2, 3)
        or not all(re.fullmatch("[0-9]{1,2}", p) for p in parts)
        or not all(len(p) == 2 and int(p) < 60 for p in parts[1:])
    ):
        return None
    return sum(int(p) * 60**i for i, p in enumerate(parts[::-1]))


def clock(seconds):
    if seconds is None:
        return ""
    return f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}"


def number(text, maximum=2000000):
    v = unicodedata.normalize("NFKC", text).strip()
    if not re.fullmatch(r"(?:[0-9]{1,9}|[0-9]{1,3}(?:,[0-9]{3})+)", v):
        return None
    n = int(v.replace(",", ""))
    return n if n <= maximum else None


def plain_path(p):
    p = Path(p).expanduser().absolute()
    need(not str(p).startswith(("\\\\", "//")), "工作目录必须在本机")
    if os.name == "nt":
        import ctypes

        need(
            ctypes.windll.kernel32.GetDriveTypeW(str(p.anchor)) == 3,
            "请选择本机固定磁盘",
        )
    for x in [p, *p.parents]:
        if x.exists():
            need(
                not x.is_symlink()
                and not getattr(x.stat(), "st_file_attributes", 0) & 1024,
                "不使用链接或目录联接",
            )
    return p


def header(raw, rule):
    """Validate the slots against the pinned roster. DE 67.2, 68.0 and 68.9."""
    end = struct.unpack_from("<I", raw)[0]
    need(8 < end < len(raw), "录像头越界")
    decoder = zlib.decompressobj(-15)
    stream = io.BytesIO(decoder.decompress(raw[8:end], 64 * 1024**2))
    need(decoder.eof and not decoder.unused_data, "录像头不完整")

    def read(fmt):
        return struct.unpack(fmt, stream.read(struct.calcsize(fmt)))

    def string():
        tag, n = read("<HH")
        need(tag == 0x0A60 and n <= 16384, "录像名称段无效")
        return stream.read(n)

    tag, flag, save, build, dlc = read("<8sfII16xI")
    need(
        tag == b"VER 9.4\0"
        and flag == -1
        and rule["save"] == round(save / 65536, 2)
        and rule["build"] == build
        and dlc < 129,
        "构建不符",
    )
    stream.read(4 * dlc)
    need(read("<12xI44xI42x")[1] == 8, "要求 4v4")
    people = {}
    for _ in range(8):
        color, team, _civ, n = read("<4xi2xB9xII")
        need(n <= 128, "文明段无效")
        stream.read(4 * n)
        string()
        stream.read(1)
        string()
        string()
        name = string().decode()
        kind, user, slot = read("<II4xi14x")
        if rule["save"] >= 67.2:
            string()
        need(
            kind == 2 and 1 <= slot <= 8 and 0 <= color < 8 and color + 1 not in people,
            "席位无效",
        )
        people[color + 1] = {
            "id": str(user),
            "slot": slot,
            "name": name,
            "raw_team": team,
        }
    return people


class Library:
    def __init__(self, root):
        self.root = plain_path(root)
        self.packed = self.root.is_file()

        def pinned(name, key):
            raw = self.get(name, 2_000_000)
            need(digest(raw) == key, "清单或阵容校验失败，请使用配套的 67 场私人包")
            return raw

        d = json.loads(pinned("manifest.json", MANIFEST))
        self.games = d["games"]
        self.roster = {}
        for r in csv.DictReader(
            io.StringIO(pinned("reference/roster.csv", ROSTER).decode("utf-8-sig"))
        ):
            self.roster.setdefault(r["match_id"], {})[r["player_id"]] = r
        need(
            d["pilot"] == PILOT
            and len(self.games) == 67
            and self.games.keys() == self.roster.keys(),
            "批次错误",
        )
        self.builds = Counter(v["build"] for v in self.games.values())

    def get(self, key, limit):
        if self.packed:
            with zipfile.ZipFile(self.root) as z:
                entry = z.getinfo("AoE2-Windows-67/" + key)
                need(0 < entry.file_size <= limit, "包内容长度异常")
                return z.read(entry)
        f = plain_path(self.root / key)
        need(0 < f.stat().st_size <= limit, "文件长度异常")
        return f.read_bytes()

    def replay(self, mid):
        rule = self.games[mid]
        buf = self.get(f"recordings/build-{rule['build']}/match-{mid}.zip", 12_000_000)
        need(
            len(buf) == rule["zip_size"] and digest(buf) == rule["zip_sha256"],
            "录像包不符 " + mid,
        )
        with zipfile.ZipFile(io.BytesIO(buf)) as z:
            need(
                z.namelist() == [f"AgeIIDE_Replay_{mid}.aoe2record"]
                and 0 < z.infolist()[0].file_size <= 72_000_000,
                "录像封装错误",
            )
            raw = z.read(z.infolist()[0])
        need(digest(raw) == rule["sha256"], "录像 SHA-256 不符")
        people = header(raw, rule)
        seats = self.roster[mid]
        need(
            len(seats) == 8 and seats.keys() == {v["id"] for v in people.values()},
            "名单不符",
        )
        for v in people.values():
            p = seats[v["id"]]
            need(
                int(p["slot"]) == v["slot"] and int(p["build"]) == rule["build"],
                "席位错误",
            )
            v.update(team=int(p["team"]), civ=p["civilization"], label=p["player"])
        need(
            len({(p["team"], p["raw_team"]) for p in people.values()}) == 2, "分队不符"
        )
        return raw, people

    def install(self, mid, folder):
        raw, people = self.replay(mid)
        folder = plain_path(folder)
        need(
            folder.is_dir() and folder.name.lower() == "savegame",
            "请选择游戏已有的 savegame 目录",
        )
        dst = plain_path(folder / f"{mid}.aoe2record")
        if dst.exists():
            need(
                dst.stat().st_size == len(raw)
                and digest(dst.read_bytes()) == self.games[mid]["sha256"],
                "存在不同内容的同名文件，已保留",
            )
        else:
            with dst.open("xb") as f:
                f.write(raw)
            need(
                digest(dst.read_bytes()) == self.games[mid]["sha256"], "写入后校验失败"
            )
        return people


def score(rule, people, receipt, review):
    """No imputation. Only accept a completed, reviewed, exact replay with all eight rows."""
    duration = rule["duration_ms"]
    need(
        receipt["replay"] == rule["sha256"] and receipt["build"] == rule["build"],
        "录像原件不符",
    )
    need(
        receipt["match"] == review["match"] and receipt["selected"] == receipt["match"],
        "局号不一致",
    )
    need(receipt["status"] == "captured" and review["confirmed"] is True, "未核准")
    need(
        receipt["duration_ms"] == duration
        and type(receipt["end_s"]) is int
        and abs(receipt["end_s"] * 1000 - duration) <= 2000,
        "终局时钟不符",
    )
    need(
        0 <= receipt["first_s"] <= 180
        and receipt["first_s"] < receipt["end_s"]
        and receipt["ticks"] >= 3,
        "缺少有效连续回放",
    )
    required = {"browser.png", "clock.png", "finish.png", "military.png", "economy.png"}
    need(required <= receipt["proof"].keys() <= PNGS, "缺少关键图证")
    need(
        {"military", "economy"} <= review["tables"].keys() <= FIELDS.keys(),
        "结算页不完整",
    )
    players = {p["id"]: {"army": {}} for p in people.values()}
    for kind, table in review["tables"].items():
        need(
            kind + ".png" in receipt["proof"] and kind in receipt["tables"],
            "表格无原始图证",
        )
        rows = table["rows"]
        need(
            len(rows) == 8 and {r["slot"] for r in rows} == set(range(1, 9)),
            "颜色号须为 1 至 8 各一次",
        )
        if kind.startswith("army"):
            t = table["time_s"]
            target = int(kind[4:]) * 60
            need(
                type(t) is int
                and abs(t - target) <= 30
                and 0 < t * 1000 <= duration
                and target * 1000 <= duration,
                "军队图时钟越界",
            )
        for r in rows:
            need(type(r["slot"]) is int, "颜色号无效")
            rec = players[people[r["slot"]]["id"]]
            for key in FIELDS[kind]:
                v = r.get(key)
                limit = 50000 if key in ("kills", "losses") else 2000000
                need(
                    type(v) is int and 0 <= v <= limit, "数值缺失或超限 " + LABELS[key]
                )
                if key == "army":
                    rec["army"][t * 1000] = v
                else:
                    rec[key] = v
    for rec in players.values():
        rec["resources_collected"] = sum(rec[k] for k in FIELDS["economy"])
        need(rec["resources_collected"] > 0, "采集全零，请检查结算页")
    need(sum(p["kills"] for p in players.values()) > 0, "全场击杀为零，需复核")
    return {"players": players}


def evidence(folder, mid, rule, people):
    raw = (folder / "capture.json").read_bytes()
    receipt = json.loads(raw)
    review = load(folder / "review.json")
    need(
        review["receipt"] == digest(raw) and receipt["match"] == mid,
        "核验记录与证据不匹配",
    )
    result = score(rule, people, receipt, review)
    for key, h in receipt["proof"].items():
        p = plain_path(folder / key)
        need(
            0 < p.stat().st_size <= 45_000_000 and digest(p.read_bytes()) == h,
            "图证内容变化 " + key,
        )
    return result
