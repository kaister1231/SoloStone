"""Supplemental ABI checks for draft reserves and shop instances. No saved game data."""
import argparse
from itertools import permutations, product
from pathlib import Path
import sys

from abi import engines
from compare import Difference, Driver, verify_reference
from scenarios import action, check, rows


def indexed(view, tag, size):
    items = rows(view, tag)
    check([int(r[1]) for r in items] == list(range(size)), f"Unexpected {tag} slots")
    return [tuple(r[2:]) for r in items]


def reject(d, view, code, **kwargs):
    d.step(code, expected=-1, **kwargs)
    check(d.step(-2) == view, "Rejected request changed the snapshot")


def offers(view):
    return list(zip(indexed(view, "C", 4), indexed(view, "Q", 4)))


def draft(d):
    d.begin("draft", 851)
    initial = d.step(-4)
    first = offers(initial)
    # Q ends with the numeric identity. Display names can collide.
    visible = {info[-1] for _, info in first}
    check(len(visible) == 4, "Non-unique opening")
    reject(d, initial, -100)
    replacements = {}
    for count, order in enumerate(permutations(range(4)), 1):
        d.begin(f"draft-{count}", 851)
        view = d.step(-4)
        check(view == initial, "Restart changed the draft")
        current = first.copy()
        for slot in order:
            code = -10 - slot
            reject(d, view, code, cap=1)
            view = d.step(code)
            after = offers(view)
            replacement = replacements.setdefault(slot, after[slot])
            current[slot] = replacement
            check(after == current, "Wrong reserve or unrelated slot changed")
            check(replacement[1][-1] not in visible, "Reserve reused an opening offer")
            reject(d, view, code)
        check(len({info[-1] for _, info in current}) == 4, "Repeated reserve")
        slot = order[0]
        chosen = d.step(30 + slot)
        check(rows(chosen, "I")[0][2] == current[slot][0][0], "Wrong replacement selected")
        reject(d, chosen, -10 - slot)
    d.begin("two-offer", 851)
    normal = d.step(-1)
    table = d.ask("board_step", d.seed, -1)
    for code in range(-13, -9):
        reject(d, normal, code)
        d.ask("board_step", d.seed, code, expected=-1)
        check(d.ask("board_step", d.seed, -2) == table, "TABLE accepted a reroll")
    return count


def inventory(view):
    size = 4
    slots = indexed(view, "SLOT", size)
    check(len({sid for sid, _ in slots}) == size, "Non-unique shop instance")
    items = indexed(view, "S", size)
    extras = {int(r[1]): tuple(r[2:]) for r in rows(view, "EXTRA")}
    return [(sid, items[i], extras.get(i)) for i, (sid, _) in enumerate(slots)]


def move(d, view, src, dst):
    code = int(rows(view, "SLOT")[src][3]) - dst
    reject(d, view, code, cap=1)
    expected = inventory(view)
    expected.insert(dst, expected.pop(src))
    result = d.step(code)
    check(inventory(result) == expected, "Shop instance, price, freeze or metadata drift")
    check(rows(result, "M") == rows(view, "M"), "Moving changed player state")
    return result


def shop(d):
    def open_shop():
        d.step(-4)
        return d.step(30)

    d.begin("shop-control", 722)
    initial = open_shop()
    refresh = d.step(action(initial, "roll"))
    buys = 0
    for count, (src, dst) in enumerate(product(range(4), repeat=2), 1):
        d.begin(f"shop-{src}-{dst}", 722)
        view = open_shop()
        reject(d, view, int(rows(view, "SLOT")[src][3]) - 4)
        moved = move(d, view, src, dst)
        restored = move(d, moved, dst, src)
        check(restored == initial, "Inverse move failed")
        check(d.step(action(restored, "roll")) == refresh, "Next refresh changed")

        view = open_shop()
        frozen = d.step(action(view, "ice"))
        check(inventory(frozen) != inventory(view), "Freeze was not observable")
        moved = move(d, frozen, src, dst)
        target = inventory(frozen)[src][0]
        buy = [int(r[1]) for r in rows(moved, "A") if r[2] == "buy" and int(r[3]) == dst]
        check(len(buy) == 1, "Expected one purchase action for the moved instance")
        remaining = [r[2] for r in rows(d.step(buy[0]), "SLOT")]
        expected = [sid for sid, _, _ in inventory(frozen) if sid != target]
        check(remaining == expected, "Purchase removed the wrong instance or reordered the shop")
        buys += 1
    return count, buys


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
            drafts = draft(d)
            moves, buys = shop(d)
        print(f"Slot checks OK: {drafts} draft orders, {moves} moves, {buys} purchases, {d.total} calls")
    except Difference:
        raise SystemExit(f"ABI mismatch in {d.case} at call {d.total}") from None
    except (Exception, SystemExit) as error:
        where = f"{d.case} at call {d.total}" if d else "setup"
        detail = str(error) if isinstance(error, RuntimeError) else type(error).__name__
        raise SystemExit(f"Slot checks failed in {where}: {detail}") from None


if __name__ == "__main__":
    main()
