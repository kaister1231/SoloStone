"""Compare two trusted local ABI v1 builds using identical inputs. No game or deployment."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from time import strftime

from abi import Call, RECORDS, LIMIT, engines
from scenarios import exercise

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from legacy import stage

OUTPUT = stage.REPO / "private/tavern/checks"
FIELDS = {
    "M": "tag turn gold tier health armor upgrade refresh gift place alive done",
    "A": "tag id verb source target",
    "SLOT": "tag index sid base",
    "DUEL": "tag turn seat opponent winner damage ghost",
}


def fingerprint(reply):
    n, data = reply
    return sha256(str(n).encode() + b"\0" + data).hexdigest()


def diff(call, old, new):
    """Compare bytes before decoding. Keep order, multiplicity, delimiters and line endings."""
    if old == new:
        return None
    result = {"reference_code": old[0], "candidate_code": new[0]}
    if old[1] == new[1]:
        return result
    a, b = old[1], new[1]
    offset = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    start = a.rfind(b"\n", 0, offset) + 1
    index = a.count(b"|", start, offset)
    result.update(byte=offset, row=a.count(b"\n", 0, offset) + 1, field=index + 1)
    for name, raw in (("reference", a), ("candidate", b)):
        fields = raw[start:].split(b"\n", 1)[0].decode("utf8", "replace").split("|")
        result[name + "_tag"] = fields[0][:32] if start < len(raw) else None
        result[name] = fields[index][:96] if start < len(raw) and index < len(fields) else None
    if call.op in ("lobby_step", "lobby_custom", "board_step", "lobby_grant"):
        names = FIELDS.get(result["reference_tag"], "").split()
        if index < len(names):
            result["name"] = names[index]
    return result


class Difference(Exception):
    pass


class Driver:
    def __init__(self, exchange, report):
        self.exchange = exchange
        self.report = report
        self.trace = report["trace"] = []
        self.calls = report["calls"] = Counter()
        self.actions = report["actions"] = Counter()
        self.case = ""
        self.seed = 0
        self.turn = None
        self.games = 0
        self.fights = 0
        self.total = 0

    def begin(self, name, seed):
        self.case, self.seed, self.turn = name, seed, None

    def batch(self, calls, fingerprints=None):
        # Only side reads follow a mutating command. On divergence retain the
        # exact prefix through the first differing call, even across sessions.
        entry = [self.case, self.seed, [c.wire() for c in calls], []]
        self.trace.append(entry)
        old, new = self.exchange(calls)
        if len(old) != len(calls) or len(new) != len(calls):
            raise RuntimeError("Incomplete worker response")
        for i, (call, a, b) in enumerate(zip(calls, old, new)):
            self.total += 1
            self.calls[call.op] += 1
            if call.op == "lobby_replay" and a[1]:
                self.fights += 1
            digest = fingerprint(a)
            entry[3].append(digest)
            if fingerprints and i < len(fingerprints) and digest != fingerprints[i]:
                raise RuntimeError(f"Reference output changed at call {self.total}")
            delta = diff(call, a, b)
            if delta is not None:
                del entry[2][i+1:]
                self.report["first_difference"] = {
                    "case": self.case, "seed": self.seed, "prior_turn": self.turn,
                    "call": self.total, "input": call.wire(), **delta,
                }
                raise Difference
            if call.op in ("lobby_step", "lobby_custom", "lobby_grant") and a[1].startswith(b"M|"):
                self.turn = int(a[1].split(b"|", 2)[1])
        return old[0]

    def ask(self, op, *args, cap=65536, expected=None):
        calls = [Call(op, args, cap)]
        if op in ("lobby_step", "lobby_custom", "lobby_grant", "board_step", "lobby_targets"):
            calls.extend(Call(name, cap=LIMIT) for name in RECORDS)
        n, raw = self.batch(calls)
        if expected is not None:
            if n != expected:
                raise RuntimeError(f"{self.case} {op}{args} expected {expected}, got {n}")
        elif n < 0 or (not n and op not in RECORDS and op != "lobby_targets"):
            raise RuntimeError(f"{self.case} {op}{args} unexpected result {n}")
        return [line.split("|") for line in raw.decode("utf8").splitlines()]

    def step(self, action, **kwargs):
        return self.ask("lobby_step", self.seed, action, **kwargs)

    def replay(self, trace):
        if not trace:
            raise ValueError("Empty replay")
        for case, seed, batch, hashes in trace:
            if (case, seed) != (self.case, self.seed):
                self.begin(case, seed)
            if not 1 <= len(batch) <= 4 or len(hashes) != len(batch):
                raise ValueError("Invalid batch")
            self.batch([Call.parse(request) for request in batch], hashes)


def verify_reference(lib):
    # Check the staged inputs independently of the working tree. A DLL hash
    # identifies the actual artifact but cannot certify how it was compiled.
    root = lib.parents[2]
    if lib.parent != root / "target/release":
        raise ValueError("Reference must come from a legacy/stage.py release directory")
    return stage.verify(root, lib)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("reference", type=Path)
    p.add_argument("candidate", type=Path)
    p.add_argument("--control", action="store_true", help="Explicitly allow an identical control build")
    p.add_argument("--report", default=strftime("run-%Y%m%d-%H%M%S"), help="Fresh local report name")
    p.add_argument("--timeout", default=30, type=float, help="Seconds per worker batch")
    corpus = p.add_mutually_exclusive_group()
    corpus.add_argument("--replay", type=Path, help="Replay the input prefix of an existing report")
    corpus.add_argument("--games", type=int, default=30, help="Additional full games starting at --seed")
    p.add_argument("--seed", type=int, default=722)
    args = p.parse_args()
    if not re.fullmatch("[a-zA-Z0-9_-]{1,64}", args.report):
        p.error("Use a simple report name, not a path")
    if not (0 < args.timeout <= 600 and args.games >= 0 and 0 <= args.seed < 2**64
            and args.seed + args.games <= 2**64):
        p.error("Invalid timeout, seed or game count")
    ref, cand = (path.resolve(strict=True) for path in (args.reference, args.candidate))
    lock = verify_reference(ref)
    old, new = [sha256(path.read_bytes()).hexdigest() for path in (ref, cand)]
    if (old == new) != args.control:
        p.error("Use --control exclusively for an identical reference/reference run")
    report = dict(schema=1, version=lock["version"], baseline=lock["solostone"],
                  reference_sha256=old, candidate_sha256=new, control=args.control,
                  excluded=["lobby_time_ns indices 0..6"], status="error")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    path = OUTPUT / f"{args.report}.json"
    with path.open("x", encoding="utf8") as out:
        run = None
        try:
            with engines(ref, cand, args.timeout) as exchange:
                run = Driver(exchange, report)
                if args.replay:
                    saved = json.loads(args.replay.read_text(encoding="utf8"))
                    if saved["schema"] != 1 or saved["baseline"] != lock["solostone"]:
                        raise ValueError("Wrong replay format or baseline")
                    run.replay(saved["trace"])
                else:
                    exercise(run, args.seed, args.games)
                    report["completed_games"] = run.games
                report["status"] = "match"
        except Difference:
            report["status"] = "different"
        except Exception as exc:
            report["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            if run:
                report.update(compared=run.total, nonempty_replay_reads=run.fights)
            json.dump(report, out, ensure_ascii=False, separators=(",", ":"))
    print(json.dumps({k: v for k, v in report.items() if k != "trace"}, ensure_ascii=False))
    print(path)
    return {"match": 0, "different": 1, "error": 2}[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
