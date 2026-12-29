"""Per-slot observations from an AoE2 Insights analysis JSON document.

Unit counts measure orders. Queue cancellation, actual spawns, deaths, kills,
stockpiles and collection totals cannot be recovered from this event stream.
"""

from collections import Counter
from math import isfinite

_WINDOW = 20 * 60
_VILLAGERS = {83, 293}

# DE unit IDs. Keep display names local and never pass through arbitrary replay
# labels. Include monks, siege weapons and warships. Ignore unknown IDs, civilian
# boats, trade units, transports and siege towers.
_ARMY = {
    4: "Archer",
    5: "Hand Cannoneer",
    6: "Elite Skirmisher",
    7: "Skirmisher",
    8: "Longbowman",
    11: "Mangudai",
    21: "War Galley",
    24: "Crossbowman",
    25: "Teutonic Knight",
    35: "Battering Ram",
    36: "Bombard Cannon",
    37: "Light Cavalry",
    38: "Knight",
    39: "Cavalry Archer",
    40: "Cataphract",
    41: "Huskarl",
    46: "Janissary",
    73: "Chu Ko Nu",
    74: "Militia",
    75: "Man-at-Arms",
    77: "Long Swordsman",
    93: "Spearman",
    125: "Monk",
    185: "Slinger",
    207: "Imperial Camel Rider",
    232: "Woad Raider",
    239: "War Elephant",
    250: "Longboat",
    279: "Scorpion",
    280: "Mangonel",
    281: "Throwing Axeman",
    282: "Mameluke",
    283: "Cavalier",
    291: "Samurai",
    329: "Camel Rider",
    330: "Heavy Camel Rider",
    331: "Trebuchet (Packed)",
    358: "Pikeman",
    359: "Halberdier",
    420: "Cannon Galleon",
    422: "Capped Ram",
    440: "Petard",
    441: "Hussar",
    442: "Galleon",
    448: "Scout Cavalry",
    473: "Two-Handed Swordsman",
    474: "Heavy Cavalry Archer",
    492: "Arbalester",
    527: "Demolition Ship",
    528: "Heavy Demolition Ship",
    529: "Fire Ship",
    539: "Galley",
    542: "Heavy Scorpion",
    548: "Siege Ram",
    550: "Onager",
    567: "Champion",
    569: "Paladin",
    588: "Siege Onager",
    692: "Berserk",
    725: "Jaguar Warrior",
    751: "Eagle Scout",
    752: "Elite Eagle Warrior",
    753: "Eagle Warrior",
    755: "Tarkan",
    759: "Huskarl",
    763: "Plumed Archer",
    771: "Conquistador",
    775: "Missionary",
    827: "War Wagon",
    831: "Turtle Ship",
    866: "Genoese Crossbowman",
    869: "Magyar Huszar",
    873: "Elephant Archer",
    876: "Boyar",
    879: "Kamayuk",
    882: "Condottiero",
    886: "Tarkan",
    1001: "Organ Gun",
    1004: "Caravel",
    1007: "Camel Archer",
    1013: "Gbeto",
    1016: "Shotel Warrior",
    1103: "Fire Galley",
    1104: "Demolition Raft",
    1120: "Ballista Elephant",
    1123: "Karambit Warrior",
    1126: "Arambai",
    1129: "Rattan Archer",
    1132: "Battle Elephant",
    1134: "Elite Battle Elephant",
    1155: "Imperial Skirmisher",
    1225: "Konnik",
    1228: "Keshik",
    1231: "Kipchak",
    1234: "Leitis",
    1254: "Konnik",
    1258: "Battering Ram",
    1263: "Flaming Camel",
    1370: "Steppe Lancer",
    1570: "Xolotl Warrior",
    1655: "Coustillier",
    1658: "Serjeant",
    1699: "Flemish Militia",
    1701: "Obuch",
    1704: "Hussite Wagon",
    1707: "Winged Hussar",
    1735: "Urumi Swordsman",
    1741: "Chakram Thrower",
    1744: "Armored Elephant",
    1747: "Ghulam",
    1751: "Shrivamsha Rider",
    1755: "Camel Scout",
    1759: "Ratha (Ranged)",
    1790: "Centurion",
    1795: "Dromon",
    1800: "Composite Bowman",
    1803: "Monaspa",
    1811: "Warrior Priest",
    1901: "Fire Lancer",
    1904: "Rocket Cart",
    1908: "Iron Pagoda",
    1911: "Grenadier",
    1920: "Liao Dao",
    1923: "Mounted Trebuchet",
    1942: "Traction Trebuchet",
    1944: "Hei Guang Cavalry",
    1949: "Tiger Cavalry",
    1954: "Cao Cao",
    1959: "White Feather Guard",
    1966: "Liu Bei",
    1968: "Fire Archer",
    1974: "Jian Swordsman",
    1978: "Sun Jian",
    2550: "Champi Scout",
    2562: "Guecha Warrior",
    2566: "Kona",
    2569: "Bolas Rider",
    2579: "Blackwood Archer",
    2586: "Temple Guard",
    2626: "Hulk",
}


