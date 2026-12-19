"""Input corpus for the frozen public surface. No candidate decisions or engine internals."""
from random import Random

from abi import Call, CLOCK, COST, RECORDS, LIMIT


def rows(view, tag):
    return [r for r in view if r[0] == tag]


def action(view, key, index=0):
    return int([r[1] for r in rows(view, "A") if r[2] == key][index])


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def boundaries(d):
    d.begin("cold", 722)
    d.step(-2, expected=-1)
    d.ask("board_step", 722, -2, expected=-1)
    d.ask("lobby_pool", expected=-1)
    d.ask("lobby_targets", -1, expected=-1)
    d.ask(COST, "_unknown_", expected=-2)
    d.ask(CLOCK, 7, expected=0)  # valid timer slots are intentionally nondeterministic
    for slot in range(4):
        d.begin(f"draft-{slot}", 851)
        d.step(-4)
        for i in (slot, slot ^ 1, slot ^ 2, slot ^ 3):
            d.step(-10-i, cap=1, expected=-1)
            state = d.step(-10-i)
            for bad in (-10-i, -14, 34):
                d.step(bad, expected=-1)
                check(d.step(-2) == state, "Reroll rejection changed the draft")
        d.step(30 + slot)
        d.step(-10-slot, expected=-1)
    d.begin("interleave", 722)
    table = d.ask("board_step", 720, -1)
    d.step(-4)
    lobby = d.step(30)
    for bad in (-104, -164, -2147483648, 99999):
        d.step(bad, expected=-1)
    for source, dest in ((3, 0), (0, 0), (0, 3)):
        code = int(rows(lobby, "SLOT")[source][3]) - dest
        d.step(code, cap=2, expected=-1)
        d.step(code)
    check(d.step(-2) == lobby, "Slot round trip changed the shop")
    check(d.ask("board_step", 720, -2) == table, "Lobby changed TABLE")
    d.ask("board_step", 720, action(table, "pick"))
    check(d.step(-2) == lobby, "TABLE changed lobby")
    d.step(action(lobby, "roll"), cap=0, expected=-1)
    d.step(action(lobby, "roll"), cap=1, expected=-1)
    d.step(action(lobby, "roll"))
    d.ask("board_step", 731, -1)
    d.step(-2)
    d.ask("lobby_custom", 722, 16, expected=-1)
    d.step(-2)


def fixed(d):
    for seed, tail in [
        (720, [9, 46, 0, 1, 9, 46, 0, 8, 46, 0]),
        (780, [10, 46, 0, 3, 0, 0, 3, 0, 1, 9, 1, 0, 30, 30, 1, 8, 86, 11,
               1, 0, 1, 1, 1, 9, 104, 9, 94, 31, 170, 63, 17, 78, 32, 0]),
    ]:
        d.begin("combat", seed)
        for move in [-1, 30, *tail]:
            state = d.step(move)
            if move == 0:
                for op in RECORDS:
                    size, _ = d.batch([Call(op, cap=0)])
                    check(0 <= size <= LIMIT, "Record size outside ABI test limit")
                    if size:
                        d.ask(op, cap=size-1, expected=size)
                        d.ask(op, cap=size, expected=size)
                d.step(99999, expected=-1)
                check(d.step(-2) == state, "Replay or rejection changed combat result")
    for pos in (0, 1):
        d.begin(f"target-{pos}", 999)
        for move in (-1, 30, 8, 54, 0, 3, 0, 8):
            state = d.step(move)
        for _ in range(2):
            d.ask("lobby_targets", 70 + pos)
        d.ask("lobby_targets", 70 + pos, cap=1, expected=-1)
        check(d.step(-2) == state, "Preview changed the turn")
        d.step(action(d.step(70 + pos), "pick"))
    for purchase in (8, 11):
        d.begin(f"cancel-{purchase}", 383063730)
        for move in (-4, 30, 8, 46, 0, purchase):
            state = d.step(move)
        d.ask("lobby_targets", 4)
        choice = d.step(4)
        check(d.step(action(choice, "cancel")) == state, "Cancelled hand target changed the turn")
        d.step(action(d.step(4), "pick"))
    for seed, picks in ((61001, (1,)), (61003, (0, 0, 0))):
        d.begin("chain", seed)
        d.step(-4)
        state = d.step(30)
        for i in picks:
            state = d.step(action(state, "pick", i))
        check(state[0][1] == "1", "Chained draft did not start turn one")
    d.begin("sigil", 3169066071)
    for move in (-4, 30, 9, 46, 0):
        d.step(move)
    d.begin("custom-shop", 1835367477)
    d.ask("lobby_custom", d.seed, 9)
    for move in (-10, -12, 32):
        state = d.step(move)
    for key in ["up"] * 6 + ["roll"]:
        state = d.step(action(state, key))
    for source, dest in ((3, 6), (5, 1), (6, 2)):
        state = d.step(int(rows(state, "SLOT")[source][3]) - dest)
    d.step(action(state, "roll"))


