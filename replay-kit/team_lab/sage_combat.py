"""Count attributable enemy unit deaths in CaptureAge-derived SAGE tables.

For a SAGE death, the object is the casualty and the subject is the attacker.
Corroborate both IDs against entity snapshots and both owners against teams.
A deleted entity alone never constitutes a death (projectiles, buildings,
corpses and sheep can all disappear). Counts are restricted to recognised
military and economic units. They are not a copy of the in-game scoreboard.
"""

from bisect import bisect_left
from collections import defaultdict

from .events import _ARMY

# SAGE refMasterId normalises villagers working in different professions.
_ECO = {13, 17, 83, 128, 293, 2356}
_MONKS = {286, 922, 1025, 1327}
_ANIMALS = {65, 305, 333, 594, 812, 833, 1060, 1142, 1243, 1245}
_ANIMAL_CLASSES = {9, 10, 29, 58}
_MILITARY_CLASSES = {0, 6, 12, 18, 36, 43, 47}
_WIN = "sage:windowId"
_DEATH = (
    "worldTime",
    "objectEntity",
    "subjectEntity",
    "objectPlayerId",
    "subjectPlayerId",
)
_ENTITY = (
    _WIN,
    "id",
    "ownerId",
    "type",
    "masterId",
    "refMasterId",
    "hp",
    "doppleFlag",
    "sage:creationTime",
    "sage:deletionTime",
)
_COUNTS = tuple(
    prefix + key
    for prefix in (
        "",
        "military_",
        "eco_",
        "unclassified_",
        "unresolved_",
        "end_confirmed_",
    )
    for key in ("kills", "losses")
)


def unit_role(ref_master_id, object_group):
    """Classify type 70 units by reference ID/class. Unknowns are not military."""
    if ref_master_id in _ANIMALS or object_group in _ANIMAL_CLASSES:
        return None
    if ref_master_id in _ECO or object_group in {2, 4, 19, 21}:
        return "eco"
    if (
        ref_master_id in _ARMY
        or ref_master_id in _MONKS
        or object_group in _MILITARY_CLASSES
    ):
        return "military"
    return None


def _teams(players):
    ids = set(players["id"].to_pylist()) - {0, None}
    if "resolvedTeamId" not in players.column_names:
        # KotD4 has no team column and is exclusively 1v1.
        return ids, {i: i for i in ids} if len(ids) == 2 else {}
    pairs = defaultdict(set)
    for slot, team in zip(
        players["id"].to_pylist(), players["resolvedTeamId"].to_pylist()
    ):
        if slot in ids and team is not None:
            pairs[slot].add(team)
    if any(len(pairs[i]) != 1 for i in ids):
        return ids, {}
    teams = {i: next(iter(pairs[i])) for i in ids}
    if len(set(teams.values())) != 2 or min(teams.values()) < 0:
        return ids, {}
    return ids, teams


def _evidence(tables, ids, conversions):
    """Only materialise columns and entity IDs that a death event references."""
    import pyarrow as pa
    import pyarrow.compute as pc

    world = tables["world"]
    clock = dict(zip(world[_WIN].to_pylist(), world["time"].to_pylist()))
    if (
        len(clock) != len(world)
        or None in clock.values()
        or len(set(clock.values())) != len(clock)
    ):
        return None
    times = sorted(clock.values())
    entities = tables["entities"].select(_ENTITY)
    mask = pc.is_in(
        entities["id"], value_set=pa.array(sorted(ids), type=entities["id"].type)
    )
    rows = defaultdict(dict)
    masters = set()
    for e in entities.filter(mask).to_pylist():
        if e["doppleFlag"] is not False or e[_WIN] not in clock:
            continue
        master = (e[_WIN], e["ownerId"], e["masterId"])
        masters.add(master)
        history = rows[e["id"]]
        t = clock[e[_WIN]]
        # Ambiguous repeated entity IDs within one sample cannot be matched.
        history[t] = e if t not in history else None
    groups = {}
    protos = tables["masters"].select([_WIN, "playerId", "id", "objectGroup"])
    for w, p, m, g in zip(*(col.to_pylist() for col in protos.columns)):
        key = (w, p, m)
        if key in masters:
            groups[key] = g if groups.get(key, g) == g else None

    def lookup(uid, player, stamp, final_damage=False):
        if not times or stamp is None or stamp < 0 or stamp > times[-1]:
            return None
        # Death animation cleanup may be deferred past a time boundary.
        i = bisect_left(times, stamp)
        history = rows.get(uid, {})
        for t in times[i : i + 2]:
            if t not in history:
                continue
            e = history[t]
            if e is None:
                return None
            # An archer can kill for A, be converted, and appear as B at the
            # end of the minute. Accept a change only with a complete chain.
            owner = player
            for at, old, new in conversions.get(uid, ()):
                if stamp < at <= t:
                    if old != owner:
                        return None
                    owner = new
            if e["ownerId"] != owner:
                return None
            created, deleted = e["sage:creationTime"], e["sage:deletionTime"]
            if (created is not None and created > stamp) or (
                deleted is not None and deleted < stamp
            ):
                return None
            if t != times[i] and (created is None or deleted is None):
                return None
            return e, groups.get((e[_WIN], owner, e["masterId"])), False
        # At the final tick, a death can precede the deletion snapshot.
        # Require an exact paired damage event and the same live unit at
        # the immediately preceding tick. Never infer a death from a gap.
        if final_damage and i == len(times) - 1 and i > 0:
            e = history.get(times[i - 1])
            if (
                e
                and e["ownerId"] == player
                and e["hp"] is not None
                and e["hp"] > 0
                and e["sage:deletionTime"] is None
                and not any(
                    times[i - 1] < at <= stamp for at, _, _ in conversions.get(uid, ())
                )
            ):
                return e, groups.get((e[_WIN], player, e["masterId"])), True
        return None

    return lookup


