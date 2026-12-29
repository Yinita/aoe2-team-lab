"""Value live armies in SAGE engine snapshots (https://huggingface.co/datasets/Siewart/sage).

The value is the food + wood + stone + gold build cost of the currently owned
military units in this frame, at this player's current prices. It does not
measure past expenditure, hit points, upgrades, kill credit or tactical worth.
Garrisoned units, monks and starting scouts count. A conversion uses the
receiving player's actual master (including synthetic negative master IDs).
No imputation from a previous window, another player or a similarly named unit.
"""

from collections import defaultdict
from itertools import chain
from math import isclose, isfinite

from .events import _ARMY

_WINDOW = "sage:windowId"
# Confirmed military classes in the SAGE KotD4 DE export: archers, infantry,
# cavalry, monks, mounted archers, and scouts. Other units need a known DE ID.
_MILITARY_GROUPS = {0, 6, 12, 18, 36, 47}
# Worker variants and livestock can also be CombatEntity / type 70.
_NON_ARMY_GROUPS = {4, 58}
_NON_ARMY_UNITS = {13, 17, 83, 128, 293}  # fishing and trade, villagers


def _valid(n):
    return type(n) in (int, float) and isfinite(n) and n >= 0


def _price(costs):
    """Only *paid* inventory rows in base resources. Never add the pop slot."""
    total = 0
    for item in costs or ():
        kind, flag, amount = item.get("type"), item.get("flag"), item.get("amount")
        if kind == -1 or (kind == 4 and flag == 0):
            continue
        if kind not in (0, 1, 2, 3) or flag != 1 or not _valid(amount):
            return None
        total += amount
    # An empty/unpriced prototype is not evidence of a free replacement.
    return total if total > 0 else None


def _population(master):
    """Frame-local population charge, so half-pop units need not count as one."""
    charges = [
        r["amount"]
        for r in master.get("attributesHeld") or ()
        if r.get("type") == 11 and r.get("flag") == 2
    ]
    if not charges:
        charges = [
            r["amount"]
            for r in master["buildInventory"] or ()
            if r.get("type") == 4 and r.get("flag") == 0
        ]
    return charges[0] if len(charges) == 1 and _valid(charges[0]) else None


def _inventory(tables):
    masters = tables["masters"]
    cols = [_WINDOW, "id", "playerId", "type", "objectGroup", "buildInventory"]
    if "attributesHeld" in masters.column_names:
        cols.append("attributesHeld")
    index = {}
    batches = masters.select(cols).to_batches(max_chunksize=4096)
    for row in chain.from_iterable(b.to_pylist() for b in batches):
        if not row["playerId"] or row["type"] != 70:
            continue
        key = row[_WINDOW], row["playerId"], row["id"]
        if key in index:
            index[key] = None
        else:
            index[key] = (
                row["objectGroup"],
                _price(row["buildInventory"]),
                _population(row),
            )
    return index


def timeline(tables):
    """Return player -> chronological records. Only validated values are numeric.

    Cross-check the population charge against militaryPop independently of
    resource accounting. It may lag actual deaths in snapshots. Withhold those
    frames too. A validated zero requires both an empty force and zero pop.
    """
    import pyarrow.compute as pc

    times = {}
    for w, ms in zip(
        tables["world"][_WINDOW].to_pylist(),
        tables["world"]["time"].to_pylist(),
        strict=True,
    ):
        if w is None or w in times or not _valid(ms):
            raise ValueError("SAGE 缺少唯一且有效的时间窗口")
        times[w] = ms
    players = {}
    for row in tables["players"].select([_WINDOW, "id", "militaryPop"]).to_pylist():
        w, uid = row[_WINDOW], row["id"]
        if uid == 0:
            continue
        if uid is None or w not in times or (w, uid) in players:
            raise ValueError("SAGE 玩家窗口缺失或重复")
        players[w, uid] = row["militaryPop"]

    masters = _inventory(tables)
    # [recognized units, resource cost, population charge, uncertain units]
    totals = defaultdict(lambda: [0, 0, 0, 0])
    seen = {}
    observed = set()
    cols = [
        _WINDOW,
        "id",
        "masterId",
        "refMasterId",
        "ownerId",
        "sage:ductType",
        "sage:deletionTime",
        "state",
        "hp",
        "type",
        "doppleFlag",
    ]
    entities = tables["entities"].select(cols)
    for batch in entities.to_batches(max_chunksize=65536):
        owned = batch.filter(pc.greater(batch["ownerId"], 0))
        observed.update(
            zip(owned[_WINDOW].to_pylist(), owned["ownerId"].to_pylist(), strict=True)
        )
        for e in owned.filter(pc.equal(owned["type"], 70)).to_pylist():
            if (
                e["doppleFlag"]
                or e["sage:ductType"] in ("Deleted", "Transient")
                or e["sage:deletionTime"] is not None
                or e["state"] in (0, 3, 4, 5, 8)
                or e["hp"] == 0
            ):
                continue
            w, uid, mid = e[_WINDOW], e["ownerId"], e["masterId"]
            frame = (w, uid)
            if frame not in players:
                raise ValueError("SAGE 存活单位无对应玩家窗口")
            obj = (w, e["id"])
            agg = totals[frame]
            if obj in seen:
                # Conflicting ownership, or duplicate live observations.
                totals[seen[obj]][3] += 1
                if seen[obj] != frame:
                    agg[3] += 1
                continue
            seen[obj] = frame
            master = masters.get((w, uid, mid))
            if (
                not master
                or e["doppleFlag"] is not False
                or e["id"] is None
                or not _valid(e["hp"])
                or e["state"] != 2
                or e["sage:ductType"] not in ("Updated", "Created")
            ):
                agg[3] += 1
                continue
            group, price, pop = master
            if group in _NON_ARMY_GROUPS or e["refMasterId"] in _NON_ARMY_UNITS:
                continue
            if (
                group not in _MILITARY_GROUPS
                and mid not in _ARMY
                and e["refMasterId"] not in _ARMY
            ):
                agg[3] += 1
                continue
            agg[0] += 1
            if price is None or pop is None:
                agg[3] += 1
            else:
                agg[1] += price
                agg[2] += pop

    out = defaultdict(list)
    for w, uid in sorted(players, key=lambda key: times[key[0]]):
        count, amount, charge, unknown = totals[w, uid]
        pop = players[w, uid]
        valid = (
            (w, uid) in observed
            and unknown == 0
            and _valid(pop)
            and isclose(charge, pop, abs_tol=1e-4)
        )
        out[uid].append(
            {
                "seconds": int(times[w] // 1000),
                "world_ms": times[w],
                "army_value": round(amount, 3) if valid else None,
                "alive_units": count if valid else None,
                "unpriced": unknown,
            }
        )
    return dict(out)