def settings(d):
    for flags in range(16):
        d.begin(f"flags-{flags}", 722)
        state = d.ask("lobby_custom", d.seed, flags)
        pool = d.ask("lobby_pool")
        d.ask("lobby_pool", cap=1, expected=-1)
        if flags == 1:
            for m in rows(pool, "M"):
                d.batch([Call(COST, (m[2],))])
        dbid = int(pool[1][1])
        d.ask("lobby_grant", dbid, expected=-1)
        state = d.step(action(state, "pick"))
        d.ask("lobby_grant", 0, expected=-1)
        if flags & 4:
            d.ask("lobby_grant", dbid, cap=1, expected=-1)
            for kind in ("M", "S"):
                state = d.ask("lobby_grant", int(rows(pool, kind)[-1][1]))
        else:
            d.ask("lobby_grant", dbid, expected=-1)
        if flags & 8:
            for key in ["up"] * (6 if flags & 1 else 5) + ["buy", "roll", "roll"]:
                state = d.step(action(state, key))
        d.step(action(state, "end"))
    d.begin("normal-after-custom", 722)
    d.step(-4)
    d.step(30)
    d.ask("lobby_grant", dbid, expected=-1)


def game(d, seed, auto):
    # The -3 policy has its own RNG behavior. Also drive complete games with
    # explicit action IDs so that end-turn actually requests a combat replay.
    d.begin("policy" if auto else "explicit", seed)
    rng = Random(seed)
    view = d.step(-1 if auto else -4)
    last_turn, moves = None, 0
    for _ in range(900):
        if view[0][-1] == "1":
            check(1 <= int(view[0][9]) <= 8, "No placement")
            d.games += 1
            return
        if auto:
            view = d.step(-3)
            continue
        if last_turn != view[0][1]:
            last_turn, moves = view[0][1], 0
        menu = {}
        for _, code, key, *_ in rows(view, "A"):
            menu.setdefault(key, []).append(int(code))
        if "pick" in menu:
            verb = "pick"
        elif moves >= 18 and "end" in menu:
            verb = "end"
        else:
            # One draw per verb, independent of the number of legal positions.
            weights = {"play": 25, "mag": 25, "buy": 20, "up": 16, "use": 10, "power": 10,
                       "gift": 12, "roll": 4, "sell": 2, "move": 1, "ice": 2, "end": 4}
            verb = rng.choices(list(menu), weights=[weights.get(k, 1) for k in menu])[0]
        code = rng.choice(menu[verb])
        if verb in ("play", "power", "use"):
            d.ask("lobby_targets", code)
        d.actions[verb] += 1
        view = d.step(code)
        moves += 1
    raise RuntimeError(f"Seed {seed} did not finish within 900 steps")


def exercise(d, seed, count):
    boundaries(d)
    fixed(d)
    settings(d)
    for base in (720, 722, 725, 741, 780, 999):
        game(d, base, auto=True)
    for n in range(seed, seed + count):
        game(d, n, auto=False)
