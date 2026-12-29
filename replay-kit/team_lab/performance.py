"""Command decoder. Does not compute end-state statistics."""

import math
from collections import Counter, defaultdict
from pathlib import Path

from .events import metrics

AGES = ("feudal", "castle", "imperial")


def _id(value):
    return str(value) if str(value).isdigit() and 0 < int(value) < 4294967295 else None


def _apm(value):
    if isinstance(value, (int, float)) and math.isfinite(value) and value >= 0:
        return round(value, 1)
    return None


def _times(ages, duration_ms):
    times = {}
    for key in AGES:
        value = ages.get(key)
        valid = isinstance(value, (float, int)) and 0 < value <= duration_ms
        times[key] = int(value / 1000) if valid else None
    return times


def _four_each(players):
    teams = Counter(p["team"] for p in players)
    return None not in teams and sorted(teams.values()) == [4, 4]


def _replay_ages(events, duration_ms):
    """Use completed age announcements only, in feasible game-clock order."""
    from mgz.common.chat import Chat

    candidates = defaultdict(lambda: defaultdict(list))
    for event in events:
        if event.get("type") != Chat.AGE or event.get("origination", "game") != "game":
            continue
        slot = event.get("player_number")
        age = getattr(event.get("age"), "name", "").removesuffix("_AGE").lower()
        stamp = event.get("timestamp")
        if (
            age not in AGES
            or not isinstance(stamp, (float, int))
            or not 0 < stamp <= duration_ms
        ):
            continue
        # mgz checks localized age phrases anywhere in a message. DE system
        # announcements identify the advancing slot at the start of the text.
        message = event.get("message")
        if message is not None and (
            not isinstance(message, str)
            or not message.startswith(f"<player_id,{slot},")
        ):
            continue
        candidates[slot][age].append(stamp)

    ages = defaultdict(dict)
    for slot, by_age in candidates.items():
        last = 0
        for age in AGES:
            stamp = min((t for t in by_age[age] if t > last), default=None)
            if stamp is not None:
                ages[slot][age] = last = stamp
    return ages


def _replay_tributes(actions, slots):
    """Sum transferred principal on both sides, excluding the sender's fee.

    FullSummary already parsed the stream. New DE packets store four amounts
    followed by four separate fee rates, which mgz skips. Keep missing or
    unsupported streams distinct from a known player with no transfers.
    """
    if not actions:
        return {}
    totals = {slot: [0, 0] for slot in slots}
    for entry in actions:
        # _actions is private to mgz. Unknown layouts must not break the
        # rest of the report or turn unavailable measurements into zeroes.
        if not isinstance(entry, (tuple, list)) or len(entry) < 3:
            return {}
        kind, payload = entry[1], entry[2]
        name = getattr(kind, "name", kind)
        if isinstance(name, str):
            name = name.removeprefix("Action.")
        else:
            return {}
        if name not in ("DE_TRIBUTE", "TRIBUTE"):
            continue
        if not isinstance(payload, dict):
            return {}
        source = payload.get("player_id")
        target = payload.get("target_player_id", payload.get("player_id_to"))
        if isinstance(target, bytes):
            target = target[0] if len(target) == 1 else None
        if name == "DE_TRIBUTE":
            amounts = [payload.get(key) for key in ("wood", "food", "gold", "stone")]
        else:
            amounts = [payload.get("amount")]
        if not all(
            isinstance(v, (float, int)) and math.isfinite(v) and v >= 0 for v in amounts
        ):
            return {}
        amount = sum(amounts)
        # DE emits zero-value records for unselected recipients, too.
        if not amount:
            continue
        if not isinstance(source, int) or not isinstance(target, int):
            return {}
        if source not in totals or target not in totals or source == target:
            return {}
        totals[source][0] += amount
        totals[target][1] += amount
    return totals