def _dict(value, *keys):
    """Read an optional nested object without treating missing metrics as zero."""
    for key in keys:
        if not isinstance(value, dict):
            return {}
        value = value.get(key)
    return value if isinstance(value, dict) else {}


def _number(value):
    if type(value) in (int, float) and value >= 0 and isfinite(value):
        return value
    return None


def _ends(data, slots):
    """Per-player observation limits, in game milliseconds."""
    replay = _dict(data, "replay")
    duration = _number(data.get("duration")) or _number(replay.get("duration"))
    ends = dict.fromkeys(slots, duration)
    for stamp, actions in _dict(replay, "actions").items():
        if not str(stamp).isdecimal() or not isinstance(actions, list):
            continue
        for event in actions:
            if _dict(event).get("type") == "resign":
                slot = str(event.get("player"))
                if slot in ends and ends[slot] is not None:
                    ends[slot] = min(ends[slot], int(stamp))
    return ends


def _ages(times, end):
    previous = 0
    result = {}
    for age in ("feudal", "castle", "imperial"):
        ms = _number(times.get(age))
        if ms and (end is None or ms <= end) and ms // 1000 > previous:
            previous = int(ms // 1000)
            result[age] = previous
        else:
            result[age] = None
    return result


def metrics(data):
    """Return scalar metrics by string player slot. Clock values are whole seconds.

    The opening covers [0, 1200) game seconds. A missing queue or a shorter
    observation yields None for all three opening fields. first_army scans
    the entire observed game. Ties for main_army use the English unit name.
    Market gold records trades only. eAPM values are the source's summaries.
    """
    data = _dict(data)
    slots = [str(k) for k in _dict(data, "player")]
    ends = _ends(data, slots)
    counts = {s: Counter() for s in slots}
    villagers = Counter()
    first = {}
    observed = set()
    orders = _dict(data, "units").get("queued_units")
    for order in orders if isinstance(orders, list) else ():
        order = _dict(order)
        slot = str(order.get("player"))
        sec = _number(order.get("time"))  # Unlike uptimes, queue times use seconds.
        unit, amount = order.get("unit_type"), order.get("amount")
        if (
            slot not in ends
            or sec is None
            or type(unit) is not int
            or type(amount) is not int
            or amount <= 0
        ):
            continue
        if ends[slot] is not None and sec > ends[slot] / 1000:
            continue
        observed.add(slot)
        if unit in _ARMY:
            first[slot] = min(first.get(slot, sec), sec)
            if sec < _WINDOW:
                counts[slot][_ARMY[unit]] += amount
        elif unit in _VILLAGERS and sec < _WINDOW:
            villagers[slot] += amount

    apm = _dict(data, "advanced_apm", "player_apm_aggregations")
    result = {}
    for slot, end in ends.items():
        mean = _dict(apm, "mean", slot)
        gold = _dict(data, "market", slot, "gold")
        full = slot in observed and end is not None and end >= _WINDOW * 1000
        units = counts[slot]
        result[slot] = {
            **_ages(_dict(data, "uptimes", slot), end),
            "eapm": _number(_dict(apm, "total_mean").get(slot)),
            "eco_apm": _number(mean.get("eco")),
            "military_apm": _number(mean.get("military")),
            "gold_received": _number(gold.get("received")),
            "gold_spent": _number(gold.get("spent")),
            "vill20": villagers[slot] if full else None,
            "army20": sum(units.values()) if full else None,
            "first_army": int(first[slot]) if slot in first else None,
            "main_army": min(units, key=lambda name: (-units[name], name))
            if full and units
            else None,
        }
    return result
