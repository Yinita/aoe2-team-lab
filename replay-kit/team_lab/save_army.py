"""Read life, population charges and costs from the *same* validated DE SAVE.

Only reviewed DE builds are accepted. No economy subtraction, historical
queue counts or population-to-resource multipliers. A converted instance can
carry its own stat block. Require that block's price, class, name and id to
match a full master in this save before using it. A mismatch or an unknown
military unit makes that player's value unavailable. No failed estimate is
carried forward to the next save.
"""

import re
import struct
from collections import Counter
from functools import cache

# Player resources + attributes, followed by player-specific unit definitions,
# then active objects and the start of the doppleganger list. Compare with
# mgz.fast.header.parse_player and mgz.header.objects.static.
_RES = b"\x00\x16" + struct.pack("<I", 601) + b"\x21"
_LIST = re.compile(rb"\x0b\x00.\x00\x00\x00\x02\x00\x00", re.DOTALL)
_OBJ = struct.Struct("<BBhhifBBBBiBfff")
_MASTER = b"\x21\x16\x46"
_POP = struct.pack("<hfBhfB", 4, -1, 2, 11, 1, 2)
_PRICE = struct.Struct("<hhbxhhbxhhbx")
_CHECK = struct.Struct("<3h3h3b4x")
_RESOURCES = ("food", "wood", "stone", "gold")
# Only classes corroborated by SAGE and known DE records. Explicit unit
# exceptions cover siege; civilians must also reconcile against #37.
_MILITARY = {0, 6, 12, 18, 36, 47}
_LIVESTOCK = {594, 1060, 1243, 1963, 2590}


def _check(ok):
    if not ok:
        raise ValueError("unvalidated DE SAVE entity or master")


def _price(fields):
    costs = [0, 0, 0, 0]
    _check(fields[6:] == (4, 1, 0) or fields[6:] == (-1, 0, 0))
    for offset in (0, 3):
        kind, value, flag = fields[offset : offset + 3]
        if (kind, value, flag) == (-1, 0, 0):
            continue
        _check(0 <= kind < 4 and 0 <= value < 2000 and flag == 1)
        costs[kind] += value
    _check(sum(costs) > 0)
    return tuple(costs)


def _master(block, uid):
    """Compare the two representations of a trainable unit's price.

    In these saves the 3 inventory rows are repeated near the end of each
    combat master as separate amount, resource and paid-flag vectors. The
    variable part between copies includes a count and 9 bytes per producer.
    """
    key = _MASTER + struct.pack("<h", uid)
    ptr = block.find(key)
    _check(ptr >= 0 and block.find(key, ptr + 1) < 0)
    start = ptr + 2
    end = block.find(b"\x21\x16", start)
    _check(
        260 < end - start < 10000
        and block[start + 127 : start + 131] == b"\xff\x00\x60\x0a"
    )
    group = struct.unpack_from("<h", block, start + 9)[0]
    n = struct.unpack_from("<H", block, start + 131)[0]
    _check(0 < n < 128)
    label = bytes(block[start + 133 : start + 133 + n])
    _check(re.fullmatch(rb"[\w .()'/-]+", label))
    if group == 58 and uid == 1060 and label == b"GOAT":
        return group, label, ()
    _check(block[start + 30 : start + 44] == _POP)
    check = _CHECK.unpack_from(block, end - _CHECK.size)
    expected = tuple(check[i] for i in (3, 0, 6, 4, 1, 7, 5, 2, 8))
    price = _price(expected)
    valid = 0
    for k in range(1, 9):
        pos = end - 126 - 9 * k
        if (
            struct.unpack_from("<H", block, pos + 18)[0] == k
            and _PRICE.unpack_from(block, pos) == expected
        ):
            valid += 1
    _check(valid == 1)
    return group, label, price


