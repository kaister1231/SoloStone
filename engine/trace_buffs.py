"""Audit committed writes from a local policy run. No client or rendering."""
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


# Regression oracle for the frozen QA provider. This says nothing about rendering.
SEEDS = (722, 780, 851, 383063730, *range(32))
MATRIX_SHA256 = "7eca2c04624bd768ccfa81a34b614df52df94fc70e79e09e555e369fb0de6880"


def matrix(program, env):
    import effect_stream
    counts = Counter()
    fingerprint = sha256()
    for seed in SEEDS:
        data = subprocess.check_output([program, str(seed), "--effects"], env=env)
        try:
            counts.update(effect_stream.audit(data, seed, full_table=True))
        except ValueError as exc:
            raise ValueError(f"Seed {seed}: {exc}") from exc
        fingerprint.update(data)
    if fingerprint.hexdigest() != MATRIX_SHA256:
        raise ValueError(f"Effect matrix changed. Review per-seed traces before updating: {fingerprint.hexdigest()}")
    print(f"Effect matrix OK: {len(SEEDS)} seeds, {sum(counts.values())} events, {dict(counts)}")


def build(root):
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
    return target / "release/examples" / name, env


def sample(program, env, seed, verify, effects=False):
    args = [program, str(seed)]
    if effects:
        args.append("--effects")
    data = subprocess.check_output(args, env=env)
    if effects:
        import effect_stream
        counts = effect_stream.audit(data, seed, full_table=True)
        if verify and (not counts["BattleEnd"] or not counts["Damage"] or not counts["HeroDamage"]):
            raise ValueError("Missing combat or damage events in the QA run")
        print(f"Seed {seed}, {sum(counts.values())} events, {dict(counts)}")
    else:
        zones, owners = audit(data, seed)
        if verify:
            verify_sample(data, seed, owners)
        print(f"Seed {seed}, {sum(zones.values())} writes, {len(owners)} owners, {dict(zones)}")
    if verify and data != subprocess.check_output(args, env=env):
        raise ValueError("Replaying the seed produced different writes")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-stage", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--seed", type=int)
    mode.add_argument("--matrix", action="store_true", help="check all 36 frozen QA seeds")
    parser.add_argument("--verify", action="store_true", help="require mixed seats and repeatability")
    parser.add_argument("--effects", action="store_true", help="include ordered effects and fights in JSONL")
    parser.add_argument("--report", action="store_true", help="save a local CSV or JSONL report")
    args = parser.parse_args()
    if args.matrix and (args.report or args.effects or args.verify):
        parser.error("Matrix runs verify the full stream without saving files")
    if args.seed is None:
        args.seed = 722
    if not 0 <= args.seed < 2**64:
        parser.error("Seed must be an unsigned 64-bit integer")
    os.environ[engine_pair.REFERENCE_ROOT] = str(args.from_stage.absolute())
    root = engine_pair.reference_root(args.from_stage.name)
    program, env = build(root)
    if args.matrix:
        return matrix(program, env)
    data = sample(program, env, args.seed, args.verify, args.effects)
    if args.report:
        checks = engine_pair.LAB / "checks"
        checks.mkdir(exist_ok=True, parents=True)
        label, ext = ("effects", "jsonl") if args.effects else ("buffs", "csv")
        path = checks / f"{label}-{args.seed}-{uuid4().hex[:12]}.{ext}"
        with path.open("xb") as out:
            out.write(data)
        print("Private report:", path.name)


if __name__ == "__main__":
    main()
