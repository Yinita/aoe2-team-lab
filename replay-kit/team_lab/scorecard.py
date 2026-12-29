"""Validate a manually transcribed postgame CSV without persisting it.

Teams are numbered 1 and 2 in display order. Player IDs are Relic profile
IDs, not AoE2Insights IDs, display names or lobby slots. The resource total
is food + wood + gold + stone collected. It excludes stockpiles and tribute.
"""

import csv
import io
import re
from copy import deepcopy

IDENTITY = ("match_id", "team", "player_id")
RESOURCES = ("food_collected", "wood_collected", "gold_collected", "stone_collected")
METRICS = (
    "kills",
    "losses",
    "resources_collected",
    "buildings_razed",
    "buildings_lost",
    *RESOURCES,
)
FIELDS = IDENTITY + METRICS


def _roster(game):
    """Return a template-safe game ID and a player -> display team mapping."""
    mid = game.get("id") if isinstance(game, dict) else None
    if not isinstance(mid, str) or not re.fullmatch(r"[1-9][0-9]{0,11}", mid):
        raise ValueError("请先选择有真实数字对局号的比赛")
    teams = game.get("teams")
    if (
        not isinstance(teams, list)
        or len(teams) != 2
        or not all(isinstance(side, list) for side in teams)
        or len(teams[0]) not in (2, 3, 4)
        or len(teams[1]) != len(teams[0])
    ):
        raise ValueError("需要完整、人数相同的两支队伍")
    roster = {}
    for team, side in enumerate(teams, 1):
        for player in side:
            uid = player.get("id") if isinstance(player, dict) else None
            if (
                not isinstance(uid, str)
                or not re.fullmatch(r"[1-9][0-9]{0,9}", uid)
                or int(uid) >= 4294967295
            ):
                raise ValueError("需要所有玩家的真实游戏 ID，暂不支持临时或隐藏 ID")
            if uid in roster:
                raise ValueError("本局玩家 ID 重复，无法匹配计分板")
            roster[uid] = str(team)
    return mid, roster


def template(game):
    """Return a CSV with numeric identities only. Names may contain formulas."""
    mid, roster = _roster(game)
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(FIELDS)
    for uid, team in roster.items():
        writer.writerow((mid, team, uid, *("",) * len(METRICS)))
    return buf.getvalue()


def _stats(row, line):
    stats = {}
    for field in METRICS:
        cell = row.get(field, "")
        if cell and not re.fullmatch(r"[0-9]{1,12}", cell):
            raise ValueError(f"第 {line} 行 {field} 只能填写非负整数或留空")
        stats[field] = int(cell) if cell else None

    parts = [stats[key] for key in RESOURCES if stats[key] is not None]
    total = stats["resources_collected"]
    if total is not None and (
        sum(parts) > total or (len(parts) == 4 and sum(parts) != total)
    ):
        raise ValueError(f"第 {line} 行采集资源总量与分项不符")
    if len(parts) == 4:
        stats["resources_collected"] = sum(parts)
    return stats


def attach(game, text):
    """Return a deep copy with verified row identities and manual statistics.

    A blank means unknown, including on a second import. A literal zero is
    observed. The CSV cannot change the original roster, result or ratings.
    Invalid inputs raise ValueError without returning a partial scorecard.
    """
    mid, roster = _roster(game)
    if not isinstance(text, str) or not text or len(text) > 32768:
        raise ValueError("请提交一场比赛的计分板 CSV，最多 32768 个字符")
    reader = csv.reader(
        io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True
    )
    records = {}
    try:
        header = next(reader, [])
        columns = set(header)
        if (
            len(header) != len(columns)
            or not set(IDENTITY) < columns
            or not columns.issubset(FIELDS)
        ):
            raise ValueError(
                "请使用模板表头，保留对局号、队伍、玩家 ID 和至少一项统计列"
            )
        for line, cells in enumerate(reader, 2):
            if len(cells) != len(header):
                raise ValueError(f"第 {line} 行列数与表头不一致")
            row = dict(zip(header, cells))
            uid = row["player_id"]
            if row["match_id"] != mid:
                raise ValueError(f"第 {line} 行对局号与当前比赛不符")
            if uid not in roster:
                raise ValueError(f"第 {line} 行玩家 ID 不在本局名单中")
            if uid in records:
                raise ValueError(f"第 {line} 行玩家 ID 重复")
            if row["team"] != roster[uid]:
                raise ValueError(f"第 {line} 行队伍与本局玩家归属不符")
            records[uid] = _stats(row, line)
    except csv.Error as exc:
        raise ValueError("CSV 格式错误，请检查引号和分隔符") from exc

    if records.keys() != roster.keys():
        raise ValueError("计分板缺少玩家，请为本局每位玩家保留一行")
    if not any(
        all(row[key] is not None for row in records.values()) for key in METRICS
    ):
        raise ValueError("至少需要一项全员填写的统计指标，未发生填 0，未知请留空")

    result = deepcopy(game)
    for side in result["teams"]:
        for player in side:
            player.update(records[player["id"]])
    result["scorecard"] = True
    return result
