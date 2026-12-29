"""Conservative DE 68.9 reader for equal teams of 1–4 human players.

Build 188329 appends a DE string to each of the eight player records.
Read only that header prefix and use mgz's native body decoder. No game
simulation, snapshots, private messages, or replay metadata are exported.
"""

import io
import json
import struct
import zlib
from collections import Counter
from pathlib import Path

from .performance import _id, _replay_ages, _replay_queues, _replay_tributes, _times


class UnsupportedBuild(ValueError):
    """Allow older builds to be handled by the legacy decoder."""


def _civ_name(civ, civilizations):
    # mgz 1.8.51 stops at 59. Confirmed against Companion by profile and
    # slot on build 188329: 519163973 P5, 522754180 P2 and 518465698 P2.
    extra = {60: "Saxons", 61: "Varangians"}
    return civilizations.get(str(civ), {}).get("name") or extra.get(civ)


def _take(stream, fmt):
    return struct.unpack(fmt, stream.read(struct.calcsize(fmt)))


def _string(stream):
    sentinel, size = _take(stream, "<HH")
    if sentinel != 0x0A60 or size > 16384:
        raise ValueError("无法校验 DE 名单字段")
    data = stream.read(size)
    if len(data) != size:
        raise ValueError("DE 名单不完整")
    return data


def _header(handle):
    from mgz.fast.header import parse_version
    from mgz.util import Version

    (length,) = _take(handle, "<I4x")
    if length < 8 or length > 32 * 1024**2:
        raise ValueError("录像文件头长度异常")
    decoder = zlib.decompressobj(-15)
    stream = io.BytesIO(decoder.decompress(handle.read(length - 8), 64 * 1024**2))
    if not decoder.eof or decoder.unused_data:
        raise ValueError("录像文件头不完整或过大")
    version, game, save, log = parse_version(stream, handle)
    build, ndlc = _take(stream, "<I16xI")
    if (version, game, save, log, build) != (
        Version.DE,
        "VER 9.4",
        68.9,
        5,
        188329,
    ) or ndlc > 128:
        raise UnsupportedBuild("当前只支持已校验的 DE 68.9 build 188329")
    stream.read(ndlc * 4)
    map_id, count = _take(stream, "<12xI44xI42x")
    slots = []
    for _ in range(8):
        color, team, civ, custom = _take(stream, "<4xi2xB9xII")
        if custom > 128:
            raise ValueError("自定义文明数据异常")
        # This optional selection list is independent of civilization_id.
        # In 518465698 P1, P5 and P7 actually played civs outside the list.
        stream.read(custom * 4)
        _string(stream)
        stream.read(1)
        _string(stream)
        _string(stream)
        name = _string(stream)
        human, profile, number = _take(stream, "<II4xi14x")
        _string(stream)  # Added after each player, including unused slots.
        if number == -1 and color == -1:
            continue
        if human != 2 or not _id(profile) or team < 2 or not 0 <= color < 8:
            raise ValueError("需要真人玩家及明确的分队")
        slots.append(
            {
                "number": number,
                "profile": profile,
                "color": color,
                "team": team,
                "civ": civ,
                "name": name.decode("utf8"),
            }
        )
    groups = Counter(p["team"] for p in slots)
    if (
        count not in (2, 4, 6, 8)
        or len(slots) != count
        or sorted(groups.values()) != [count // 2, count // 2]
        or {p["number"] for p in slots} != set(range(1, count + 1))
        or any(len({p[k] for p in slots}) != count for k in ("profile", "color"))
    ):
        raise ValueError("阵容不完整或账号重复")
    for p in slots:
        p["team"] = sorted(groups).index(p["team"]) + 1
    return map_id, slots


def _announcement(raw, ms, players):
    from mgz.common.chat import Chat, parse_chat

    if not raw:
        return None
    try:
        entry = json.loads(raw.strip(b"\x00"))
        slot = entry["player"]
        if not entry.get("messageAGP", "").startswith(f"@#{slot}<player_id,{slot},"):
            return None
        event = parse_chat(raw, "utf-8", ms, players)
        if event.get("type") == Chat.AGE:
            return event
    except (UnicodeError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return None


def _body(handle, players):
    from mgz import fast
    from mgz.summary.full import AI_ACTIONS

    fast.meta(handle)
    duration = 0
    counts = Counter()
    actions, ages = [], []
    resigned = set()
    while True:
        op, payload = fast.operation(handle)
        if op == fast.Operation.SYNC:
            duration += payload[0]
        elif op == fast.Operation.CHAT:
            event = _announcement(payload, duration, players)
            if event:
                ages.append(event)
        elif op == fast.Operation.ACTION:
            kind, fields = payload
            if "player_id" in fields and kind not in AI_ACTIONS:
                counts[fields["player_id"]] += 1
            if kind == fast.Action.RESIGN:
                resigned.add(fields["player_id"])
            if kind.name in ("DE_QUEUE", "RESIGN", "DE_TRIBUTE", "TRIBUTE"):
                actions.append((duration, kind, fields))
        elif op == fast.Operation.POSTGAME:
            if not duration or payload.get("world_time") != duration:
                raise ValueError("结束时间与游戏同步时钟不一致")
            break
        elif op == fast.Operation.SAVE:
            raise ValueError("暂不支持中途恢复的录像")
    return duration, counts, actions, _replay_ages(ages, duration), resigned


def parse(path):
    """Read a completed supported recording. Reject mismatched and truncated files."""
    from mgz.reference import get_dataset
    from mgz.util import Version

    try:
        with Path(path).open("rb") as stream:
            level, seats = _header(stream)
            duration, counts, actions, ages, resigned = _body(stream, seats)
    except (
        struct.error,
        EOFError,
        RuntimeError,
        zlib.error,
        KeyError,
        IndexError,
        AssertionError,
    ) as exc:
        raise ValueError("无法解析此版本或录像不完整") from exc
    dataset = get_dataset(Version.DE, None)[1]
    ids = [p["number"] for p in seats]
    queues = _replay_queues(actions, ids, duration)
    tributes = _replay_tributes(actions, ids)
    standing = {p["team"] for p in seats if p["number"] not in resigned}
    decided = len(standing) == 1 and resigned.issubset(ids)
    players = []
    for p in seats:
        slot = p["number"]
        sent, received = tributes.get(slot, (None, None))
        players.append(
            {
                "id": str(p["profile"]),
                "insights_id": None,
                "name": p["name"],
                "team": p["team"],
                "won": p["team"] in standing if decided else None,
                "civ": _civ_name(p["civ"], dataset["civilizations"]),
                "eapm": round(counts[slot] * 60000 / duration)
                if counts[slot]
                else None,
                "eco_apm": None,
                "military_apm": None,
                "tribute_sent": sent,
                "tribute_received": received,
                **queues[slot],
                **_times(ages[slot], duration),
            }
        )
    return {
        "map": dataset["maps"].get(str(level)),
        "source": "本地录像",
        "duration": duration // 1000,
        "players": players,
    }
