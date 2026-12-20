"""Local headless evaluation. stdin/stdout are private pipes, with one LSTM state per seat."""
import argparse
from contextlib import contextmanager
from copy import copy
import csv
import json
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import types
from build_arena import checked


def exact(stream, size):
    data = stream.read(size)
    if len(data) != size:
        raise RuntimeError(f"arena frame truncated ({len(data)}/{size})")
    return data


def read_header(stream):
    def block():
        return [(name, int(n)) for name, n in
                (item.split("=") for item in stream.readline().decode().split())]
    layout = dict(block())
    blocks = block(), block()
    if tuple(layout.get(k) for k in ("OBS2_FLOATS", "OBS2_CARDS", "A_MOVE")) != (4017, 447, 196):
        raise ValueError("model and arena layouts differ")
    width = int(stream.readline())
    if width != 66:
        raise ValueError("unexpected static feature width")
    table = exact(stream, width * 3984 * 4)
    tg = types.ModuleType("taverngym")
    tg.N_CARDS = 3984
    tg.layout = lambda: layout
    tg.obs2_blocks = lambda: blocks
    tg.card_static = lambda: (width, table)
    return tg


def load(inputs, layout, threads):
    import torch
    torch.set_num_threads(threads)
    torch.set_num_interop_threads(1)
    torch.manual_seed(0)
    with tempfile.TemporaryDirectory() as tmp:
        pkg = Path(tmp) / "arena0750"
        pkg.mkdir()
        (pkg / "__init__.py").touch()
        for name in ("model.py", "recurrent.py"):
            shutil.copyfile(checked(inputs, name), pkg / name)
        sys.modules["taverngym"] = layout
        sys.path.insert(0, tmp)
        try:
            from arena0750.model import Obs2Policy
            return Obs2Policy(checked(inputs, "policy-0750.pt"))
        finally:
            sys.path.pop(0)
            del sys.modules["taverngym"]


@contextmanager
def arena(binary, catalog):
    with subprocess.Popen([binary, catalog], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        try:
            yield proc
            proc.stdin.close()
            if proc.wait(timeout=10):
                raise RuntimeError("arena exited with an error")
        finally:
            if proc.poll() is None:
                proc.kill()


def follow(policy, features, cards, mask, forced):
    # Condition each seat's memory on the actual scripted opening.
    import torch
    f, c, m = policy._decode_inputs(features, cards, mask)
    action, _, policy.hidden = policy.net.step(
        torch.as_tensor(f), torch.as_tensor(c), torch.as_tensor(m),
        policy.hidden, forced=forced)
    return action


def game(proc, model, seed, seven, seats, curve=0):
    policies = [copy(model) for _ in range(8)]
    for policy in policies:
        policy.new_game()
    proc.stdin.write(f"{seed} {seven} {seats} {curve}\n".encode())
    proc.stdin.flush()
    started = time.perf_counter()
    decisions = 0
    while True:
        seat = exact(proc.stdout, 1)[0]
        if seat == 255:
            ranks = list(exact(proc.stdout, 8))
            if sorted(ranks) != list(range(1, 9)):
                raise ValueError(f"incomplete match {seed}")
            return ranks, decisions, round(time.perf_counter() - started, 3)
        if seat >= 8 or not seats & (1 << seat):
            raise ValueError(f"unexpected seat {seat}")
        forced = exact(proc.stdout, 1)[0]
        f, c, legal = (exact(proc.stdout, n) for n in (4017 * 4, 447 * 4, 196))
        if forced != 255 and (not curve or forced >= 196 or not legal[forced]):
            raise ValueError("invalid forced opening")
        policy = policies[seat]
        action = policy.act(f, c, legal) if forced == 255 else follow(policy, f, c, legal, forced)
        if not (0 <= action < 196 and legal[action]):
            raise ValueError(f"illegal model action {action} for seat {seat}")
        proc.stdin.write(f"{action}\n".encode())
        proc.stdin.flush()
        decisions += 1


def opening(path, catalog):
    """Extract only the recorded opening. New policies can change every later offer."""
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("match record too large")
    record = json.loads(path.read_text("utf-8-sig"))
    if not isinstance(record, dict) or record.get("format") != "tavern-match-v1" or record.get("start") != -4:
        raise ValueError("expected an offline tavern-match-v1 lobby")
    if record.get("catalog") != sha256(catalog.read_bytes()).hexdigest().upper():
        raise ValueError("match catalog mismatch")
    seed, rules = record.get("seed"), record.get("rules")
    if type(seed) is not int or not 0 <= seed < 2**32 or type(rules) is not int or rules not in (0, 1):
        raise ValueError("use a regular or tier-seven opening without sandbox cheats")
    return seed, rules


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("binary", type=Path)
    p.add_argument("catalog", type=Path)
    p.add_argument("inputs", type=Path)
    p.add_argument("--match", type=Path, help="reuse one exported seed/rules, without playing back decisions")
    p.add_argument("--start", type=int)
    p.add_argument("--count", type=int)
    p.add_argument("--seven", action="store_true")
    p.add_argument("--curve", type=int, choices=range(0, 10), default=0,
                   help="use the current strategy through this turn, then hand off to the model")
    p.add_argument("--threads", type=int, default=1, choices=range(1, 17))
    p.add_argument("--csv", type=Path, help="write a new CSV file, flushed after every lobby")
    p.add_argument("--seats", default="85,170", help="Seat bitmasks, default alternates and swaps sides")
    a = p.parse_args()
    if a.match:
        if a.start is not None or a.count is not None or a.seven:
            p.error("--match sets the only seed and rules")
        a.start, a.seven = opening(a.match, a.catalog)
        a.count = 1
    else:
        a.start = a.start if a.start is not None else 43001
        a.count = a.count if a.count is not None else 8
    masks = [int(s) for s in a.seats.split(",")]
    if not (0 <= a.start < a.start + a.count <= 2**32 and all(0 < x < 255 for x in masks)):
        p.error("supply valid seeds and at least one seat per policy")
    if a.csv:
        with a.csv.open('x', encoding='utf8', newline='') as file:
            run(a, masks, file)
    else:
        run(a, masks, sys.stdout)


def run(a, masks, file):
    log = csv.writer(file, lineterminator="\n")
    log.writerow(["seed", "seven", "curve", "mask", "decisions", "seconds", *[f"seat{p}" for p in range(8)]])
    with arena(a.binary.resolve(), a.catalog) as proc:
        model = load(a.inputs, read_header(proc.stdout), a.threads)
        for seed in range(a.start, a.start + a.count):
            for mask in masks:
                ranks, n, elapsed = game(proc, model, seed, int(a.seven), mask, a.curve)
                log.writerow([seed, int(a.seven), a.curve, mask, n, elapsed, *ranks])
                file.flush()


if __name__ == "__main__":
    main()
