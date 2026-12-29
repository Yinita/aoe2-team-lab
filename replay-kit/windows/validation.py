"""Standard-library audit of independently reviewed Windows observations.

The caller checks the private prior's digest, replay, teams and measurements.
reports[mid]["players"][uid] holds optional kills, losses, resources_collected
and army (game clock milliseconds -> army value). IDs are strings. A returned
match must list the full roster even when some observations are missing.
No individual row, match, score or pair identifier is emitted or persisted.
"""

import math
import random
from collections import defaultdict
from datetime import date
from itertools import combinations

CLOCKS = {"army20_value": 1_200_000, "army30_value": 1_800_000}
METRICS = ("net_kills", "kills", "fewer_losses", "resources_collected", *CLOCKS)
DRAWS, SEED = 3000, 20261229


def _number(value, *, count=False):
    if value is None:
        return None
    if (
        type(value) not in (int, float)
        or (count and type(value) is not int)
        or value < 0
        or (type(value) is float and not math.isfinite(value))
    ):
        raise ValueError("实测值必须是非负有限数，击杀和损失须为整数")
    return value


def _frames(army, duration):
    if not isinstance(army, dict):
        raise TypeError("军队价值须按游戏毫秒记录")
    values = {}
    for key, value in army.items():
        if type(key) is str and key.isascii() and key.isdecimal():
            key = int(key)
        if type(key) is not int or not 0 <= key <= duration or key in values:
            raise ValueError("军队时刻无效、越界或重复")
        values[key] = _number(value)
    return values


def _values(p, duration):
    kills = _number(p.get("kills"), count=True)
    losses = _number(p.get("losses"), count=True)
    frames = _frames(p.get("army", {}), duration)
    return {
        "net_kills": None if kills is None or losses is None else kills - losses,
        "kills": kills,
        "fewer_losses": None if losses is None else -losses,
        "resources_collected": _number(p.get("resources_collected")),
        **{k: frames.get(t) for k, t in CLOCKS.items()},
    }


def _interval(daily):
    """Bootstrap complete calendar days, including all pairs in every draw."""
    if len(daily) < 2:
        return None, None
    totals = [(sum(daily[d]), len(daily[d])) for d in sorted(daily)]
    rng = random.Random(SEED)
    rates = []
    for _ in range(DRAWS):
        wins = count = 0
        for _ in totals:
            w, n = rng.choice(totals)
            wins += w
            count += n
        rates.append(wins / count)
    rates.sort()

    def quantile(p):
        pos = (DRAWS - 1) * p
        i = int(pos)
        return rates[i] + (rates[i + 1] - rates[i]) * (pos - i)

    return quantile(0.025), quantile(0.975)


def _metric(rows, values, name):
    daily, pairs, matches = defaultdict(list), defaultdict(list), defaultdict(list)
    missing = ties = 0
    for mid, day, a, b, direction in rows:
        x, y = values[mid][a][name], values[mid][b][name]
        if x is None or y is None:
            missing += 1
        elif x == y:
            ties += 1
        else:
            win = int((x > y) == (direction == 1))
            daily[day].append(win)
            pairs[a, b].append(win)
            matches[mid].append(win)
    n = sum(map(len, daily.values()))
    wins = sum(sum(day) for day in daily.values())
    lo, hi = _interval(daily)

    def equal_weight(groups):
        return (
            sum(sum(g) / len(g) for g in groups.values()) / len(groups)
            if groups
            else None
        )

    return {
        "n": n,
        "wins": wins,
        "rate": wins / n if n else None,
        "lo": lo,
        "hi": hi,
        "games": len(matches),
        "days": len(daily),
        "pairs": len(pairs),
        "players": len({u for pair in pairs for u in pair}),
        "equal_game_rate": equal_weight(matches),
        "equal_pair_rate": equal_weight(pairs),
        "missing": missing,
        "ties": ties,
        "small_sample": len(daily) < 10,
    }


