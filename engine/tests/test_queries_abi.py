"""Independent read-only query and practice reset checks for two trusted ABI v1 builds."""
import argparse
from pathlib import Path

from abi import Call, CLOCK, LIMIT, RECORDS, engines
from compare import Difference, Driver, verify_reference
from scenarios import action, check, rows


def records(d):
    return tuple(d.batch([Call(op, cap=LIMIT)]) for op in RECORDS)


def timings(d):
    # Keep the engines separate. Durations vary by process but an inspection
    # must retain all seven values from that process's last publication.
    return d.exchange([Call(CLOCK, (i,)) for i in range(7)])


def preview(d):
    def run(watch):
        d.begin("preview" if watch else "control", 780)
        for move in (-1, 30, 10, 46, 0):
            state = d.step(move)
        before = records(d)
        check(all(raw for _, raw in before), "Expected three populated combat records")
        if watch:
            # The choice index is global, but the displayed position restarts per zone.
            expected = b"B|0|0\nS|0|1\nS|1|2\nS|2|3\n"
            target = Call("lobby_targets", (46,), len(expected))
            times = timings(d)
            size, pool = d.batch([Call("lobby_pool")])
            check(size > 1 and pool, "Pool is empty")
            for _ in range(2):
                d.ask("lobby_targets", action(state, "roll"), cap=1, expected=0)
                for code in (-1, 99999):
                    d.ask("lobby_targets", code, expected=-1)
                for cap in (0, len(expected) - 1):
                    d.ask("lobby_targets", 46, cap=cap, expected=-1)
                check(d.batch([target]) == (len(expected), expected), "Mixed zone mapping changed")
                check(records(d) == before, "Target query changed combat records")
                check(timings(d) == times, "Target query changed committed timings")
                d.ask("lobby_pool", cap=size - 1, expected=-1)
                check(d.batch([Call("lobby_pool", cap=size)]) == (size, pool), "Pool read changed")
                check(records(d) == before, "Pool query changed combat records")
                check(timings(d) == times, "Pool query changed committed timings")
                check(d.step(-2) == state and records(d) == before, "Read changed state or records")
                check(timings(d) == times, "Read replaced committed timings")
        # Refresh consumes random draws. End-turn then repopulates all three records.
        return [(d.step(move), records(d)) for move in (1, 0)]

    check(run(False) == run(True), "Queries changed the next refresh or combat")


def positions(d):
    for pos in (0, 1):
        d.begin(f"insert-{pos}", 999)
        for move in (-1, 30, 8, 54, 0, 3, 0, 8):
            state = d.step(move)
        original, = rows(state, "B")
        for code in (70 + pos, 71 - pos, 70 + pos):
            check(d.ask("lobby_targets", code) == [["B", "0", "0"]], "Original position lost")
        resolved = d.step(action(d.step(70 + pos), "pick"))
        board = rows(resolved, "B")
        check(len(board) == 2 and board[1-pos][2] == original[2] and board[pos][2] != original[2],
              "Preview or insertion moved the wrong entity")

    d.begin("hand", 383063730)
    for move in (-4, 30, 8, 46, 0, 11):
        state = d.step(move)
    check(d.ask("lobby_targets", 4) == [["H", "0", "0"]], "Hand mapping changed")
    check(d.step(action(d.step(4), "cancel")) == state, "Cancel changed the hand")


def settings(d):
    d.begin("ordinary", 722)
    draft = d.step(-4)
    pool = d.ask("lobby_pool")
    grant = int(pool[1][1])
    ordinary = d.step(30)
    combat = d.step(0), records(d)
    check(ordinary[0][2] == "3" and ordinary[0][4:6] != combat[0][0][4:6],
          "Control must spend health or armor in the first combat")
    check(max(int(r[3]) for r in pool[1:]) == 6, "Wrong control tier")

    for reset in ("custom-zero", "ordinary-start"):
        d.begin(reset, 722)
        d.ask("lobby_custom", d.seed, 15)
        expanded = d.ask("lobby_pool")
        check(max(int(r[3]) for r in expanded[1:]) == 7, "Tier setting not active")
        active = d.step(30)
        check(active[0][2] == "99", "Gold setting not active")
        next_turn = d.step(0)
        check(next_turn[0][4:6] == active[0][4:6], "Health setting not active")
        hand = rows(d.ask("lobby_grant", grant), "H")
        check(len(hand) == len(rows(next_turn, "H")) + 1 and hand[-1][2] == pool[1][2],
              "Grant did not append the requested instance")

        start = d.ask("lobby_custom", d.seed, 0) if reset == "custom-zero" else d.step(-4)
        check(start == draft and d.ask("lobby_pool") == pool, "Draft or pool leaked across reset")
        check(d.step(30) == ordinary, "Initial state leaked across reset")
        d.ask("lobby_grant", grant, expected=-1)
        check(d.step(-2) == ordinary, "Rejected grant changed the hand")
        check((d.step(0), records(d)) == combat, "Reset changed combat or its records")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    d = None
    try:
        old, new = (p.resolve(strict=True) for p in (args.reference, args.candidate))
        verify_reference(old)
        with engines(old, new, 30) as exchange:
            d = Driver(exchange, {})
            preview(d)
            positions(d)
            settings(d)
        print(f"Query checks OK: {d.calls['lobby_targets']} previews, "
              f"{d.calls['lobby_pool']} pool reads, {d.total} paired calls, timing stability checked separately")
    except Difference:
        raise SystemExit(f"ABI mismatch in {d.case} at call {d.total}") from None
    except (Exception, SystemExit) as error:
        where = f"{d.case} at call {d.total}" if d else "setup"
        detail = str(error) if isinstance(error, RuntimeError) else type(error).__name__
        raise SystemExit(f"Query checks failed in {where}: {detail}") from None


if __name__ == "__main__":
    main()
