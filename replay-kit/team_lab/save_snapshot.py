"""Recover measured, *non-final* DE statistics from an embedded game save.

Ordinary SYNC records and the initial header do not qualify. replay_sync checks
the linked SAVE offsets, settings, identities, resignations, simulation clock
and POSTGAME before this reader touches the embedded resource counters.

The DE player attribute array uses float32 indices from mgz.header.playerstats.
In these DE builds the legacy per-player counters are now 25-wide tables.
Index 20 is units killed. Despite the old mgz labels, 154 is units lost
(including conversions away), 155 is buildings lost. Verify both sides of
the attribution matrices including Gaia, and the loss identities, before
export. Index 164 includes civilians and is never used as military value.
"""

import math
import re
import struct
import zlib
from pathlib import Path

from . import replay_sync
from .modern_replay import _header, _inflate, _take
from .save_army import attach

# NUL-terminated player name, 0x16, resource count, 0x21. DE 63+ stores
# two arrays. Use only the first and verify the fields after both arrays.
_COUNT = 601
_TAG = b"\x00\x16" + struct.pack("<I", _COUNT) + b"\x21"
_VALUES = struct.Struct(f"<{_COUNT}f")
_RESOURCES = ("food_collected", "wood_collected", "stone_collected", "gold_collected")


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _arrays(state, roster):
    """Confirm order by matching name, self diplomacy and in-game colour."""
    seats = {p["number"]: p for p in roster}
    n = len(seats) + 1
    markers = [m.start() for m in re.finditer(re.escape(_TAG), state)]
    _require(
        len(markers) == n and set(seats) == set(range(1, n)),
        "DE 存档玩家数量或资源布局异常",
    )
    rows = []
    for i, pos in enumerate(markers):
        name = seats[i]["name"].encode("utf8") if i else b"Gaia"
        start = pos - len(name)
        _require(
            start >= 7 + n * 4
            and state[start:pos] == name
            and struct.unpack_from("<H", state, start - 2)[0] == len(name) + 1,
            "DE 存档玩家名称或次序异常",
        )
        diplomacy = struct.unpack_from(f"<{n}i", state, start - 7 - n * 4)
        _require(
            diplomacy[i] == 1 and diplomacy.count(1) == 1,
            "DE 存档玩家席位不符",
        )
        off = pos + len(_TAG)
        after = off + 2 * _VALUES.size
        views = struct.unpack_from("<i", state, after + 9)[0]
        _require(
            state[after] == 11 and -2 <= views <= 256,
            "DE 存档视角字段异常",
        )
        civ = after + 18 + max(0, views) * 8
        label, length = struct.unpack_from("<HH", state, civ)
        if label == 0x0A60:
            _require(0 < length <= 256, "DE 存档文明标识异常")
            civ += 4 + length
        else:
            # Older DE builds have a numeric civilisation byte.
            _require(state[civ] == (seats[i]["civ"] if i else 0), "DE 存档文明不符")
            civ += 1
        _require(
            state[civ + 6 : civ + 9] == bytes((11, seats[i]["color"] if i else 8, 11)),
            "DE 存档玩家颜色或资源边界不符",
        )
        rows.append(_VALUES.unpack_from(state, off))
    return rows


def _stats(rows, roster):
    """Verify nonnegative counts, redundant totals and bilateral attribution."""
    n = len(rows)
    _require(3 <= n <= 9 and len(roster) + 1 == n, "DE 存档阵容异常")
    profiles = {p["number"]: str(p["profile"]) for p in roster}
    _require(
        set(profiles) == set(range(1, n))
        and len(set(profiles.values())) == len(roster)
        and all(
            uid.isdecimal() and 0 < int(uid) < 0xFFFFFFFF for uid in profiles.values()
        )
        and len({p["team"] for p in roster}) == 2,
        "DE 存档对手席位、账号或分队异常",
    )
    fields = (20, 41, 43, 154, 155, 240)
    for seat, row in enumerate(rows):
        _require(
            all(
                0 <= row[k] < 2**24 and row[k] == int(row[k])
                for k in (*fields, *range(300, 400))
            ),
            "DE 存档战损计数不是有效非负整数",
        )
        for base, inverse, outgoing, incoming in (
            (300, 325, 20, 154),
            (350, 375, 43, 155),
        ):
            _require(
                all(row[base + j] == rows[j][inverse + seat] for j in range(n))
                and not any(row[base + n : base + 25])
                and not any(row[inverse + n : inverse + 25]),
                "DE 存档战损矩阵的交叉记录不一致",
            )
            converted = row[240] if base == 300 else 0
            _require(
                row[outgoing] == sum(row[base : base + n])
                and row[incoming] == sum(row[inverse : inverse + n]) + converted,
                "DE 存档战损矩阵与合计不一致",
            )
    _require(
        sum(a[41] for a in rows) == sum(a[240] for a in rows),
        "DE 存档招降与被招降数不符",
    )
    players = {}
    for p in roster:
        seat = p["number"]
        a = rows[seat]
        _require(
            all(
                math.isfinite(a[k]) and 0 <= a[k] < 1e9
                for k in (11, 37, 40, 49, 164, 166, 167, 168, 169)
            )
            and a[49] == a[169],
            "DE 存档人口、单位价值或累计资源字段不符",
        )
        enemies = [q["number"] for q in roster if q["team"] != p["team"]]
        # Preserve measured 0/0 pairings. A conversion, friendly fire or
        # Gaia casualty must not be attributed to a hypothetical opponent.
        others = set(range(n)).difference(enemies)
        matchups = {
            profiles[j]: {"kills": int(a[300 + j]), "deaths": int(a[325 + j])}
            for j in enemies
        }
        _require(
            len(enemies) * 2 == len(roster)
            and sum(v["kills"] for v in matchups.values())
            == a[20] - sum(a[300 + j] for j in others)
            and sum(v["deaths"] for v in matchups.values())
            == a[154] - a[240] - sum(a[325 + j] for j in others),
            "DE 存档对敌战损与全局战损不一致",
        )
        players[profiles[seat]] = {
            "matchups": matchups,
            "slot": seat,
            "kills": int(a[20]),
            "losses": int(a[154]),
            "deaths": int(sum(a[325 : 325 + n])),
            "enemy_kills": int(sum(a[300 + j] for j in enemies)),
            "deaths_to_enemies": int(sum(a[325 + j] for j in enemies)),
            "conversions": int(a[41]),
            "converted_away": int(a[240]),
            "buildings_razed": int(a[43]),
            "buildings_lost": int(a[155]),
            "enemy_buildings_razed": int(sum(a[350 + j] for j in enemies)),
            **dict(zip(_RESOURCES, a[166:170], strict=True)),
            "resources_collected": sum(a[166:170]),
            "military_population": a[40],
            "civilian_population": a[37],
            "population": a[11],
            "population_reconciled": a[11] == a[37] + a[40],
            "all_units_value": a[164],
            "army_value": None,
            "enemy_units_value_killed": None,
            "units_value_lost": None,
        }
    for uid, record in players.items():
        for enemy, pair in record["matchups"].items():
            _require(
                players[enemy]["matchups"].get(uid)
                == {"kills": pair["deaths"], "deaths": pair["kills"]},
                "DE 存档敌方归因不一致",
            )
    return players


