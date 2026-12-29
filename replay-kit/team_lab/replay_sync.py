"""Offline DE SYNC stock observations. No interpolation or cumulative income.

The DE extension is eight records of eleven little-endian uint32s. Field 1
is the bank reading, field 8 is the player number. Read even zero balances,
which mgz.fast.sync omits from its convenience payload. Require clock and
roster agreement at every observation, then reconcile the POSTGAME clock.
"""

import io
import struct
import zlib
from collections import Counter
from pathlib import Path

from .modern_replay import UnsupportedBuild, _header, _string, _take

_ROW = struct.Struct("<11I")
_FRAME_SIZE = 12 + 8 * _ROW.size + 4


def _archived_slots(f, anonymous):
    """Two archived builds with DE player blocks ending in a tagged string.

    SAGE's public 67.2 pair has all player profiles redacted (zero).
    Neither synthesise IDs nor conflate these slots with public profiles.
    """
    from mgz.fast.header import parse_version
    from mgz.util import Version

    f.seek(0)
    (size,) = _take(f, "<I4x")
    if not 8 < size <= 32 * 1024**2:
        raise ValueError("录像头大小异常")
    d = zlib.decompressobj(-15)
    stream = io.BytesIO(d.decompress(f.read(size - 8), 64 * 1024**2))
    if not d.eof or d.unused_data:
        raise ValueError("录像头不完整")
    version, game, save, log = parse_version(stream, f)
    build, ndlc = _take(stream, "<I16xI")
    if (version, game, log) != (Version.DE, "VER 9.4", 5) or (
        (save, build) not in {(68.0, 180059), (67.2, 170934)} or ndlc > 128
    ):
        raise UnsupportedBuild("未核验的 DE 版本")
    stream.read(ndlc * 4)
    (count,) = _take(stream, "<60xI42x")
    slots = {}
    teams, colors = Counter(), set()
    for _ in range(8):
        color, team, custom = _take(stream, "<4xi2xB13xI")
        if custom > 128:
            raise ValueError("文明候选过多")
        stream.read(custom * 4)
        _string(stream)
        stream.read(1)
        for _ in range(3):
            _string(stream)
        human, profile, seat = _take(stream, "<II4xi14x")
        _string(stream)
        if seat == color == -1:
            continue
        if human != 2 or team < 2 or not 0 <= color < 8 or seat in slots:
            raise ValueError("非真人、重复或未知席位")
        if not (
            0 < profile < 0xFFFFFFFF or (anonymous and count == 2 and profile == 0)
        ):
            raise ValueError("缺少可核验账号")
        slots[seat] = profile
        colors.add(color)
        teams[team] += 1
    if (
        count not in (2, 4, 6, 8)
        or len(colors) != count
        or set(slots) != set(range(1, count + 1))
        or sorted(teams.values()) != [count // 2] * 2
    ):
        raise ValueError("席位或分队不完整")
    if len(set(slots.values())) != count and set(slots.values()) != {0}:
        raise ValueError("重复账号")
    return slots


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


def _body(f, slots):
    from mgz import fast

    players = {pid: {"slot": seat, "points": []} for seat, pid in slots.items()}
    fast.meta(f)
    elapsed = last = 0
    while True:
        start = f.tell()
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
        elif op == fast.Operation.SAVE:
            raise ValueError("不支持中途恢复的录像")
        elif op == fast.Operation.POSTGAME:
            if not last or elapsed != payload.get("world_time"):
                raise ValueError("无库存读数或终局时钟不一致")
            return {"duration_ms": elapsed, "players": players}


def parse(path, *, anonymous=False):
    """Read stock observations by verified profile ID, or by slot for anonymised 1v1."""
    try:
        with Path(path).open("rb") as f:
            try:
                _, roster = _header(f)
                seats = {p["number"]: p["profile"] for p in roster}
            except UnsupportedBuild:
                seats = _archived_slots(f, anonymous)
            if anonymous and len(seats) != 2:
                raise ValueError("按席位导出仅限单挑校验")
            slots = {
                seat: str(seat if anonymous else pid) for seat, pid in seats.items()
            }
            return _body(f, slots)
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
