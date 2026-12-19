"""Compare committed writes with simulation replay frames. No client is needed."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import zip_longest
import json
import os
from pathlib import Path
import subprocess
from uuid import uuid4

import engine_pair
import life_audit
import trace_buffs

# The M5 streams still have their own byte-for-byte regression check.
MATRIX_SHA256 = "ebd0505c807cf4af9b4878de63381165634ef5b3d174d4b45103eacd8e63cefc"
FAILURES = ("missing_frame", "frame_gap", "mismatch", "unattributed")


def compare_effects(data, control, seed):
    """New events shift offsets. Compare all other fields, including step and turn."""
    def project(lines):
        for row in map(json.loads, lines.splitlines()):
            if row["kind"] not in life_audit._LIFE and row["kind"] != "Frame":
                del row["event"]
                yield row

    for i, (a, b) in enumerate(zip_longest(project(data), project(control)), 1):
        if a != b:
            raise ValueError(f"Seed {seed} changed historical effect {i} during capture")


def check(program, env, seeds, matrix, folder):
    counts, evidence, findings = Counter(), Counter(), []
    fingerprint = sha256()
    cases = []
    for seed in seeds:
        cmd = [program, str(seed), "--lifecycle"]
        data = subprocess.check_output(cmd, env=env)
        if folder and len(seeds) == 1:
            with (folder / "trace.jsonl").open("xb") as out:
                out.write(data)
        try:
            result = life_audit.audit(data, seed)
        except ValueError as exc:
            raise ValueError(f"Seed {seed}: {exc}") from exc
        if seed == seeds[0] and data != subprocess.check_output(cmd, env=env):
            raise ValueError(f"Seed {seed} produced different frames on replay")
        control = subprocess.check_output([program, str(seed), "--effects"], env=env)
        compare_effects(data, control, seed)
        fingerprint.update(data)
        counts.update(result["counts"])
        evidence.update(result["evidence"])
        findings.extend(result["suspects"])
        cases.append(dict(seed=seed, sha256=sha256(data).hexdigest(),
                          counts=result["counts"], evidence=result["evidence"]))

    errors = sum(evidence[k] for k in FAILURES)
    digest = fingerprint.hexdigest()
    print(f"Replay audit: {len(seeds)} seeds, {dict(counts)}")
    print(f"Local combat evidence: {dict(evidence)}, {errors} discrepancies")
    if folder:
        # Put the few actionable intervals first. A lethal hit and its death
        # routinely share one frame and can otherwise bury a transient unit.
        findings.sort(key=lambda f: (f["reason"] not in FAILURES, f["reason"] == "coalesced"))
        by_reason = {key: Counter(f["kind"] for f in findings if f["reason"] == key)
                     for key in sorted({f["reason"] for f in findings})}
        report = dict(scope="simulation frames only", sha256=digest,
                      counts=counts, evidence=evidence, discrepancies=errors,
                      review_by_kind=by_reason, suspects=findings, cases=cases)
        with (folder / "report.json").open("x", encoding="utf-8") as out:
            json.dump(report, out, allow_nan=False, indent=2)
            out.write("\n")
    if errors:
        first = next(f for f in findings if f["reason"] in FAILURES)
        raise ValueError(f"Review replay discrepancies, starting at {first}")
    if matrix:
        missing = [k for k in (*life_audit._LIFE, "Frame") if not counts[k]]
        if missing:
            raise ValueError(f"Unexercised writes: {missing}")
        if digest != MATRIX_SHA256:
            raise ValueError(f"Review changed lifecycle streams before updating: {digest}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-stage", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--seed", type=int, default=722)
    mode.add_argument("--range", dest="interval", nargs=2, type=int, metavar=("START", "STOP"),
                      help="audit START through STOP exclusive, without a pinned digest")
    mode.add_argument("--matrix", action="store_true", help="verify the pinned 36-seed matrix")
    parser.add_argument("--report", action="store_true", help="keep a private report and single-seed trace")
    args = parser.parse_args()
    if not 0 <= args.seed < 2**64:
        parser.error("Seed must be an unsigned 64-bit integer")
    seeds = trace_buffs.SEEDS if args.matrix else (args.seed,)
    if args.interval:
        start, stop = args.interval
        if not 0 <= start < stop <= 2**64:
            parser.error("Expected a nonempty unsigned 64-bit seed interval")
        seeds = range(start, stop)
    os.environ[engine_pair.REFERENCE_ROOT] = str(args.from_stage.absolute())
    program, env = trace_buffs.build(engine_pair.reference_root(args.from_stage.name))
    folder = None
    if args.report:
        folder = engine_pair.LAB / "checks" / f"lifecycle-{uuid4().hex[:12]}"
        folder.mkdir(parents=True)
        print("Private report directory:", folder.name, flush=True)
    check(program, env, seeds, args.matrix, folder)


if __name__ == "__main__":
    main()