def _parse(targets, reports):
    rows, data = [], {}
    for mid, g in targets.items():
        t, teams, day = g["duration_ms"], g["teams"], g["day"]
        roster = {u for side in teams for u in side}
        if (
            type(t) is not int
            or t <= 0
            or list(map(len, teams)) != [4, 4]
            or len(roster) != 8
            or date.fromisoformat(day).isoformat() != day
        ):
            raise ValueError("赛前清单时长、日期或分队无效")
        allowed = {pair for side in teams for pair in combinations(sorted(side), 2)}
        for a, b, direction in g["pairs"]:
            if (
                (a, b) not in allowed
                or type(direction) is not int
                or direction not in (-1, 0, 1)
            ):
                raise ValueError("赛前配对跨队、重复或方向无效")
            allowed.remove((a, b))
            rows.append((mid, day, a, b, direction))
        if mid not in reports:
            continue
        players = reports[mid].get("players")
        if not isinstance(players, dict) or players.keys() != roster:
            raise ValueError("实测名单与本局账号不一致")
        data[mid] = {uid: _values(p, t) for uid, p in players.items()}
    return rows, data


def run(prior, reports):
    """Use a trusted, frozen prior. No fitting or write is performed."""
    targets = prior["games"]
    if prior["schema"] != 1 or not reports.keys() <= targets.keys():
        raise ValueError("赛前清单版本不支持或有回传局不在目标清单")
    rows, data = _parse(targets, reports)
    possible = [r for r in rows if r[4]]
    returned = [r for r in rows if r[0] in reports]
    ranked = [r for r in returned if r[4]]
    metrics = {}
    for name in METRICS:
        stamp = CLOCKS.get(name, 0)
        reachable = {mid for mid, g in targets.items() if g["duration_ms"] >= stamp}
        measured = [
            sum(p[name] is not None for p in data[mid].values())
            for mid in reports.keys() & reachable
        ]
        valid = [r for r in ranked if r[0] in reachable]
        metrics[name] = {
            **_metric(valid, data, name),
            "reachable_games": len(reachable),
            "max_pairs": sum(r[0] in reachable for r in possible),
            "too_short_pairs": len(ranked) - len(valid),
            "too_short_games": len(reports) - len(measured),
            "observed_players": sum(measured),
            "missing_players": 8 * len(measured) - sum(measured),
            "complete_games": measured.count(8),
        }
    return {
        "history_games": prior["history_games"],
        "target_games": len(targets),
        "capacity": {
            "eligible_games": len({r[0] for r in rows}),
            "eligible_pairs": len(rows),
            "model_ties": len(rows) - len(possible),
            "days": len({r[1] for r in possible}),
            "pairs": len({r[2:4] for r in possible}),
        },
        "reported_games": len(reports),
        "unreported_games": len(targets) - len(reports),
        "eligible_games": len({r[0] for r in returned}),
        "eligible_pairs": len(returned),
        "insufficient_history_pairs": 12 * len(reports) - len(returned),
        "model_ties": len(returned) - len(ranked),
        "metrics": metrics,
        "method": {
            "block": "Asia/Shanghai calendar month",
            "history_min": prior["history_min"],
            "end_buffer_seconds": prior["end_buffer_seconds"],
            "prior": prior["prior"],
            "army_times_ms": dict(CLOCKS),
            "day_bootstrap_draws": DRAWS,
            "rng": "Python random.Random",
            "seed": SEED,
            "confidence": 0.95,
        },
        "notes": [
            "仅用八人赛前分均达 1800 的团排。每月初冻结模型，只用此前已结束并留出 60 秒的比赛。每人至少有 5 场历史。",
            "同局同队两人比较一次。赛前个人参数较高者净击杀（击杀减损失）、击杀、累计采集或同刻军队价值较高，或损失较少，各计一次对应指标命中。",
            "军队只取游戏时钟 20:00、30:00 的精确观测，分开统计。时长不足、未回传、观测缺失和同值分别排除，实测零有效。",
            "capacity、reachable_games、max_pairs 是全部目标的潜在覆盖。其余比较统计只含回传局，observed_players 和 missing_players 按达到时长的出场人次计。",
            "按北京时间比赛日整组重抽 95% 区间。少于两天不算区间，少于十天标记小样本。跨日重复出场、缺测选择、分工与文明均可能影响结果。相关性无法确定个人贡献。",
        ],
    }
