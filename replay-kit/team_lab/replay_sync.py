"""Offline DE SYNC stock observations. No interpolation or cumulative income.

The DE extension is eight records of eleven little-endian uint32s. Field 1
is the bank reading, field 8 is the player number. Read even zero balances,
which mgz.fast.sync omits from its convenience payload. Require clock and
roster agreement at every observation, then reconcile the POSTGAME clock.
"""

import struct
import zlib
from pathlib import Path

from .modern_replay import _chapter, _header

_ROW = struct.Struct("<11I")
_FRAME_SIZE = 12 + 8 * _ROW.size + 4


def _read_frame(raw, duration, seats):
    if len(raw) != _FRAME_SIZE or struct.unpack_from("<I", raw, 8)[0] != 0:
        raise ValueError("SYNC 帧长度或标记错误")
    if struct.unpack_from("<I", raw, -4)[0] != duration:
        raise ValueError("SYNC 时钟不一致")
    values = {}
    for row in _ROW.iter_unpack(raw[12:-4]):
        seat = row[8]
        if not any(row):
            continue
        if seat not in seats or seat in values or row[0] or row[5]:
            raise ValueError("SYNC 未知席位或字段布局")
        values[seat] = row[1]
    if values.keys() != seats.keys():
        raise ValueError("SYNC 缺少玩家")
    return values


def _body(f, slots, chapter=None, *, prefix_end=None, start_ms=0):
    from mgz import fast

    players = {pid: {"slot": seat, "points": []} for seat, pid in slots.items()}
    fast.meta(f)
    elapsed = last = start_ms
    saves, resigned = [], set()
    while True:
        start = f.tell()
        if start == prefix_end:
            # Diagnostic use only. Never invent the terminal clock, score,
            # winner or anything between the last frame and the real finish.
            if not last or chapter:
                raise ValueError("缺少同步读数或存档不完整")
            return {
                "status": "incomplete",
                "observed_until_ms": elapsed,
                "players": players,
            }
        op, payload = fast.operation(f)
        if op == fast.Operation.SYNC:
            elapsed += payload[0]
            if payload[1] is None:
                continue
            size = f.tell() - start
            if size != _FRAME_SIZE or elapsed <= last:
                raise ValueError("不支持的同步数据或重复时刻")
            f.seek(start)
            rows = _read_frame(f.read(size), elapsed, slots)
            for seat, value in rows.items():
                players[slots[seat]]["points"].append([elapsed, value])
            last = elapsed
        elif prefix_end is not None and op == fast.Operation.CHAT:
            # The library permits a short read of the final chat payload.
            f.seek(start + 8)
            (declared,) = struct.unpack("<I", f.read(4))
            if declared != len(payload):
                raise ValueError("消息数据不完整")
            f.seek(declared, 1)
        elif op == fast.Operation.ACTION and payload[0] == fast.Action.RESIGN:
            resigned.add(payload[1]["player_id"])
        elif op == fast.Operation.SAVE:
            _chapter(f, start, chapter, elapsed, resigned)
            saves.append({"offset": start, "time_ms": elapsed})
        elif op == fast.Operation.POSTGAME:
            if prefix_end is not None:
                raise ValueError("有终局信息的录像请使用完整核验")
            if chapter or last <= start_ms or elapsed != payload.get("world_time"):
                raise ValueError("无库存读数或终局时钟不一致")
            if start_ms:
                if not resigned.issubset(slots):
                    raise ValueError("续局投降席位不符")
                return {
                    "status": "restored",
                    "start_ms": start_ms,
                    "end_ms": elapsed,
                    "players": players,
                    "resigned_slots": sorted(resigned),
                }
            result = {"duration_ms": elapsed, "players": players}
            if saves:
                result["saves"] = saves
            return result


def parse(path, *, anonymous=False):
    """Read stock observations by verified profile ID, or by slot for anonymised 1v1."""
    return _read(path, anonymous=anonymous, prefix=False)


def inspect_prefix(path):
    """Isolated inventory for recordings ending cleanly between operations.

    A partial file is not a verified match. Its observed_until_ms is not the
    match duration. Keep these records separate from complete-game reports.
    """
    return _read(path, anonymous=False, prefix=True)


def identity(path):
    """Read the internal game GUID and initial clock to audit resumed games.

    Local-only. Equality of GUIDs is a prompt to check the whole roster and
    the commands/clock, never a reason to merge ratings automatically.
    """
    info = {}
    with Path(path).open("rb") as f:
        _header(f, identity=info)
    return info


def inspect_restored(path):
    """Check a resumed segment only. Keep absolute game clocks; omit missing history."""
    return _read(path, anonymous=False, prefix=False, restored=True)


def _read(path, *, anonymous, prefix, restored=False):
    try:
        with Path(path).open("rb") as f:
            end = None
            if prefix:
                end = f.seek(0, 2)
                f.seek(0)
            chapter = {}
            info = {} if restored else None
            level, roster = _header(
                f, anonymous=anonymous, chapter=chapter, identity=info
            )
            if restored and (not info["start_ms"] or chapter):
                raise ValueError("此接口仅支持从存档恢复的单一片段")
            seats = {p["number"]: p["profile"] for p in roster}
            if anonymous and len(seats) != 2:
                raise ValueError("按席位导出仅限单挑校验")
            slots = {
                seat: str(seat if anonymous else pid) for seat, pid in seats.items()
            }
            result = _body(
                f,
                slots,
                chapter,
                prefix_end=end,
                start_ms=info["start_ms"] if restored else 0,
            )
            if restored:
                result.update(info)
                active = {
                    p["team"]
                    for p in roster
                    if p["number"] not in result["resigned_slots"]
                }
                result["winner_ids"] = (
                    sorted(str(p["profile"]) for p in roster if p["team"] in active)
                    if len(active) == 1
                    else None
                )
            if prefix or restored:
                from mgz.reference import get_dataset
                from mgz.util import Version

                from .modern_replay import _civ_name

                dataset = get_dataset(Version.DE, None)[1]
                result["map"] = dataset["maps"].get(str(level))
                for seat in roster:
                    result["players"][str(seat["profile"])].update(
                        team=seat["team"],
                        civ=_civ_name(seat["civ"], dataset["civilizations"]),
                    )
            return result
    except (
        struct.error,
        EOFError,
        RuntimeError,
        zlib.error,
        KeyError,
        IndexError,
        AssertionError,
    ) as exc:
        raise ValueError("录像数据不完整或版本不支持") from exc
