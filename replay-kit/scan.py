"""Read a local DE recording or a complete directory tree without the game."""

import argparse
import hashlib
import json
import sys
import zlib
from pathlib import Path

from team_lab import replay_sync, save_snapshot


def scan(path):
    if path.is_symlink() or not 8 < path.stat().st_size <= 72_000_000:
        raise ValueError("unexpected input file")
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    start = replay_sync.identity(path)["start_ms"]
    if start:
        sync = replay_sync.inspect_restored(path)
        frames = save_snapshot.extract_initial(path, sync)
    else:
        sync = replay_sync.parse(path)
        frames = save_snapshot.extract(path, sync)
    if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
        raise ValueError("recording changed")
    return {
        "sha256": sha,
        "duration_ms": sync.get("duration_ms"),
        "start_ms": start,
        "end_ms": sync.get("end_ms", sync.get("duration_ms")),
        "source": "DE_RESTORE" if start else "DE_SAVE" if frames else "SYNC_ONLY",
        "snapshots": frames,
        "stock": sync["players"],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    origin = args.input
    files = sorted(origin.rglob("*.aoe2record")) if origin.is_dir() else [origin]
    if not files:
        ap.error("no recordings")
    args.out.mkdir(parents=True, exist_ok=True)
    failures = 0
    for f in files:
        try:
            data = scan(f)
            dest = args.out / (data["sha256"] + ".json")
            encoded = (
                json.dumps(
                    data, ensure_ascii=False, allow_nan=False, separators=(",", ":")
                )
                + "\n"
            ).encode()
            if dest.exists():
                if dest.is_symlink() or dest.read_bytes() != encoded:
                    raise ValueError(
                        "existing result differs, choose another output folder"
                    )
            else:
                with dest.open("xb") as out:
                    out.write(encoded)
            print(f.name, data["source"], len(data["snapshots"]), dest.name, flush=True)
        except (ValueError, RuntimeError, OSError, zlib.error) as exc:
            failures += 1
            print(f.name, "unverified", str(exc), file=sys.stderr)
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
