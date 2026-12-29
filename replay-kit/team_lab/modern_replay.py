"""Conservative DE reader for equal teams of 1–4 human players.

From 67.2 the eight player records include an additional DE string.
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

# The save format alone is insufficient to identify player block layouts.
# Keep the list limited to local, clock-checked recordings and the SAGE pair.
_BUILDS = {
    (63.0, 133431),
    (64.3, 143421),
    (64.3, 145651),
    (66.3, 153015),
    (66.3, 153638),
    (66.3, 155976),
    (66.6, 162286),
    (67.2, 169409),
    (67.2, 169652),
    (67.2, 170934),
    (67.2, 174992),
    (67.2, 175278),
    (68.0, 177723),
    (68.0, 178524),
    (68.0, 179158),
    (68.0, 180059),
    (68.9, 185872),
    (68.9, 188329),
}


class UnsupportedBuild(ValueError):
    """Allow older builds to be handled by the legacy decoder."""


def _civ_name(civ, civilizations):
    # mgz 1.8.51 stops at 59. Confirmed against Companion by profile and
    # slot in 519163973, 522754180, 518465698, 517237449 and 508463430.
    extra = {60: "Saxons", 61: "Varangians", 62: "Danes"}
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


def _inflate(handle, length):
    if not 8 < length <= 32 * 1024**2:
        raise ValueError("录像文件头长度异常")
    decoder = zlib.decompressobj(-15)
    payload = handle.read(length - 8)
    raw = decoder.decompress(payload, 64 * 1024**2)
    if len(payload) != length - 8 or not decoder.eof or decoder.unused_data:
        raise ValueError("录像文件头不完整或过大")
    return raw


def _header(handle, *, anonymous=False, chapter=None, identity=None):
    """Read the same player slots for both the command and SYNC decoders."""
    from mgz.fast.header import parse_version
    from mgz.util import Version

    length, pointer = _take(handle, "<II")
    stream = io.BytesIO(_inflate(handle, length))
    version, game, save, log = parse_version(stream, handle)
    build, ndlc = _take(stream, "<I16xI")
    if (
        (version, game, log) != (Version.DE, "VER 9.4", 5)
        or (save, build) not in _BUILDS
        or ndlc > 128
    ):
        raise UnsupportedBuild(f"未核验的 DE 版本 {save} build {build}")
    stream.read(ndlc * 4)
    map_id, count = _take(stream, "<12xI44xI42x")
    # The public SAGE control is a 1v1 with both IDs redacted. This must
    # never relax account checks when matching ranked or tournament games.
    allow_redacted = anonymous and build == 170934 and count == 2
    if count not in (2, 4, 6, 8):
        raise ValueError("需要两支人数相等的队伍")
    slots, extras, kind_offsets = [], [], {}
    # In 63.0 and 64.3 the active players are listed first and unopened
    # slots have a shorter, separate layout after a settings block.
    for _ in range(8 if save >= 66.3 else count):
        color, team, civ, custom = _take(stream, "<4xi2xB9xII")
        if custom > 128:
            raise ValueError("自定义文明数据异常")
        # This optional selection list is independent of civilization_id.
        # In 518465698 P1, P5 and P7 actually played civs outside the list.
        stream.read(custom * 4)
        _string(stream)
        stream.read(1)
        _string(stream)
        if save >= 66.3:
            _string(stream)  # Filtered display name.
        name = _string(stream)
        pos = stream.tell()
        human, profile, number = _take(
            stream, "<II4xi14x" if save >= 64.3 else "<II4xi10x"
        )
        if save >= 67.2:
            extra = stream.tell()
            _string(stream)  # Added after each player, including unused slots.
            extras.append((extra, stream.tell()))
        # League 3v3 recorder seats 7–8 may retain a colour even when
        # explicitly closed. Never discard a signed-in player by colour.
        if (
            number == -1
            and -1 <= color < 8
            and human == 1
            and profile == 0xFFFFFFFF
            and team == 0
            and not name
        ):
            continue
        if (
            human != 2
            or not (_id(profile) or (allow_redacted and profile == 0))
            or not 2 <= team <= 9
            or not 0 <= color < 8
        ):
            raise ValueError("需要真人玩家及明确的分队")
        kind_offsets[number] = pos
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
    profiles = {p["profile"] for p in slots}
    redacted = allow_redacted and profiles == {0}
    if (
        len(slots) != count
        or sorted(groups.values()) != [count // 2, count // 2]
        or {p["number"] for p in slots} != set(range(1, count + 1))
        or len({p["color"] for p in slots}) != count
        or (not redacted and (len(profiles) != count or 0 in profiles))
    ):
        raise ValueError("阵容不完整或账号重复")
    for p in slots:
        p["team"] = sorted(groups).index(p["team"]) + 1
    if (chapter is not None and pointer) or identity is not None:
        from mgz.fast.header import parse_de

        if pointer and (pointer < handle.tell() or (save != 68.9 and save != 68.0)):
            raise ValueError("未支持的中途存档格式")
        # Decode the variable-length DE settings with mgz 1.8.51. Only its
        # input copy omits the extra per-player strings absent in that schema.
        raw = stream.getvalue()
        normalized = bytearray(raw[: 1024**2])
        for start, stop in reversed(extras):
            del normalized[start:stop]
        settings = io.BytesIO(normalized)
        settings.seek(16)
        de = parse_de(settings, version, save)
        anchor = settings.tell() + sum(b - a for a, b in extras)
        clock = anchor + (16 if save >= 67.2 else 8)
        start_ms = struct.unpack_from("<I", raw, clock)[0]
        if (
            anchor <= stream.tell()
            or de["build"] != build
            or de["rms_map_id"] != map_id
        ):
            raise ValueError("DE 对局设置不完整")
        if identity is not None:
            identity.update(guid=de["guid"], start_ms=start_ms, build=build)
        if chapter is not None and pointer:
            from uuid import UUID

            # The save-dependent trailer in 68.0 starts 66 bytes before
            # the settings end (8 bytes for 68.9). The game GUID, full lobby
            # and player records must remain in the exact prefix comparison.
            stop = anchor - (66 if save == 68.0 else 8)
            if start_ms or raw[stream.tell() : stop].count(UUID(de["guid"]).bytes) != 1:
                raise ValueError("初始存档状态异常")
            chapter.update(
                offset=pointer,
                prefix=raw[:stop],
                kinds=kind_offsets,
                clock=clock,
            )
    return map_id, slots


def _chapter(handle, start, chapter, elapsed, resigned):
    """Accept only declared DE saves matching the original game and clock.

    mgz labels *any* unknown opcode as SAVE. Validate the pointer chain, the
    entire DE settings/roster through the lobby identifiers, the state changes
    of already resigned players and the embedded simulation time before resuming.
    """
    end = handle.tell()
    if not chapter or chapter["offset"] != start or not elapsed:
        raise ValueError("未声明的中途存档")
    handle.seek(start)
    boundary, next_offset = _take(handle, "<II")
    if boundary != end or (next_offset and next_offset <= end):
        raise ValueError("中途存档边界异常")
    state = _inflate(handle, end - start)
    expected = bytearray(chapter["prefix"])
    struct.pack_into("<I", expected, 20, 0)  # New game timestamp cleared on save.
    for seat in resigned:
        struct.pack_into("<I", expected, chapter["kinds"][seat], 3)
    if not state.startswith(expected):
        raise ValueError("中途存档版本、地图、阵容或已投降席位不符")
    if struct.unpack_from("<I", state, chapter["clock"])[0] != elapsed:
        raise ValueError("中途存档时钟不一致")
    if next_offset:
        chapter["offset"] = next_offset
    else:
        chapter.clear()
    return state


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


def _body(handle, players, chapter=None):
    from mgz import fast
    from mgz.summary.full import AI_ACTIONS

    fast.meta(handle)
    duration = 0
    counts = Counter()
    actions, ages = [], []
    resigned = set()
    while True:
        start = handle.tell()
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
            if chapter or not duration or payload.get("world_time") != duration:
                raise ValueError("结束时间与游戏同步时钟不一致")
            break
        elif op == fast.Operation.SAVE:
            _chapter(handle, start, chapter, duration, resigned)
    return duration, counts, actions, _replay_ages(ages, duration), resigned


def parse(path):
    """Read a completed supported recording. Reject mismatched and truncated files."""
    from mgz.reference import get_dataset
    from mgz.util import Version

    try:
        with Path(path).open("rb") as stream:
            chapter = {}
            level, seats = _header(stream, chapter=chapter)
            duration, counts, actions, ages, resigned = _body(stream, seats, chapter)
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
