"""Audit committed recruit buff writes from a local policy run. No client or rendering."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import io
import os
from pathlib import Path
import subprocess
from uuid import uuid4

import candidate
import code_stage
import engine_pair
from legacy import stage

HEADER = "seed,step,event,turn,owner,zone,source,target,entity,attack0,hp0,max0,attack1,hp1,max1"


# Local regression baseline, not evidence about the original client's animations.
SAMPLE_722 = "7b0e64d9e708fb561d49a2f74d74c1ab7a66bd9305851eb4223fdab2db309f69"


def audit(data, seed):
    rows = csv.reader(io.StringIO(data.decode("ascii")))
    if next(rows, None) != HEADER.split(","):
        raise ValueError("Unknown trace header")
    zones = Counter()
    owners = set()
    previous = (0, -1)
    for row in rows:
        if len(row) != 15:
            raise ValueError("Incomplete trace row")
        raw_seed, step, offset, turn, owner, zone, source, target, entity, *stats = row
        key = int(step), int(offset)
        stats = list(map(int, stats))
        if (int(raw_seed) != seed or key <= previous or key[0] < 1 or key[1] < 1
                or int(turn) < 1 or not 0 <= int(owner) < 8 or zone not in ("Board", "Shop", "Hand")
                or (source and not 0 <= int(source) <= 65535)
                or int(target) <= 0 or int(entity) < 0 or stats[:3] == stats[3:]):
            raise ValueError(f"Invalid write at step {step}, event {offset}")
        previous = key
        zones[zone] += 1
        owners.add(int(owner))
    return zones, owners


def verify_sample(data, seed, owners):
    if not (0 in owners and len(owners) > 1):
        raise ValueError("Expected both human-seat and bot-seat writes in the QA case")
    if seed == 722 and sha256(data).hexdigest() != SAMPLE_722:
        raise ValueError("Seed 722 writes differ from the reviewed M4 sample")


def sample(root, seed, verify):
    fixture = engine_pair.plain_file(root / "observed/crates/taverngym/data/cards.json")
    stage.verify(root)
    code_stage.prepare(root)
    env = candidate.build_env()
    env[candidate.CATALOG] = str(fixture)
    target = candidate.ROOT / "qa-target"
    subprocess.run(["cargo", "build", "--offline", "--locked", "--release", "--quiet",
                    "--example", "trace_buffs", "--features", "tavern-catalog/qa-fixture",
                    "--target-dir", target], cwd=candidate.HERE / "crates", check=True, env=env)
    name = "trace_buffs.exe" if os.name == "nt" else "trace_buffs"
    args = [target / "release/examples" / name, str(seed)]
    data = subprocess.check_output(args, env=env)
    zones, owners = audit(data, seed)
    if verify:
        verify_sample(data, seed, owners)
        if data != subprocess.check_output(args, env=env):
            raise ValueError("Replaying the seed produced different buff writes")
    print(f"Seed {seed}, {sum(zones.values())} writes, {len(owners)} owners, {dict(zones)}")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-stage", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=722)
    parser.add_argument("--verify", action="store_true", help="require mixed seats and repeatability")
    parser.add_argument("--report", action="store_true", help="save numeric CSV under private checks")
    args = parser.parse_args()
    if not 0 <= args.seed < 2**64:
        parser.error("Seed must be an unsigned 64-bit integer")
    os.environ[engine_pair.REFERENCE_ROOT] = str(args.from_stage.absolute())
    root = engine_pair.reference_root(args.from_stage.name)
    data = sample(root, args.seed, args.verify)
    if args.report:
        checks = engine_pair.LAB / "checks"
        checks.mkdir(exist_ok=True, parents=True)
        path = checks / f"buffs-{args.seed}-{uuid4().hex[:12]}.csv"
        with path.open("xb") as out:
            out.write(data)
        print("Private report:", path.name)


if __name__ == "__main__":
    main()
