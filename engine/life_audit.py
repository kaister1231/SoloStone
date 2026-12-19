"""Check lifecycle writes against raw combat snapshots. No renderer is observed."""
from collections import Counter, defaultdict
import json

import effect_stream as m5
from effect_stream import _uint

_LIFE = ("Summon", "Death", "Reborn", "Transform", "Magnetic", "Expire",
         "Reveal", "StripKeywords", "SetHealth", "Destroy")
_MOVES = ("Summon", "Death", "Reborn", "Transform")
_REVIEW = ("missing_frame", "frame_gap", "mismatch", "short_lived", "coalesced", "unattributed")


def _state(values):
    # Use the same six-field vector contract as the effect stream.
    m5._states({"before": values, "after": values}, 6)
    return values


def _body(body):
    if body is None:
        return
    if not isinstance(body, dict):
        raise ValueError("invalid lifecycle body")
    _uint(body["card"], "card", 16)
    for key in ("id", "bonus", "temp", "links"):
        _uint(body[key], key)
    for key in ("ta", "th"):
        if type(body[key]) is not int or not -(2**31) <= body[key] < 2**31:
            raise ValueError("invalid temporary stat")
    _state(body["state"])


def _life(row, deaths, arrivals):
    kind, seat = row["kind"], row["seat"]
    if seat is not None:
        _uint(seat, "seat", 3)
    if row["zone"] not in ("Board", "Hand", "Shop", "Reserve"):
        raise ValueError("invalid zone")
    for field, bits in (("source", 16), ("position", 32)):
        if row[field] is not None:
            _uint(row[field], field, bits)
    _uint(row["actor"], "actor")
    _uint(row["target"], "target", minimum=1)
    a, b = row["before"], row["after"]
    _body(a)
    _body(b)
    if (a is None) != (kind in ("Summon", "Reborn")) or (b is None) != (kind == "Death"):
        raise ValueError("wrong lifecycle endpoints")
    if kind == "Death":
        key = seat, a["id"]
        deaths.add(key)
        arrivals.discard(key)
    elif kind in ("Summon", "Reborn"):
        key = seat, b["id"]
        if key in arrivals:
            raise ValueError("duplicate arrival")
        arrivals.add(key)
        if kind == "Reborn":
            origin = seat, row["actor"]
            if not row["actor"] or origin not in deaths:
                raise ValueError("rebirth without a preceding death on that side")
            deaths.remove(origin)
    elif kind in ("Reveal", "StripKeywords", "SetHealth", "Destroy"):
        if (a["id"], a["card"]) != (b["id"], b["card"]):
            raise ValueError("direct write changed identity")
        delta = _changes(row)
        if kind == "Destroy":
            if delta != {5: (0, 1)}:
                raise ValueError("invalid destruction marker")
        elif kind == "SetHealth":
            if not delta or delta.keys() - {1, 2} or b["state"][1:3] != [1, 1]:
                raise ValueError("unexpected direct health write")
        else:
            before, after = delta.get(3, (0, 0))
            mask = 64 if kind == "Reveal" else 1 | 8
            if delta.keys() != {3} or after & ~before or (before ^ after) & ~mask:
                raise ValueError("unexpected direct keyword removal")
    elif kind == "Magnetic":
        if a["id"] != b["id"] or b["links"] <= a["links"]:
            raise ValueError("magnetic attachment missing or host changed")
    elif kind == "Expire":
        if (a["id"], a["card"]) != (b["id"], b["card"]) or all(
                a[k] == b[k] for k in ("state", "temp", "ta", "th")):
            raise ValueError("expiry must change the same entity")
    elif a == b:
        raise ValueError("empty transformation")


def _frame(row, seats):
    index = _uint(row["index"], "frame index")
    boards, states = row["boards"], row.get("states")
    if not isinstance(boards, list) or len(boards) != 2:
        raise ValueError("expected two boards")
    if "states" in row and (not isinstance(states, list) or len(states) != 2):
        raise ValueError("invalid frame states")
    table = {}
    for side, board in enumerate(boards):
        if not isinstance(board, list) or (states is not None and (
                not isinstance(states[side], list) or len(states[side]) != len(board))):
            raise ValueError("frame shape mismatch")
        for position, item in enumerate(board):
            if not isinstance(item, list) or len(item) != 2:
                raise ValueError("invalid entity and card pair")
            key = seats[side], _uint(item[0], "entity")
            if key in table:
                raise ValueError("duplicate entity in frame")
            values = None if states is None else _state(states[side][position])
            table[key] = _uint(item[1], "card", 16), values
    return index, table


