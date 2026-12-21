"""Drive the standalone preview across fresh lobbies. Only local, already verified inputs."""
from pathlib import Path
from collections import Counter
import argparse
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "native"))
from check_playable import step, placement
from abi import Call
from test_host import session, check


def persistent_rows(rows):
    # projection::encode appends the one-shot FEEDS buffer to the delivered view.
    # A subsequent Read must contain exactly the persistent prefix, with no repeats.
    end = len(rows)
    while end and rows[end - 1][0] in ("WHEEL", "SIGIL", "FEED", "TRIGGER_SHOP"):
        end -= 1
    return rows[:end]


def run(binary, catalog, count):
    total = Counter()
    season_ids = set()
    shop_ids = set()
    seen_by_mode = Counter()
    env = {k: v for k, v in os.environ.items() if k.upper() in
           ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "LANG", "LC_ALL")}
    for first in range(0, count, 16):
        with session([binary, "--catalog", catalog], env, binary.parent) as host:
            for ix in range(first, min(first + 16, count)):
                seed = 73000 + ix
                for flags in (0, 1):
                    label = f"seed={seed} flags={flags}"
                    size, raw = host.run(Call("lobby_custom", (seed, flags)))
                    check(size == len(raw) and raw.startswith(b"M|0|"), f"draft {label}")
                    check(host.run(Call("lobby_replay", cap=0)) == (0, b""), f"old replay {label}")
                    turn = 0
                    view = [line.split("|") for line in raw.decode("utf8").splitlines()]
                    seen = False
                    for _ in range(2048):
                        for r in view:
                            if r[0] in ("B", "S", "H") and (r[2].startswith("BG37_") or r[2] == "BG36_305"):
                                season_ids.add(r[2])
                                if r[0] == "S":
                                    check(not r[2].endswith("_G") and r[2] != "BG36_305",
                                          f"generated card in ordinary shop {label}")
                                    shop_ids.add(r[2])
                                seen = True
                        # Only explicit actions request replay frames from the native bridge.
                        choices = [r for r in view if r[0] == "A"]
                        check(choices, f"no actions {label} turn={turn}")
                        full = sum(r[0] == "B" for r in view) >= 7
                        priority = ("pick", "play", "up", "end") if full else ("pick", "play", "buy", "up", "end")
                        move = next((r for verb in priority for r in choices if r[2] == verb), choices[0])
                        view = step(host, seed, int(move[1]))
                        now = int(view[0][1])
                        done = view[0][-1] == "1"
                        if turn and (now != turn or done):
                            needed, _ = host.run(Call("lobby_replay", cap=0))
                            check(needed > 0, f"missing replay {label} turn={turn}")
                            size, replay = host.run(Call("lobby_replay", cap=needed))
                            head = replay.split(b"\n", 1)[0].split(b"|")
                            check(size == needed == len(replay) and len(head) == 7 and head[0] == b"R"
                                  and int(head[1]) == turn, f"missing or stale replay {label} turn={turn}")
                            outcomes = [row for row in view if row[0] == "L"]
                            result = {b"0": "平局", b"1": "胜利", b"2": "失利"}.get(head[5])
                            check(len(outcomes) == 1 and outcomes[0][1] == str(turn)
                                  and outcomes[0][3] == result and outcomes[0][4] == head[6].decode(),
                                  f"replay does not match settlement {label} turn={turn}")
                            check(replay.splitlines()[1:2] == [b"F"], f"missing frame {label} turn={turn}")
                            stable = persistent_rows(view)
                            check(step(host, seed, -2) == stable, f"replay changed state {label} turn={turn}")
                            if len(stable) != len(view):
                                check(step(host, seed, -2) == stable, f"event repeated {label} turn={turn}")
                                total["one_shot_rows"] += len(view) - len(stable)
                            total["fights"] += 1
                            total["frames"] += replay.splitlines().count(b"F")
                            total["resilient_replays"] += b"RESILIENT" in replay
                        if done:
                            placement(view)
                            seen_by_mode[flags] += int(seen)
                            total["seven" if flags else "regular"] += 1
                            break
                        turn = now
                    else:
                        raise RuntimeError(f"did not finish {label}")
    check(total["regular"] == total["seven"] == count, "missing standings")
    check(all(seen_by_mode[k] > 0 for k in (0, 1)) or count < 16, "preview additions absent")
    return dict(total, new_ids_observed=len(season_ids), new_ids_in_shop=sorted(shop_ids),
                regular_with_additions=seen_by_mode[0], seven_with_additions=seen_by_mode[1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--seeds", type=int, default=64)
    args = parser.parse_args()
    if not 1 <= args.seeds <= 1000:
        parser.error("expected 1 to 1000 seeds")
    print(run(args.binary.resolve(), args.catalog.resolve(), args.seeds))