# Older DE saves store no duplicated cost vector. Constrain the spawn
# building by unit family, check the explicit population charge, compare
# upgraded unit prices with the current tech-level master, and reject
# ambiguous inventory offsets. The two layouts differ by DE revision.
_SOURCES = {
    4: {109, -1},
    21: {45},
    0: {82, 87},
    6: {12, 82},
    12: {101, 82},
    13: {49},
    18: {104},
    22: {45},
    23: {82},
    36: {82, 87},
    44: {87},
    47: {101},
    55: {49},
}


@cache
def _labels():
    from mgz.reference import get_dataset
    from mgz.util import Version

    return get_dataset(Version.DE, None)[1]["objects"]


def _earlier(block, uid, build):
    early = build == 133431

    def lookup(t):
        key = _MASTER + struct.pack("<h", t)
        start = block.find(key) + 2
        _check(start > 1 and block.find(key, start) < 0)
        end = block.find(b"\x21\x16", start)
        _check(250 < end - start < 10000)
        keyid, current, base, _, group = struct.unpack_from("<5h", block, start + 1)
        _check(keyid == t and current > 0 and base > 0)
        if group == 58 and uid in _LIVESTOCK:
            if uid == 1963:
                _check(block[start + 129 : start + 139] == b"\x60\x0a\x06\x00LLAMAB")
            return current, group, ()
        _check(
            block[start + (34 if early else 30) : start + (48 if early else 44)] == _POP
        )
        options = []
        for count in [1] if early else range(1, 9):
            pos = end - (89 if early else 107 + count * 9)
            if not early and struct.unpack_from("<h", block, pos + 18)[0] != count:
                continue
            duration = struct.unpack_from("<h", block, pos + (18 if early else 20))[0]
            producer = struct.unpack_from("<h", block, pos + (26 if early else 22))[0]
            if producer not in _SOURCES.get(group, ()) or not 0 < duration < 500:
                continue
            try:
                options.append(_price(_PRICE.unpack_from(block, pos)))
            except ValueError:
                continue
        _check(len(options) == 1)
        return current, group, options[0]

    current, group, price = lookup(uid)
    if current != uid:
        # Scout cavalry retains its scout group after the light cavalry
        # upgrade, while the dedicated upgraded template is regular cavalry.
        actual_group = 12 if (uid, current, group) == (448, 546, 47) else group
        _check(lookup(current) == (current, actual_group, price))
    if group == 58 and uid == 1963:
        return group, b"LLAMAB", ()
    name = _labels().get(str(current))
    _check(name and name.isascii())
    return group, name.encode("ascii"), price


def _override(obj, uid, group, masters):
    """Validate an instance-specific prototype. Never fall back to catalogue prices."""
    _check(obj[80:83] == struct.pack("<Bh", 70, uid))
    _check(struct.unpack_from("<h", obj, 91)[0] == group)
    _check(obj[217:231] == _POP and obj[261:263] == b"\x60\x0a")
    n = struct.unpack_from("<H", obj, 263)[0]
    _check(0 < n < 128)
    label = bytes(obj[265 : 265 + n])
    costs = []
    for m in re.finditer(b"\x04\x00\x01\x00\x00\x00", obj[300:]):
        offset = 300 + m.start() - 12
        if offset + 20 > len(obj) or struct.unpack_from("<H", obj, offset + 18)[
            0
        ] not in range(1, 9):
            continue
        try:
            price = _price(_PRICE.unpack_from(obj, offset))
        except ValueError:
            continue
        if (group, label, price) in masters:
            costs.append(price)
    _check(len(costs) == 1)
    return group, label, costs[0]