def _key(row, field):
    if row["kind"] in _LIFE:
        body = row[field]
        return None if body is None else (row["seat"], body["id"])
    return row["seat"], row["entity"]


def _changes(row):
    a, b = row["before"], row["after"]
    if row["kind"] in _LIFE:
        a, b = a["state"], b["state"]
    return {i: (x, y) for i, (x, y) in enumerate(zip(a, b)) if x != y}


def _state_evidence(key, fields, writes, old, new):
    if key not in old or key not in new or old[key][0] != new[key][0]:
        return "mismatch"
    a, b = old[key][1], new[key][1]
    if not fields or a is None or b is None:
        return "identity_only"
    merged = False
    for field in fields:
        chain = writes[key, field]
        merged |= len(chain) > 1
        if any(left[1] != right[0] for left, right in zip(chain, chain[1:])):
            return "mismatch"
        if (a[field], b[field]) != (chain[0][0], chain[-1][1]):
            return "mismatch"
    return "coalesced" if merged else "state_change"


def _movement_gaps(pending, moves, old, new):
    # A dying unit has no final frame state. A new unit has no initial one.
    # Walk their intermediate writes so a missing hit, summon or stat change
    # cannot be hidden by a later exit within this same interval.
    live = {k: old[k] for k in moves if k in old}
    last, gaps = {}, set()
    for row in pending:
        x, y = _key(row, "before"), _key(row, "after")
        if x not in moves and y not in moves:
            continue
        n = row["event"]
        card = None
        if x is not None:
            prior = live.pop(x, None)
            if prior is None:
                gaps.add(n)
            else:
                card, values = prior
                before = row["before"]
                if row["kind"] in _LIFE:
                    if card != before["card"]:
                        gaps.add(n)
                    before = before["state"]
                if values is not None and values != before:
                    gaps.add(n)
            last[x] = n
        if y is not None:
            if y in live:
                gaps.add(n)
            after = row["after"]
            if row["kind"] in _LIFE:
                card, after = after["card"], after["state"]
            live[y] = card, after
            last[y] = n
    for key, n in last.items():
        if (key in live) != (key in new):
            gaps.add(n)
        elif key in live:
            card, values = new[key]
            if card != live[key][0] or (values is not None and values != live[key][1]):
                gaps.add(n)
    return gaps


def _interval(pending, old, new, record):
    # Use seat and entity together. Board positions shift when other units leave.
    moves = Counter()
    entered, exited = set(), set()
    writes = defaultdict(list)
    for row in pending:
        if row["kind"] in _MOVES:
            x, y = _key(row, "before"), _key(row, "after")
            moves.update({x, y} - {None})
            if x != y:
                entered.add(y)
                exited.add(x)
        else:
            for field, pair in _changes(row).items():
                writes[_key(row, "before"), field].append(pair)

    gaps = _movement_gaps(pending, moves, old, new)
    for row in pending:
        x, y = _key(row, "before"), _key(row, "after")
        key = y or x
        movement = row["kind"] in _MOVES
        if row["event"] in gaps:
            reason = "mismatch"
        elif key in entered and key in exited and key not in old and key not in new:
            reason = "short_lived"
        elif any(moves[k] > int(movement) for k in (x, y)):
            reason = "coalesced"
        elif not movement:
            reason = _state_evidence(key, _changes(row), writes, old, new)
        elif x is None:
            reason = "entered"
        elif y is None:
            reason = "exited"
        elif x == y and old[x][0] == new[y][0]:
            reason = "identity_only"
        else:
            reason = "transformed"
        record(row, reason, key)
    # A changed field without a write must be visible even when the entity
    # stays on the same side and another field has a valid write.
    uncovered = set()
    for key in old.keys() & new.keys():
        if key in moves:
            continue
        a, b = old[key][1], new[key][1]
        if a is not None and b is not None and any(
                x != y and (key, i) not in writes for i, (x, y) in enumerate(zip(a, b))):
            uncovered.add(key)
    return moves, uncovered


