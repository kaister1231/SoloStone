"""Exercise the candidate ABI or inspect one ordinary offline opening in an existing log."""
import argparse
import os
from pathlib import Path
import re
import sys

ENGINE = Path(__file__).resolve().parents[1] / "engine"
sys.path[:0] = [str(ENGINE), str(ENGINE / "tests")]
import engine_pair
from abi import Call, Library, RECORDS
from candidate import CATALOG
from scenarios import action, check, rows


def step(lib, seed, move):
    size, raw = lib.run(Call("lobby_step", (seed, move)))
    check(size > 0 and len(raw) == size, f"Seed {seed}, action {move} rejected ({size})")
    view = [line.split("|") for line in raw.decode("utf-8").splitlines()]
    check(view and len(view[0]) == 12 and view[0][0] == "M" and view[0][-1] in ("0", "1"),
          "Invalid lobby header")
    return view


def draft(lib, view):
    check(view[0][1:4] == ["0", "0", "1"] and view[0][9:] == ["0", "8", "0"],
          "New lobby retained a turn, placement or elimination")
    check(not any(rows(view, tag) for tag in ("H", "B", "S", "I", "Z", "L", "DUEL")),
          "New draft retained previous lobby state")
    offers = rows(view, "C")
    check(len(offers) == len(rows(view, "Q")) == 4 and len({r[2] for r in offers}) == 4,
          "Expected four distinct draft offers")
    check([r[2:4] for r in rows(view, "A")] == [["pick", str(i)] for i in range(4)],
          "Unexpected engine draft actions")
    for name in RECORDS:
        check(lib.run(Call(name, cap=0)) == (0, b""), f"New draft retained {name}")
    return offers[0][2]


def opening(lib, seed, hero, view):
    view = step(lib, seed, action(view, "pick"))
    check(view[0][1:4] == ["1", "3", "1"] and view[0][-1] == "0" and
          rows(view, "I")[0][2] == hero and len(rows(view, "S")) == 4 and
          not any(rows(view, tag) for tag in ("T", "B", "H", "L", "Z")),
          "Expected the chosen hero in a clean first recruit turn with three gold")
    card = rows(view, "S")[0][2]
    view = step(lib, seed, action(view, "buy"))
    check(view[0][2] == "0" and len(rows(view, "S")) == 3 and
          [r[2] for r in rows(view, "H")] == [card], "Purchase did not reach hand")
    view = step(lib, seed, action(view, "play"))
    check([r[2] for r in rows(view, "B")] == [card] and view[0][1] == "1",
          "Played minion missing from the first board")
    return view


def replay(lib, turn, view):
    size, _ = lib.run(Call("lobby_replay", cap=0))
    check(size > 0, f"Turn {turn} has no replay")
    call = Call("lobby_replay", cap=size)
    actual, raw = lib.run(call)
    check(actual == size == len(raw), "Short replay")
    lines = raw.decode("utf-8").splitlines()
    head = lines[0].split("|")
    result = rows(view, "L")
    check(len(head) == 7 and head[:2] == ["R", turn] and len(result) == 1 and
          result[0][1] == turn and result[0][4] == head[6] and
          {"0": "平局", "1": "胜利", "2": "失利"}.get(head[5]) == result[0][3],
          "Replay does not match this fight's outcome")
    check(lines[1:2] == ["F"] and any(line.startswith("U|") for line in lines),
          "Missing frame or minion in combat replay")
    check(lib.run(call) == (actual, raw), "Replay was consumed on the first read")
    return lines.count("F")


def placement(view):
    seats = rows(view, "Z")
    ranks = {int(r[1]): int(r[2]) for r in seats}
    check(view[0][-1] == "1" and len(seats) == 8 and sorted(ranks) == list(range(8))
          and sorted(ranks.values()) == list(range(1, 9)) and ranks[0] == int(view[0][9]),
          "Final placement and eight-seat standings disagree")
    return ranks[0]


def exercise(lib):
    previous = None
    reports = []
    for seed in (722, 720):
        view = step(lib, seed, -4)
        hero = draft(lib, view)
        check(hero != previous, "Second seed repeated the previous opening hero")
        previous = hero
        view = opening(lib, seed, hero, view)
        fights = frames = 0
        for _ in range(300):
            # Explicit actions request combat frames. Automatic policy ticks do not.
            verbs = {r[2] for r in rows(view, "A")}
            if len(rows(view, "B")) >= 7:
                verbs.discard("buy")
            verb = "end" if not fights else next(
                (v for v in ("pick", "play", "buy", "up", "end") if v in verbs), None)
            check(verb in verbs, f"Seed {seed} stalled on turn {view[0][1]}")
            turn = view[0][1]
            view = step(lib, seed, action(view, verb))
            if verb == "end":
                fights += 1
                frames += replay(lib, turn, view)
                check(step(lib, seed, -2) == view, "Reading replay changed the lobby")
                check(view[0][-1] == "1" or int(view[0][1]) == int(turn) + 1,
                      "Explicit end did not advance the turn")
            if view[0][-1] == "1":
                check(verb == "end" and fights > 1, "Missing combat or early terminal state")
                reports.append((seed, fights, frames, placement(view)))
                break
        else:
            raise RuntimeError(f"Seed {seed} failed to finish")
    return reports


