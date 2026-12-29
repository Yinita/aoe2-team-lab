"""Offline replay audit for the supplied 11 matches. No uploads. No simulated scores."""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path

from team_lab import performance, replay_sync, sage

RULES = json.loads(Path(__file__).with_name("manifest.json").read_text(encoding="utf8"))
PILOT = RULES["pilot"]


def sha(path):
    with path.open("rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def csv_text(rows):
    buf = io.StringIO(newline="")
    w = csv.writer(buf)
    w.writerows(rows)
    return buf.getvalue()


def form(path, text):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8-sig", newline="") as f:
            f.write(text)


def roster(work, mid, rule):
    path = work / "scorecards" / f"match-{mid}.csv"
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 32768:
        raise ValueError("missing template")
    with path.open(encoding="utf-8-sig") as f:
        ids = sorted((r["team"], r["player_id"]) for r in csv.DictReader(f))
    if (
        hashlib.sha256(json.dumps(ids, separators=(",", ":")).encode()).hexdigest()
        != rule["roster_sha256"]
    ):
        raise ValueError("template roster mismatch")
    return ids


def analyze(work, mid):
    rule = RULES["games"][mid]
    rec = work / ("build-" + str(rule["build"])) / f"AgeIIDE_Replay_{mid}.aoe2record"
    if (
        not rec.is_file()
        or rec.is_symlink()
        or rec.stat().st_size > 72_000_000
        or sha(rec) != rule["sha256"]
    ):
        raise ValueError("missing or inconsistent recording")
    ids = roster(work, mid, rule)
    report = performance.parse_replay(rec)
    sync = replay_sync.parse(rec)
    people = {p["id"]: p for p in report["players"]}
    if (
        len(people) != 8
        or {u for _, u in ids} != set(people)
        or set(sync["players"]) != set(people)
        or sync["duration_ms"] != rule["duration_ms"]
        or report["map"] != rule["map"]
    ):
        raise ValueError("match identity mismatch")
    teams = [[people[u] for k, u in ids if k == side] for side in ("1", "2")]
    if (
        len({(k, people[u]["team"]) for k, u in ids}) != 2
        or len({p["team"] for p in people.values()}) != 2
    ):
        raise ValueError("incorrect sides")
    game = {
        "id": mid,
        "map": rule["map"],
        "teams": teams,
        "won": rule["won"],
        "game_seconds": sync["duration_ms"] / 1000,
    }
    out = {
        "match": mid,
        "build": rule["build"],
        "duration_ms": sync["duration_ms"],
        "state": "commands_and_stock_only",
        "seats": [],
        "engine": None,
    }
    rows = [["game_time_ms", "team", "player_id", "stock_sync"]]
    for side, uid in ids:
        p = people[uid]
        if p["won"] is not None and p["won"] != (int(side) - 1 == rule["won"]):
            raise ValueError("winner mismatch")
        t = sync["players"][uid]
        out["seats"].append(
            {
                "team": int(side),
                "slot": t["slot"],
                **{
                    k: p.get(k)
                    for k in (
                        "id",
                        "civ",
                        "feudal",
                        "castle",
                        "imperial",
                        "eapm",
                        "army20",
                    )
                },
            }
        )
        rows.extend([time, side, uid, v] for time, v in t["points"])
    # Templates are never filled from orders or liquid resources.
    (work / "proof" / mid).mkdir(parents=True, exist_ok=True)
    form(
        work / "army" / f"match-{mid}.csv",
        csv_text(
            [["match_id", "team", "player_id", "game_time_ms", "army_value"]]
            + [[mid, k, uid, "", ""] for k, uid in ids]
        ),
    )
    source = work / "engine" / f"{mid}.parquet.zip"
    if source.is_file():
        if source.is_symlink() or source.stat().st_size > 400_000_000:
            raise ValueError("invalid capture file")
        digest = sha(source)
        tables = sage.load_tables(source)
        if sage._native_id(source, tables) not in (None, mid):
            raise ValueError("engine match number differs")
        data = sage._match_sides(sage.extract(tables), game)
        sage._check_context(data, game)
        if sha(source) != digest:
            raise ValueError("capture changed during analysis")
        out["engine"] = {"sha256": digest, "players": []}
        for seat in data["players"]:
            frame = next(
                (v for v in seat["frames"] if 1200000 <= v[0] <= 1202000), None
            )
            out["engine"]["players"].append(
                {
                    "id": seat["id"],
                    "kills": seat["kills"] if seat["combat_complete"] else None,
                    "losses": seat["losses"] if seat["combat_complete"] else None,
                    "resources_collected": seat["resources_collected"],
                    "army_end": seat["army_end"],
                    "army20_at_ms": frame[0] if frame else None,
                    "army20_value": frame[1] if frame else None,
                    "valid_frames": seat["valid_frames"],
                }
            )
        out["state"] = "matched_engine_input"
    reportdir = work / "audit"
    reportdir.mkdir(exist_ok=True)
    (reportdir / f"{mid}.stock.csv").write_text(
        csv_text(rows), encoding="utf-8-sig", newline=""
    )
    (reportdir / f"{mid}.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf8"
    )
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "workdir", type=Path, nargs="?", default=Path.home() / "AoE2-private"
    )
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    for mid in RULES["games"] if args.all else [PILOT]:
        result = analyze(args.workdir, mid)
        print(mid, result["build"], result["duration_ms"], result["state"], flush=True)


if __name__ == "__main__":
    main()
