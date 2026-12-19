"""Validate committed QA effects in order, independently of the provider or renderer."""
from collections import Counter
import json


_STATS = ("Buff", "CombatBuff", "TavernBuff", "TempStats", "SetStats", "Aura")
_KEYWORDS = ("Keyword", "TempKeyword")
_MINIONS = _STATS + _KEYWORDS + ("Damage", "Shield", "VenomSpent")


def _object(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("duplicate JSON key")
    return row


def _constant(_):
    raise ValueError("non-finite JSON number")


def _uint(value, name, bits=32, minimum=0):
    # JSON booleans compare equal to the integers 0 and 1 in Python.
    if type(value) is not int or not minimum <= value < 2**bits:
        raise ValueError(f"invalid {name}")
    return value


def _states(row, size):
    for name in ("before", "after"):
        values = row[name]
        if (not isinstance(values, list) or len(values) != size
                or any(type(x) is not int for x in values)):
            raise ValueError(f"invalid {name} vector")
        if any(not -(2**31) <= x < 2**31 for x in values[:3]):
            raise ValueError(f"out-of-range {name} stats")
        if size == 6:
            _uint(values[3], "keyword mask")
            _uint(values[4], "shield charges", 8)
            _uint(values[5], "destroyed flag", 1)
    return row["before"], row["after"]


def _minion(row, kind):
    if row["seat"] is not None:
        _uint(row["seat"], "seat", 3)
    if row["zone"] not in ("Board", "Hand", "Shop", "Reserve"):
        raise ValueError("unknown zone")
    _uint(row["actor"], "actor")
    _uint(row["target"], "target", minimum=1)
    _uint(row["entity"], "entity")
    a, b = _states(row, 3 if kind == "Buff" else 6)
    if kind in _STATS:
        if a[:3] == b[:3] or a[3:] != b[3:]:
            raise ValueError("expected an effective stat write")
        if kind == "TavernBuff" and row["zone"] != "Shop":
            raise ValueError("tavern buff outside shop")
        if ((kind == "Buff" and row["phase"] != "Recruit")
                or (kind == "CombatBuff" and row["phase"] != "Combat")):
            raise ValueError("wrong buff phase")
    elif kind in _KEYWORDS:
        # A temporary keyword can become permanent without changing the visible mask.
        changed = a[3:5] != b[3:5]
        for prefix in ("bonus", "temp"):
            old, new = prefix + "0", prefix + "1"
            if old in row or new in row:
                changed |= _uint(row[old], old) != _uint(row[new], new)
        if not changed or a[:3] != b[:3] or a[5] != b[5]:
            raise ValueError("expected an effective keyword write")
    elif kind == "Damage":
        if b[1] >= a[1] or b[0] != a[0] or b[2:5] != a[2:5] or b[5] < a[5]:
            raise ValueError("damage must reduce health")
    elif kind == "Shield":
        if b[4] >= a[4] or a[:3] != b[:3] or a[5] != b[5] or b[3] & ~a[3]:
            raise ValueError("shield must lose charges without losing health")
    elif kind == "VenomSpent":
        if a[:3] != b[:3] or a[4:] != b[4:] or a[3] == b[3] or b[3] & ~a[3]:
            raise ValueError("expected a keyword removal")


def _write(row, kind):
    if row["source"] is not None:
        _uint(row["source"], "source", 16)
    if kind in _MINIONS:
        _minion(row, kind)
    elif kind in ("HeroDamage", "Rewind"):
        _uint(row["seat"], "seat", 3)
        before, after = _states(row, 2)
        delta = sum(after) - sum(before)
        if (kind == "HeroDamage" and delta >= 0) or (kind == "Rewind" and delta <= 0):
            raise ValueError("unexpected hero health and armor change")
    else:
        raise ValueError("unknown effect kind")


def _battle(row, active):
    left, right = row["left"], row["right"]
    _uint(left, "left seat", 3)
    if right is not None:
        _uint(right, "right seat", 3)
        if right == left:
            raise ValueError("duplicate battle seat")
    pair = (row["turn"], left, right)
    if row["kind"] == "BattleStart":
        if active is not None or row["phase"] != "Combat":
            raise ValueError("overlapping battle or invalid start phase")
        return pair
    if active != pair or row["phase"] != "Result":
        raise ValueError("unmatched battle end or invalid result phase")
    winner = _uint(row["winner"], "winner", 2)
    # Nominal damage can differ from the actual hero write, e.g. after prevention.
    damage = _uint(row["damage"], "result damage")
    if winner > 2 or (winner == 2 and damage):
        raise ValueError("invalid battle outcome")
    return None


def turn_started(row, started):
    # Selections can apply a starting summon or hand keyword before turn one.
    # Never accept a turn-zero write once any numbered turn has been observed.
    if _uint(row["turn"], "turn"):
        return True
    if (started or row["phase"] != "Recruit" or row.get("seat") is None
            or (row["kind"], row.get("zone")) not in (("Summon", "Board"), ("Keyword", "Hand"))):
        raise ValueError("invalid pregame write")
    return False


def audit(data: bytes, seed: int, *, full_table=False) -> Counter:
    """Count writes and battle boundaries. Event offsets may skip non-effect records."""
    _uint(seed, "seed", 64)
    counts = Counter()
    previous = (0, 0)
    active = None
    started_at = None
    started = False
    for n, line in enumerate(data.splitlines(), 1):
        try:
            row = json.loads(line.decode("utf-8"), object_pairs_hook=_object, parse_constant=_constant)
            if not isinstance(row, dict) or _uint(row["seed"], "seed", 64) != seed:
                raise ValueError("expected an object matching this seed")
            key = (_uint(row["step"], "step", 64, 1), _uint(row["event"], "event", 64, 1))
            if key <= previous:
                raise ValueError("duplicate or out-of-order event")
            previous = key
            started = turn_started(row, started)
            if row["phase"] not in ("Recruit", "Combat", "Result"):
                raise ValueError("unknown phase")
            kind = row["kind"]
            if kind in ("BattleStart", "BattleEnd"):
                active = _battle(row, active)
                if kind == "BattleStart":
                    started_at = row["step"]
                elif full_table and row["step"] != started_at:
                    raise ValueError("battle split across transactions")
            else:
                _write(row, kind)
                if full_table:
                    if (row["phase"] == "Recruit") != (active is None):
                        raise ValueError("write outside its phase")
                    if active and (row["turn"] != active[0] or row["seat"] not in active[1:]):
                        raise ValueError("write outside active matchup")
                    if row["seat"] is None and not active:
                        raise ValueError("unowned recruit write")
                    if kind == "Shield" and row["before"][4] - row["after"][4] != 1:
                        raise ValueError("one hit must consume exactly one shield charge")
                    if kind == "HeroDamage":
                        hp, armor = row["before"]
                        left, remaining = row["after"]
                        if remaining < 0 or remaining > armor or left > hp or (remaining and left < hp):
                            raise ValueError("hero damage must spend armor first")
            counts[kind] += 1
        except (KeyError, ValueError) as exc:
            raise ValueError(f"Effect line {n}: {exc}") from exc
    if active is not None:
        raise ValueError(f"Unclosed battle on turn {active[0]}")
    if not counts:
        raise ValueError("Empty effect stream")
    return counts