def _launched_by(entities, attacker, player, stamp, lookup):
    """Confirm ownership at launch when a projectile outlives its shooter."""
    import pyarrow.compute as pc

    if "firedFromId" not in entities.column_names:
        return None
    shots = entities.select(
        ["type", "ownerId", "doppleFlag", "sage:creationTime", "sage:deletionTime"]
    )
    for m in shots.filter(pc.equal(entities["firedFromId"], attacker)).to_pylist():
        start, end = m["sage:creationTime"], m["sage:deletionTime"]
        if (
            m["type"] == 60
            and m["ownerId"] == player
            and m["doppleFlag"] is False
            and start is not None
            and end is not None
            and start <= stamp <= end
        ):
            source = lookup(attacker, player, start)
            if source:
                return source
    return None


def summarize(tables):
    """Return per-slot verified counts, or None-valued counts without evidence.

    Counts of unclassified units and unresolved observations are diagnostics,
    excluded from kills/losses. combat_complete means all *observed* relevant
    death events were attributed, not that the original event stream is complete.
    """
    import pyarrow.compute as pc

    slots, teams = _teams(tables["players"])
    result = {
        i: {**dict.fromkeys(_COUNTS), "combat_complete": False} for i in sorted(slots)
    }
    events = tables.get("events")
    if (
        not teams
        or events is None
        or not len(events)
        or not {"sage:modelType", *_DEATH} <= set(events.column_names)
    ):
        return result
    deaths = events.select(_DEATH).filter(pc.equal(events["sage:modelType"], "death"))
    if not len(deaths):
        # No positive evidence the exporter even provided death events.
        return result
    for key, cols in (
        ("world", {_WIN, "time"}),
        ("entities", set(_ENTITY)),
        ("masters", {_WIN, "playerId", "id", "objectGroup"}),
    ):
        if (
            key not in tables
            or not len(tables[key])
            or not cols <= set(tables[key].column_names)
        ):
            return result

    by_target = defaultdict(set)
    actors = set()
    incomplete = False
    for stamp, victim, attacker, dead, killer in zip(
        *(col.to_pylist() for col in deaths.columns)
    ):
        if dead == 0 or killer == 0:
            continue
        if dead not in slots or killer not in slots:
            incomplete = True
            continue
        if teams[dead] == teams[killer]:
            continue
        by_target[victim].add((stamp, attacker, dead, killer))
        if attacker is not None:
            actors.add(attacker)

    relevant = events.select(_DEATH)
    conversions = defaultdict(list)
    changes = relevant.filter(pc.equal(events["sage:modelType"], "monkConversion"))
    for ts, uid, _, old, new in zip(*(col.to_pylist() for col in changes.columns)):
        if ts is not None and old in slots and new in slots:
            conversions[uid].append((ts, old, new))
    for changes_for_unit in conversions.values():
        changes_for_unit.sort()
    hits = relevant.filter(pc.equal(events["sage:modelType"], "damage"))
    paired = {
        (stamp, victim, attacker, dead, killer)
        for stamp, victim, attacker, dead, killer in zip(
            *(c.to_pylist() for c in hits.columns)
        )
        if (stamp, attacker, dead, killer) in by_target.get(victim, ())
    }
    ending = {v: (s, p) for s, v, _, p, _ in paired if len(by_target[v]) == 1}
    lookup = _evidence(tables, actors.union(set(by_target) - {None}), conversions)
    if lookup is None:
        return result
    for player in result.values():
        player.update(dict.fromkeys(_COUNTS, 0))
    for victim, records in by_target.items():
        if len(records) != 1 or victim is None:
            # A unit can die only once. Never break a tie between claimants.
            for idx, field in ((2, "losses"), (3, "kills")):
                for slot in {r[idx] for r in records}:
                    result[slot]["unresolved_" + field] += 1
            continue
        stamp, attacker, dead, killer = next(iter(records))
        hit = (stamp, victim, attacker, dead, killer) in paired
        target = lookup(victim, dead, stamp, hit)
        fatal, owner = ending.get(attacker, (None, None))
        # A shooter can also die before the final sample is taken.
        last_shot = (
            hit
            and owner == killer
            and fatal is not None
            and stamp is not None
            and fatal >= stamp
        )
        source = lookup(attacker, killer, stamp, last_shot)
        if source is None and hit and attacker is not None and stamp is not None:
            source = _launched_by(tables["entities"], attacker, killer, stamp, lookup)
        role = "unresolved"
        if target:
            unit, group, deferred = target
            ref = unit["refMasterId"]
            if unit["type"] != 70 or group in _ANIMAL_CLASSES or ref in _ANIMALS:
                continue
            if (
                (deferred or unit["hp"] == 0)
                and source
                and attacker != victim
                and source[0]["type"] in (60, 70, 80)
                and source[1] not in _ANIMAL_CLASSES
                and source[0]["refMasterId"] not in _ANIMALS
            ):
                role = unit_role(ref, group) or "unclassified"
        for slot, field in ((killer, "kills"), (dead, "losses")):
            result[slot][role + "_" + field] += 1
            if role in ("military", "eco"):
                result[slot][field] += 1
                if target[2] or source[2]:
                    result[slot]["end_confirmed_" + field] += 1
    for player in result.values():
        player["combat_complete"] = not incomplete and not any(
            n
            for k, n in player.items()
            if k.startswith(("unclassified_", "unresolved_"))
        )
    return result