def extract(path, sync=None):
    """Return actual embedded frames, never infer a final score or absent save."""
    path = Path(path)
    try:
        with path.open("rb") as f:
            _, first = _take(f, "<II")
            if not first:
                if sync and sync.get("saves"):
                    raise ValueError("此录像未声明中途存档")
                return []
            # Revalidate the rare chapter-bearing files against the raw stream,
            # even when the caller passes a previously cached sync result.
            verified = replay_sync.parse(path)
            if sync is not None:
                _require(
                    sync["duration_ms"] == verified["duration_ms"]
                    and sync.get("saves") == verified.get("saves")
                    and {k: p["slot"] for k, p in sync["players"].items()}
                    == {k: p["slot"] for k, p in verified["players"].items()},
                    "DE 存档与同步记录不符",
                )
            f.seek(0)
            _, roster = _header(f)
            result = []
            pointer = first
            for frame in verified["saves"]:
                stamp = frame["time_ms"]
                _require(pointer == frame["offset"], "DE 存档偏移不符")
                f.seek(pointer)
                end, following = _take(f, "<II")
                state = _inflate(f, end - pointer)
                build = struct.unpack_from("<I", state, 16)[0]
                players = _stats(_arrays(state, roster), roster)
                attach(state, players)
                result.append(
                    {
                        "time_ms": stamp,
                        "remaining_ms": verified["duration_ms"] - stamp,
                        "build": build,
                        "source": "DE_SAVE",
                        "players": players,
                    }
                )
                pointer = following
            _require(not pointer, "DE 存档链不完整")
            return result
    except (struct.error, KeyError, IndexError, RuntimeError, zlib.error) as exc:
        raise ValueError("DE 存档结构或同步记录不完整") from exc


def extract_initial(path, sync=None):
    """Read a nonzero initial world from a *restored fragment* only.

    These counters start before the first action in this file. They belong
    to the in-game clock at the restart, never to the recorded fragment alone
    or to its final scoreboard. Keep a resumed game separate from full replays.
    """
    path = Path(path)
    try:
        with path.open("rb") as f:
            identity = {}
            _, roster = _header(f, identity=identity)
            if not identity["start_ms"]:
                _require(
                    not sync
                    or (not sync.get("start_ms") and sync.get("status") != "restored"),
                    "零时刻开局不能视作恢复的对局",
                )
                return []
            verified = replay_sync.inspect_restored(path)
            _require(
                verified["status"] == "restored"
                and all(verified[k] == v for k, v in identity.items())
                and 0 < verified["start_ms"] < verified["end_ms"]
                and {k: p["slot"] for k, p in verified["players"].items()}
                == {str(s["profile"]): s["number"] for s in roster},
                "恢复录像的阵容、版本或时钟未能验证",
            )
            if sync is not None:
                keys = ("status", "guid", "build", "start_ms", "end_ms")
                _require(
                    all(sync[k] == verified[k] for k in keys)
                    and {k: p["slot"] for k, p in sync["players"].items()}
                    == {k: p["slot"] for k, p in verified["players"].items()},
                    "恢复录像与同步记录不符",
                )
            f.seek(0)
            length, pointer = _take(f, "<II")
            _require(not pointer, "暂不合并包含中途存档的恢复片段")
            state = _inflate(f, length)
            players = _stats(_arrays(state, roster), roster)
            # A nonzero start time with only starting resources is not enough
            # evidence of counters that survived the save/restore operation.
            _require(
                any(p["resources_collected"] > 0 for p in players.values()),
                "恢复时没有可核验的累计采集记录",
            )
            attach(state, players)
            return [
                {
                    "time_ms": verified["start_ms"],
                    "remaining_ms": verified["end_ms"] - verified["start_ms"],
                    "build": identity["build"],
                    "source": "DE_RESTORE",
                    "players": players,
                }
            ]
    except (struct.error, KeyError, IndexError, RuntimeError, zlib.error) as exc:
        raise ValueError("恢复录像的存档结构或同步记录不完整") from exc