def _evidence(rows, counts, suspects):
    start = rows[0]
    seats = start["left"], start["right"]
    previous, old = None, {}
    pending = []

    def record(row, reason, key=None):
        counts[reason] += 1
        if reason in _REVIEW:
            where = {k: row[k] for k in ("seed", "step", "event", "turn", "kind")}
            seat, entity = key or (None, None)
            suspects.append(dict(where, seat=seat, entity=entity, frame0=previous,
                                 frame1=index, reason=reason))

    for row in rows[1:]:
        if row["kind"] == "Frame":
            index, new = _frame(row, seats)
        elif row["kind"] == "BattleEnd":
            index, new = None, {}
        else:
            if row["phase"] == "Combat" and row.get("zone") == "Board":
                pending.append(row)
            continue
        if index is not None and previous is not None and index <= previous:
            raise ValueError("duplicate or reversed frame index")
        if 0 in seats:
            gap = index is not None and index != (0 if previous is None else previous + 1)
            if gap or previous is None or index is None:
                for event in pending:
                    record(event, "frame_gap" if gap else "missing_frame",
                           _key(event, "after") or _key(event, "before"))
                if not pending and (gap or (previous is None and index is None)):
                    record(row, "frame_gap" if gap else "missing_frame")
            else:
                moves, uncovered = _interval(pending, old, new, record)
                for key in old | new:
                    if key not in uncovered and old.get(key, (None,))[0] == new.get(key, (None,))[0]:
                        continue
                    if key not in moves:
                        record(row, "unattributed", key)
        previous, old = index, new
        pending.clear()


def audit(data: bytes, seed: int) -> dict:
    """Validate all seats. Only battles involving seat zero contribute evidence."""
    _uint(seed, "seed", 64)
    counts, evidence, suspects = Counter(), Counter(), []
    legacy, battle, completed = [], [], []
    deaths, arrivals = set(), set()
    previous = (0, 0)
    started = False
    for n, line in enumerate(data.splitlines(), 1):
        try:
            row = json.loads(line.decode("utf-8"), object_pairs_hook=m5._object,
                             parse_constant=m5._constant)
            if not isinstance(row, dict) or _uint(row["seed"], "seed", 64) != seed:
                raise ValueError("invalid seed")
            key = _uint(row["step"], "step", 64, 1), _uint(row["event"], "event", 64, 1)
            if key <= previous:
                raise ValueError("duplicate or out-of-order event")
            started = m5.turn_started(row, started)
            kind = row["kind"]
            if not isinstance(kind, str) or row["phase"] not in ("Recruit", "Combat", "Result"):
                raise ValueError("invalid kind or phase")
            if key[0] != previous[0] or kind in ("BattleStart", "BattleEnd"):
                deaths.clear()
                arrivals.clear()
            previous = key
            if kind in _LIFE or kind == "Frame":
                if (row["phase"] == "Recruit") == bool(battle):
                    raise ValueError("write outside its phase")
                if battle and (row["turn"], row["step"]) != (battle[0]["turn"], battle[0]["step"]):
                    raise ValueError("write outside its battle")
                if kind == "Frame":
                    if row["phase"] != "Combat" or not battle:
                        raise ValueError("frame outside combat")
                else:
                    if (row["seat"] is None and not battle) or (
                            battle and row["seat"] not in (battle[0]["left"], battle[0]["right"])):
                        raise ValueError("unmatched lifecycle seat")
                    _life(row, deaths, arrivals)
            else:
                legacy.append(line)
            if battle or kind == "BattleStart":
                battle.append(row)
                if kind == "BattleEnd":
                    completed.append(battle)
                    battle = []
            counts[kind] += 1
        except (KeyError, ValueError) as exc:
            raise ValueError(f"Lifecycle line {n}: {exc}") from exc
    if not counts:
        raise ValueError("Empty lifecycle stream")
    if legacy:
        m5.audit(b"\n".join(legacy), seed, full_table=True)
    for battle in completed:
        try:
            _evidence(battle, evidence, suspects)
        except (KeyError, ValueError) as exc:
            start = battle[0]
            raise ValueError(f"Battle at step {start['step']} event {start['event']}: {exc}") from exc
    return {"counts": dict(counts), "evidence": dict(evidence), "suspects": suspects}