def _entities(state, seat, start, end, build=185872):
    # Match active, living type-70 objects, including garrisoned units.
    # Require real ids, this owner, positive hp, no doppelganger, and
    # ordinary map coordinates. Keep dead, transient and shadow copies out.
    pattern = re.compile(
        bytes((70, seat)) + rb".{12}[\x01\x02][\x00\x01]\x00[\x00\x01]", re.DOTALL
    )
    army = []
    for m in pattern.finditer(state, start, end):
        off = m.start()
        _, _, uid, _, garrison, hp, status, _, _, _, oid, _, x, y, z = _OBJ.unpack_from(
            state, off
        )
        if not (
            0 < oid < 2**30
            and -1 <= garrison < 2**30
            and 0 < hp < 100000
            and -1 <= x < 512
            and -1 <= y < 512
            and -256 <= z < 256
        ):
            continue
        _check(uid > 0 and status == 2)
        # The actor can contain a list of cooperating entity ids, notably
        # for groups of builders. DE 63 predates two additional flags.
        relative = 74 if build == 133431 else 76
        n = struct.unpack_from("<I", state, off + relative - 12)[0]
        _check(n <= 256)
        marker = off + relative + n * 4
        variant = state[marker : marker + 4]
        _check(variant in (b"\x01\0\0\0", b"\x01\0\x01\x01", b"\x01\0\0\x01"))
        if variant == b"\x01\x00\x00\x01":
            _check(build == 133431 and uid == 212)
        override = variant[2]
        if override and uid not in _LIVESTOCK:
            _check(n == 0 and build in (185872, 188329))
        army.append((oid, uid, state[off : min(end, off + 1024)] if override else None))
    _check(army)
    return army


def _measure(actors, seat, stats, master, owners):
    _check(stats.get("population_reconciled"))
    counts = Counter()
    eco = military = 0
    for oid, uid, custom in actors:
        _check(owners[oid] == 1)
        group, name, price = master(seat, uid)
        if group == 58:
            continue
        if group == 4 or uid in (13, 17, 128):
            eco += 1
            continue
        _check(
            group in _MILITARY
            or (group, uid)
            in {
                (55, 279),
                (13, 1904),
                (13, 36),
                (13, 280),
                (44, 5),
                (22, 539),
                (23, 1126),
            }
        )
        if custom:
            group, name, price = _override(custom, uid, group, master(None, uid))
        military += 1
        counts[uid, name.decode("ascii"), price, bool(custom)] += 1
    _check(
        military == stats["military_population"]
        and eco == stats["civilian_population"]
        and eco + military == stats["population"]
    )
    units = []
    for (uid, name, price, override), count in sorted(counts.items()):
        units.append(
            dict(
                id=uid,
                name=name,
                count=count,
                cost=sum(price),
                override=override,
                **dict(zip(_RESOURCES, price, strict=True)),
            )
        )
    return units


def attach(state, players):
    """Add per-seat composition and total to validated save_snapshot player rows."""
    for s in players.values():
        s.update(army_checked=False, army_value=None, army_units=[])
    if len(state) < 20:
        return
    build = struct.unpack_from("<I", state, 16)[0]
    if build not in (133431, 179158, 180059, 185872, 188329):
        return
    edges = [m.end() for m in re.finditer(re.escape(_RES), state)] + [len(state)]
    byslot = {s["slot"]: s for s in players.values()}
    if len(edges) != len(players) + 2 or set(byslot) != set(range(1, len(players) + 1)):
        return
    blocks = {}
    actors = {}
    owners = Counter()
    for seat in byslot:
        start = edges[seat] + 601 * 8
        positions = [m.end() for m in _LIST.finditer(state, start, edges[seat + 1])]
        if len(positions) != 2:
            continue
        blocks[seat] = state[start : positions[0]]
        try:
            actors[seat] = _entities(state, seat, *positions, build=build)
        except (ValueError, struct.error):
            continue
        owners.update(oid for oid, _, _ in actors[seat])

    @cache
    def master(seat, uid):
        if seat is not None:
            if build in (133431, 179158, 180059):
                return _earlier(blocks[seat], uid, build)
            return _master(blocks[seat], uid)
        known = set()
        for block in blocks.values():
            try:
                known.add(_master(block, uid))
            except (ValueError, struct.error):
                continue
        return known

    for seat, objects in actors.items():
        stats = byslot[seat]
        try:
            units = _measure(objects, seat, stats, master, owners)
        except (ValueError, struct.error):
            continue
        stats.update(
            army_checked=True,
            army_units=units,
            army_value=sum(u["count"] * u["cost"] for u in units),
        )