def verified_run():
    pair = engine_pair.load()
    path, expected, fixture = pair.resolve("new")
    previous = os.environ.get(CATALOG)
    try:
        os.environ[CATALOG] = str(fixture)
        reports = exercise(Library(path))
    finally:
        if previous is None:
            os.environ.pop(CATALOG, None)
        else:
            os.environ[CATALOG] = previous
    return pair.run, expected, reports


def readback(lines, digest):
    """Ordinary first recruit, one purchase, one placement, end and next recruit.

    Only accept consecutive revisions in a single native table. Transient UI
    frames may precede a complete readback for the same revision.
    """
    marker = "Local session engine verified "
    expected = marker + digest[:12].upper()
    engine = ready = table = submitted = can_act = False
    revision = None
    pending = False
    samples = []
    for line in lines:
        _, tag, message = line.partition(":Local Lobby Preview] ")
        if not tag:
            continue
        message = message.strip()
        if message.startswith(marker):
            check(not engine and message == expected, "Wrong or mixed engine sessions")
            engine = True
        elif engine and message == "Offline lobby bindings ready":
            ready = True
        elif ready and message == "Native table staged":
            check(not table, "First native table did not complete the opening probe")
            table = True
        elif table and message.startswith("Table closed"):
            break
        elif table and message.startswith("Mulligan submit "):
            check(not submitted and message.endswith(" n=1"), "Unexpected hero submission")
            submitted = True
        elif submitted and message.startswith("Game entity="):
            can_act = message == "Game entity=TB_BaconShop local=True friendly=True input=OPTION options=True"
        elif submitted and message.startswith("Option "):
            check(revision is not None and not pending, "Missing readback before option")
            fields = message.split()
            check(len(fields) == 6 and fields[1] == str(revision), "Stale option")
            if len(samples) == 3:
                check(fields[2:] == ["0", "0", "-1", "0"], "Missing explicit end turn")
            else:
                check(fields[2] != "0", "Turn ended before both recruit inputs")
            pending, can_act = True, False
        elif submitted and message.startswith("Table readback "):
            match = re.fullmatch(r"Table readback revision=(\d+) board=True hero=True "
                                 r"gold=(\d+)/(\d+) entities=(\d+)/(\d+) visible=(\d+)", message)
            actionable, can_act = can_act, False
            if not match or not actionable:
                continue
            current, gold, wanted, seen, count, visible = map(int, match.groups())
            if gold != wanted or not (seen == count == visible) or count == 0:
                continue
            if current == revision:
                continue
            check(revision is None or (pending and current == revision + 1), "Skipped native input or revision")
            check(gold == (3, 0, 0, 4)[len(samples)], "Unexpected recruit gold")
            if not samples:
                check(count == 4, "Unexpected opening shop")
            elif len(samples) == 3:
                check(count == 5, "Expected four shop cards and one retained minion")
            revision, pending = current, False
            samples.append((current, gold, visible))
            if len(samples) == 4:
                return samples
    raise RuntimeError(f"Incomplete ordinary opening readback ({len(samples)}/4)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--readback", type=Path, help="Read an ordinary single-minion opening from the adapter log")
    args = parser.parse_args()
    try:
        if args.readback:
            with args.readback.open(encoding="utf-8-sig", errors="replace") as source:
                samples = readback(source, engine_pair.load().new)
            print("Native opening (revision, gold, visible)", samples)
            print("Adapter evidence only. Does not verify animations, draft count or combat outcomes.")
            sys.exit(0)
        receipt, digest, games = verified_run()
    except (ValueError, RuntimeError, IndexError, KeyError, OSError, TypeError) as exc:
        sys.exit(f"Playable check failed: {exc}")
    print(f"Verified new QA engine, run={receipt}, sha256={digest}")
    for seed, fights, frames, rank in games:
        print(f"Seed {seed}: {fights} explicit ends, {frames} replay frames, rank {rank}/8")
    print("Two consecutive games passed on one ABI instance. Client UI and rendering untested.")
