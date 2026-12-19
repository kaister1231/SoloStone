"""Synthetic JSONL checks. These tests never load a simulator or fixture."""
from collections import Counter
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from effect_stream import audit


def stream(*rows):
    return b"".join(json.dumps(row).encode("ascii") + b"\n" for row in rows)


DAMAGE = dict(seed=722, step=2, event=4, turn=1, phase="Combat", kind="Damage",
              seat=2, zone="Board", actor=5, source=None, target=20, entity=11,
              before=[3, 4, 6, 0, 0, 0], after=[3, -1, 6, 0, 0, 1])
SHIELD = dict(DAMAGE, kind="Shield", before=[3, 4, 6, 3, 2, 0], after=[3, 4, 6, 3, 1, 0])
VENOM = dict(DAMAGE, kind="VenomSpent", before=[3, 4, 6, 3, 0, 0], after=[3, 4, 6, 2, 0, 0])
TEMP = dict(DAMAGE, kind="TempKeyword", before=[3, 4, 6, 1, 0, 0], after=[3, 4, 6, 3, 0, 0])
STATS = dict(DAMAGE, kind="TempStats", actor=0, source=0, after=[5, 6, 8, 0, 0, 0])
BUFF = dict(STATS, kind="Buff", phase="Recruit", zone="Hand", before=[3, 4, 6], after=[5, 6, 8])
HERO = dict(seed=722, step=2, event=7, turn=1, phase="Result", kind="HeroDamage",
            seat=2, source=None, before=[30, 3], after=[30, 0])
REWIND = dict(HERO, event=8, kind="Rewind", before=HERO["after"], after=HERO["before"])
START = dict(seed=722, step=2, event=1, turn=1, phase="Combat", kind="BattleStart", left=2, right=3)
END = dict(START, event=9, phase="Result", kind="BattleEnd", winner=1, damage=7)


class EffectStreamTests(unittest.TestCase):
    def test_full_table_requires_matching_seats_phase_and_transaction(self):
        counts = audit(stream(START, DAMAGE, HERO, REWIND, END), 722, full_table=True)
        self.assertEqual(counts["HeroDamage"], 1)
        for rows in (
            (DAMAGE,),
            (START, dict(DAMAGE, seat=1), END),
            (START, dict(DAMAGE, turn=2), END),
            (START, dict(DAMAGE, phase="Recruit"), END),
            (START, DAMAGE, dict(END, step=3)),
            (dict(BUFF, seat=None),),
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                audit(stream(*rows), 722, full_table=True)

    def test_full_table_rejects_skipped_armor_and_double_shield_consumption(self):
        for hit in (dict(HERO, after=[27, 3]), dict(SHIELD, after=[3, 4, 6, 1, 0, 0])):
            with self.subTest(hit=hit), self.assertRaises(ValueError):
                audit(stream(START, hit, END), 722, full_table=True)

    def reject(self, *rows):
        with self.assertRaises(ValueError):
            audit(stream(*rows), 722)

    def test_multiple_fights_ghost_and_rewind(self):
        data = stream(START, DAMAGE, HERO, REWIND, END,
                      dict(START, step=5, right=None),
                      dict(SHIELD, step=5, seat=None),
                      dict(END, step=5, right=None, winner=2, damage=0))
        self.assertEqual(audit(data, 722), Counter(BattleStart=2, BattleEnd=2, Damage=1,
                                                  HeroDamage=1, Rewind=1, Shield=1))

    def test_different_writes_and_zones(self):
        rows = [BUFF, STATS, dict(STATS, kind="CombatBuff"), dict(STATS, kind="SetStats", zone="Shop"),
                dict(STATS, kind="Aura", zone="Reserve", phase="Result"),
                VENOM, SHIELD, TEMP, dict(TEMP, kind="Keyword", before=TEMP["after"],
                                          temp0=2, temp1=0, bonus0=0, bonus1=2)]
        data = stream(*(dict(row, event=i + 1) for i, row in enumerate(rows)))
        self.assertEqual(audit(data, 722), Counter(row["kind"] for row in rows))

    def test_invalid_wire_format(self):
        for raw in (b"", b"\n", b"{}", b"[]", b"42", b"\xff", stream(BUFF)[:-3],
                    stream(BUFF).replace(b"{", b'{"seed":722,'),
                    stream(DAMAGE).replace(b"null", b"NaN")):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                audit(raw, 722)

    def test_tavern_batch_only_affects_shop_minions(self):
        first = dict(STATS, phase="Recruit", kind="TavernBuff", zone="Shop")
        second = dict(first, event=5, target=21, entity=12)
        self.assertEqual(audit(stream(first, second), 722), Counter(TavernBuff=2))
        self.reject(dict(first, zone="Board"))
        self.reject(dict(first, before=BUFF["before"], after=BUFF["after"]))

    def test_identity_and_types(self):
        for field, value in (("step", False), ("event", 0), ("turn", 0), ("seat", 8),
                             ("source", 65536), ("source", True), ("target", -1),
                             ("entity", 1.0), ("actor", None), ("phase", "Unknown"),
                             ("zone", "Other"), ("kind", []), ("seed", 720)):
            with self.subTest(field=field, value=value):
                self.reject(dict(DAMAGE, **{field: value}))
        self.reject({key: value for key, value in DAMAGE.items() if key != "source"})
        self.reject(dict(HERO, seat=None))

    def test_missing_battle_or_wrong_pair(self):
        for rows in ((START,), (END,), (START, dict(START, event=2, left=4), END),
                     (START, dict(END, turn=2)), (START, dict(END, left=3, right=2)),
                     (dict(START, phase="Result"), END), (START, dict(END, phase="Combat")),
                     (START, dict(END, winner=2)), (START, dict(END, winner=3)),
                     (START, dict(END, damage=-1)), (START, dict(END, winner=False))):
            with self.subTest(rows=rows):
                self.reject(*rows)

    def test_wrong_order_has_line_number(self):
        for second in (DAMAGE, dict(DAMAGE, event=1), dict(DAMAGE, step=1, event=8)):
            with self.assertRaisesRegex(ValueError, "line 2"):
                audit(stream(DAMAGE, second), 722)

    def test_missing_or_misclassified_writes(self):
        for row in (dict(DAMAGE, after=[3, 6, 6, 0, 0, 0]), dict(DAMAGE, after=[3, 1, 6, 0, 0, 2]),
                    dict(SHIELD, after=[3, 3, 6, 3, 1, 0]), dict(SHIELD, after=SHIELD["before"]),
                    dict(VENOM, after=[3, 4, 6, 4, 0, 0]), dict(TEMP, before=TEMP["after"]),
                    dict(TEMP, temp0=1), dict(STATS, after=STATS["before"]),
                    dict(BUFF, phase="Combat"), dict(BUFF, after=[1, True, 0]),
                    dict(BUFF, after=STATS["after"]), dict(BUFF, after=[2**31, 6, 7]),
                    dict(HERO, kind="Rewind"),
                    dict(REWIND, kind="HeroDamage"), dict(HERO, after=HERO["before"])):
            with self.subTest(row=row):
                self.reject(row)


if __name__ == "__main__":
    unittest.main()