def _replay_queues(actions, slots, duration):
    """Adapt DE commands to the same time window and unit list as Insights."""
    queued, resigns = [], defaultdict(list)
    for op in actions or ():
        if not isinstance(op, (list, tuple)) or len(op) < 3:
            continue
        ms, kind, data = op[:3]
        name = getattr(kind, "name", kind)
        if not isinstance(data, dict) or type(ms) is not int or ms < 0:
            continue
        player = data.get("player_id")
        if name == "DE_QUEUE":
            queued.append(
                {
                    "player": player,
                    "unit_type": data.get("unit_id"),
                    "amount": data.get("amount"),
                    "time": ms / 1000,
                }
            )
        elif name == "RESIGN":
            resigns[str(ms)].append({"type": "resign", "player": player})
    values = metrics(
        {
            "player": {str(slot): {} for slot in slots},
            "duration": duration,
            "units": {"queued_units": queued},
            "replay": {"actions": resigns},
        }
    )
    return {
        int(slot): {k: row[k] for k in ("first_army", "army20", "vill20", "main_army")}
        for slot, row in values.items()
    }


def parse_replay(path, *, allow_smaller=False, allow_duel=False):
    from .modern_replay import UnsupportedBuild, parse

    try:
        report = parse(path)
    except UnsupportedBuild:
        return _legacy_replay(path, allow_smaller=allow_smaller, allow_duel=allow_duel)
    n = len(report["players"])
    if n == 8 or (allow_smaller and n in (4, 6)) or (allow_duel and n == 2):
        return report
    raise ValueError("该对局人数不在所选范围内")


def _legacy_replay(path, *, allow_smaller=False, allow_duel=False):
    """Read a local DE team replay, omitting uncertain results.


    Only the FullSummary API exposes age-completion announcements. A command
    to research an age can be delayed, cancelled or modified by a civ bonus.
    No chat text or other private replay metadata is returned.
    """
    from mgz.reference import get_dataset
    from mgz.summary.full import FullSummary
    from mgz.util import Version

    with Path(path).open("rb") as handle:
        summary = FullSummary(handle)
        raw = summary.get_players()
        duration = summary.get_duration()
        ages = _replay_ages(summary.get_chat(), duration)
        tributes = _replay_tributes(
            getattr(summary, "_actions", None), [p["number"] for p in raw]
        )
        queues = _replay_queues(
            getattr(summary, "_actions", None), [p["number"] for p in raw], duration
        )
        level = summary.get_map().get("name")
        completed = summary.get_completed()

    civs = get_dataset(Version.DE, None)[1]["civilizations"]
    players = []
    for p in raw:
        if not p.get("human") or p.get("team_id") is None:
            raise ValueError("需要两队人数相同的真人团战录像")
        sent, received = tributes.get(p["number"], (None, None))
        players.append(
            dict(
                id=_id(p.get("user_id")),
                insights_id=None,
                name=p.get("name"),
                team=p["team_id"] + 1,
                won=p.get("winner"),
                civ=civs.get(str(p.get("civilization")), {}).get("name"),
                eapm=_apm(p.get("eapm")),
                eco_apm=None,
                military_apm=None,
                tribute_sent=sent,
                tribute_received=received,
                **queues[p["number"]],
                **_times(ages[p["number"]], duration),
            )
        )
    sizes = sorted(Counter(p["team"] for p in players).values())
    if (
        not _four_each(players)
        and not (allow_smaller and sizes in ([2, 2], [3, 3]))
        and not (allow_duel and sizes == [1, 1])
    ):
        raise ValueError("需要两队人数相同的真人团战录像")
    results = {p["team"]: p["won"] for p in players}
    if (
        not completed
        or set(results.values()) != {True, False}
        or any(results[p["team"]] != p["won"] for p in players)
    ):
        for p in players:
            p["won"] = None
    return {
        "map": level,
        "source": "本地录像",
        "duration": int(duration / 1000),
        "players": players,
    }
