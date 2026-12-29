"""SAGE archive reader for authorized exports only."""

import json
import math
import re
import zipfile
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import pairwise

from .sage_army import timeline
from .sage_combat import summarize

RES = ("food", "wood", "gold", "stone")
WIN = "sage:windowId"
SOURCES = ("world", "players", "events", "entities", "masters", "settings")


def load_tables(path):
    import pyarrow as pa
    import pyarrow.parquet as pq

    tabs = {}
    with zipfile.ZipFile(path) as z:
        files = z.infolist()
        for name in SOURCES:
            parts = [f for f in files if f.filename == name + ".parquet"]
            if len(parts) != 1 or parts[0].file_size > 384 * 1024**2:
                raise ValueError(f"{name} 表缺失、重复或过大")
            # Read the named streams only, never extract paths from an archive.
            f = pq.ParquetFile(pa.BufferReader(z.read(parts[0])))
            meta = f.metadata
            if (
                meta.num_rows > 30_000_000
                or sum(
                    meta.row_group(i).total_byte_size
                    for i in range(meta.num_row_groups)
                )
                > 2_000_000_000
            ):
                raise ValueError(f"{name} 表超出本机处理上限")
            # Project away large nested actions and production queues. PyArrow
            # cannot concatenate some 1 Hz exports with nested multi-chunk data.
            if name == "entities":
                columns = [
                    WIN,
                    "id",
                    "ownerId",
                    "masterId",
                    "refMasterId",
                    "type",
                    "state",
                    "hp",
                    "doppleFlag",
                    "sage:ductType",
                    "sage:creationTime",
                    "sage:deletionTime",
                    "firedFromId",
                ]
            elif name == "masters":
                columns = [
                    WIN,
                    "id",
                    "playerId",
                    "type",
                    "objectGroup",
                    "attributesHeld",
                    "buildInventory",
                ]
            else:
                columns = None
            if columns is None:
                tabs[name] = f.read()
            else:
                tabs[name] = pa.Table.from_batches(
                    f.iter_batches(
                        columns=[c for c in columns if c in f.schema_arrow.names],
                        batch_size=32768,
                    )
                )
    return tabs


def resources(row):
    values = [row.get(r + "Total") for r in RES]
    if any(
        type(x) not in (int, float) or not math.isfinite(x) or x < 0 for x in values
    ):
        return None
    return values


def extract(tables):
    clock = {r[WIN]: r["time"] for r in tables["world"].to_pylist()}
    ms = sorted(clock.values())
    if (
        len(ms) < 2
        or len(ms) != len(set(ms))
        or len(ms) != len(tables["world"])
        or ms[0] > 61000
        or any(t2 - t1 > 61000 for t1, t2 in pairwise(ms))
    ):
        raise ValueError("引擎时间线缺失、重复或中断")
    groups = defaultdict(dict)
    for row in tables["players"].to_pylist():
        slot = row["id"]
        if slot == 0:
            continue
        stamp = clock[row[WIN]]
        if stamp in groups[slot]:
            raise ValueError("重复玩家时间点")
        groups[slot][stamp] = row
    if len(groups) not in (2, 4, 6, 8) or any(
        set(g) != set(ms) for g in groups.values()
    ):
        raise ValueError("缺少完整的玩家时间线")
    if tables["events"]["worldTime"].length() and any(
        t is not None and t > ms[-1] + 1000
        for t in tables["events"]["worldTime"].to_pylist()
    ):
        raise ValueError("末帧落后于事件流")
    army = timeline(tables)
    combat = summarize(tables)
    seats = []
    for slot in sorted(groups):
        snapshots = groups[slot]
        last = snapshots[ms[-1]]

        def unique(key, group=snapshots, seat=slot):
            values = {r.get(key) for r in group.values() if r.get(key) is not None}
            if len(values) > 1:
                raise ValueError(f"席位 {seat} 的 {key} 不一致")
            return next(iter(values), None)

        if last.get("gameStatus") not in (1, 2):
            raise ValueError("没有完整的胜负结算")
        frames = []
        prev = None
        for point in army[slot]:
            t = point["world_ms"]
            player = snapshots[t]
            amounts = resources(player)
            if prev and amounts and any(a + 0.01 < b for a, b in zip(amounts, prev)):
                raise ValueError("累计采集出现回退，需核对断线或恢复局")
            if amounts:
                prev = amounts
            frames.append(
                [
                    t,
                    point["army_value"],
                    round(sum(amounts), 3) if amounts else None,
                    player.get("militaryPop"),
                    player.get("civilianPop"),
                ]
            )
        costs = [v[1] for v in frames if v[1] is not None]
        collected = resources(last)
        profile = unique("profileId")
        seats.append(
            {
                "slot": slot,
                "profile_id": str(profile) if profile else None,
                "team": unique("resolvedTeamId"),
                "name": last.get("name"),
                "won": last["gameStatus"] == 1,
                "civ": last.get("civilization"),
                **combat[slot],
                "totals": collected,
                "resources_collected": frames[-1][2],
                "army_end": frames[-1][1],
                "army_peak_observed": max(costs, default=None),
                "valid_frames": len(costs),
                "frames": frames,
            }
        )
    if sum(p["won"] for p in seats) != len(seats) // 2:
        raise ValueError("双方胜负未确认")
    if len(seats) > 2:
        teams = Counter(p["team"] for p in seats)
        if (
            None in teams
            or len(teams) != 2
            or len(set(teams.values())) != 1
            or len({(p["team"], p["won"]) for p in seats}) != 2
        ):
            raise ValueError("缺少完整且一致的真实分队")
    for field in ("", "eco_", "military_"):
        if sum(p.get(field + "kills") or 0 for p in seats) != sum(
            p.get(field + "losses") or 0 for p in seats
        ):
            raise ValueError("击杀与战损合计不符")
    return {
        "duration_ms": ms[-1],
        "map": tables["settings"]["mapName"][0].as_py(),
        "players": seats,
    }


@lru_cache(maxsize=1)
def _de_civs():
    from mgz.reference import get_dataset
    from mgz.util import Version

    return {
        "60": "Saxons",
        "61": "Varangians",
        **{
            key: row["name"]
            for key, row in get_dataset(Version.DE, None)[1]["civilizations"].items()
        },
    }


def _civilization(raw):
    from .data import CIVS

    if raw in (None, "", 0, "0", "Unknown", "未知"):
        return None
    name = str(raw)
    if name.isdecimal():
        name = _de_civs().get(name)
    return CIVS.get(name, name)


def _level(name):
    from .data import MAPS

    if not name or name in ("Unknown", "未知地图", "未识别地图"):
        return None
    return MAPS.get(name, name)


def _check_context(report, game, *, alternative=False):
    """Cross-check observed facts, never comparing wall time to simulation time."""
    level = _level(report.get("map"))
    recorded = _level(game.get("map"))
    # Missing data on an alternative fixture cannot disprove a collision.
    if (
        not level
        or (not recorded and not alternative)
        or (recorded and level not in (recorded, _level(game.get("map_alias"))))
    ):
        raise ValueError("地图未识别或与对局记录不符")
    seconds = game.get("game_seconds")
    elapsed = report["duration_ms"]
    if not isinstance(elapsed, int) or elapsed <= 0:
        raise ValueError("缺少有效游戏内时长")
    if seconds is not None and (
        not math.isfinite(seconds)
        or seconds <= 0
        or abs(elapsed - 1000 * seconds) > 2000
    ):
        raise ValueError("游戏内时长与对局记录不符")
    expected = {
        str(p["id"]): _civilization(p.get("civ"))
        for team in game["teams"]
        for p in team
    }
    complete = True
    for p in report["players"]:
        actual = _civilization(p.get("civ"))
        known = expected[p["profile_id"]]
        if actual is None or known is None:
            complete = False
        elif actual != known:
            raise ValueError("玩家文明与对局记录不符")
    return complete or seconds is not None


def _match_sides(report, game):
    """Require exact player IDs, intact sides and compatible results. No alias matching."""
    ids = [p["profile_id"] for p in report["players"]]
    expected = {str(p["id"]): i for i, t in enumerate(game["teams"]) for p in t}
    if (
        None in ids
        or len(ids) != len(set(ids))
        or len(ids) not in (4, 6, 8)
        or any(
            not isinstance(k, str)
            or not re.fullmatch(r"[1-9][0-9]{0,9}", k)
            or int(k) >= 4294967295
            for k in ids
        )
        or set(ids) != set(expected)
        or len(expected) != sum(map(len, game["teams"]))
    ):
        raise ValueError("全部真实账号必须与对局逐一匹配")
    if (
        game["won"] not in (0, 1)
        or len(game["teams"]) != 2
        or len(game["teams"][0]) != len(game["teams"][1])
        or any(
            p["won"] != (expected[p["profile_id"]] == game["won"])
            for p in report["players"]
        )
    ):
        raise ValueError("结算结果与对局不符")
    by_side = {(expected[p["profile_id"]], p["team"]) for p in report["players"]}
    if (
        len(by_side) != 2
        or len({t for _, t in by_side}) != 2
        or any(t is None for _, t in by_side)
    ):
        raise ValueError("两队阵容无法核验")
    for player in report["players"]:
        player.update(id=player["profile_id"], team=expected[player["profile_id"]])
    return report


def _native_id(path, tables):
    """Do not confuse the filename, a UUID, or a player ID with a match number."""
    settings = tables["settings"]
    if len(settings) != 1:
        raise ValueError("应有且只有一行对局设置")
    sources = settings.to_pylist()
    with zipfile.ZipFile(path) as archive:
        descriptors = [x for x in archive.infolist() if x.filename == "descriptor.json"]
        if descriptors:
            if len(descriptors) != 1 or descriptors[0].file_size > 1024**2:
                raise ValueError("描述文件重复或过大")
            doc = json.loads(archive.read(descriptors[0]))
            if not isinstance(doc, dict) or not isinstance(
                doc.get("metadata", {}), dict
            ):
                raise ValueError("对局元数据缺失或格式异常")
            sources.extend((doc, doc.get("metadata", {})))
    native = set()
    for container in sources:
        for key in ("matchId", "gameId", "match_id", "game_id"):
            val = container.get(key)
            if val is None or val == "":
                continue
            if not re.fullmatch(r"[1-9][0-9]{0,11}", str(val)):
                raise ValueError("内置局号非有效公开数字编号")
            native.add(str(val))
    if len(native) > 1:
        raise ValueError("文件内多个对局号冲突")
    return next(iter(native), None)
