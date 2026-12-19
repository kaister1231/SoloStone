"""Synthetic checks for lifecycle records and adjacent snapshot evidence."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from life_audit import audit
from trace_lifecycle import compare_effects

A = [2, 5, 5, 0, 0, 0]
B = [2, 2, 5, 0, 0, 0]
C = [2, 1, 5, 0, 0, 0]
D = [4, 5, 5, 0, 0, 0]
START = dict(kind="BattleStart", left=1, right=0)
END = dict(kind="BattleEnd", phase="Result", left=1, right=0, winner=2, damage=0)
BODY = dict(id=7, card=8, state=A, bonus=0, temp=0, ta=0, th=0, links=0)
SUMMON = dict(kind="Summon", seat=0, zone="Board", target=7, source=None, actor=0,
              position=0, before=None, after=BODY)
DEATH = dict(SUMMON, kind="Death", before=BODY, after=None)
REBORN = dict(SUMMON, kind="Reborn", target=9, actor=7, after=dict(BODY, id=9, state=C))
HIT = dict(kind="Damage", seat=0, zone="Board", target=7, source=None, actor=5,
           entity=7, before=A, after=B)


def frame(index, *units):
    return dict(kind="Frame", index=index, boards=[[], [[u["id"], u["card"]] for u in units]],
                states=[[], [u["state"] for u in units]])


def run(*rows):
    lines = []
    for i, item in enumerate(rows):
        row = dict(seed=5, step=1, turn=1, event=i * 2 + 1, phase="Combat")
        row.update(item)
        lines.append(json.dumps(row))
    return audit("\n".join(lines).encode(), 5)


class LifeTests(unittest.TestCase):
    def reject(self, *rows):
        with self.assertRaises(ValueError):
            run(*rows)

    def test_pregame_summons_cannot_reappear_after_play(self):
        initial = dict(SUMMON, phase="Recruit", turn=0)
        self.assertEqual(run(initial)["counts"], {"Summon": 1})
        hand = dict(HIT, kind="Keyword", zone="Hand", turn=0, phase="Recruit",
                    after=[2, 5, 5, 4, 0, 0])
        self.assertEqual(run(initial, hand)["counts"]["Keyword"], 1)
        self.reject(dict(hand, zone="Board"))
        self.reject(START, END, hand)
        self.reject(START, END, initial)
        self.reject(dict(DEATH, turn=0, phase="Recruit"))
        self.reject(START, dict(SUMMON, turn=0), END)

    def test_replay_preserves_every_historical_field_except_offset(self):
        def encode(*rows):
            return b"\n".join(json.dumps({"event": n, **row}).encode()
                              for n, row in enumerate(rows, 1))

        extended = encode(START, frame(0, BODY), dict(HIT, event=5), DEATH, frame(1), END)
        compare_effects(extended, encode(START, dict(HIT, event=2), END), 5)
        for control in (encode(START, END), encode(START, HIT, END, END),
                        encode(START, dict(HIT, actor=0), END), encode(START, END, HIT)):
            with self.assertRaises(ValueError):
                compare_effects(extended, control, 5)

    def test_direct_changes_require_matching_endpoints(self):
        for kind, flag in (("Reveal", 64), ("StripKeywords", 9), ("StripKeywords", 1), ("SetHealth", 0)):
            a = dict(BODY, state=[2, 5, 5, flag, 0, 0])
            b = BODY if flag else dict(BODY, state=[2, 1, 1, 0, 0, 0])
            row = dict(SUMMON, kind=kind, before=a, after=b)
            with self.subTest(kind=kind):
                self.assertEqual(run(START, frame(0, a), row, frame(1, b), END)["evidence"],
                                 {"state_change": 1})
                self.assertEqual(run(START, frame(0, a), frame(1, b), END)["evidence"],
                                 {"unattributed": 1})
                self.reject(START, dict(row, before=b, after=a), END)

    def test_an_accounted_hit_cannot_explain_unrelated_changes(self):
        end = dict(BODY, state=[2, 2, 5, 8, 0, 0])
        r = run(START, frame(0, BODY), HIT, frame(1, end), END)
        self.assertEqual(r["evidence"], {"state_change": 1, "unattributed": 1})
        self.assertEqual(r["suspects"][0]["entity"], 7)

    def test_matching_endpoints_cannot_hide_a_gap_between_hits(self):
        second = dict(HIT, before=[2, 3, 5, 0, 0, 0], after=C)
        r = run(START, frame(0, BODY), HIT, second, frame(1, dict(BODY, state=C)), END)
        self.assertEqual(r["evidence"], {"mismatch": 2})

    def test_entry_death_rebirth_transform(self):
        change = dict(SUMMON, kind="Transform", before=REBORN["after"],
                      after=dict(BODY, id=9, card=22))
        report = run(START, frame(0), SUMMON, frame(1, BODY), DEATH, REBORN,
                     frame(2, REBORN["after"]), change, frame(3, change["after"]), END)
        self.assertEqual(report["evidence"], {"entered": 2, "exited": 1, "transformed": 1})
        self.assertEqual(report["suspects"], [])
        self.assertEqual(report["counts"]["Frame"], 4)
        json.dumps(report)

    def test_malformed_lifecycle(self):
        for row in (dict(SUMMON, before=BODY), dict(DEATH, before=None), REBORN,
                    dict(SUMMON, seat=5), dict(SUMMON, actor=True), dict(SUMMON, position=-1),
                    dict(SUMMON, after=dict(BODY, state=A[:5])),
                    dict(SUMMON, after=dict(BODY, temp=-1)),
                    dict(SUMMON, kind="Transform", before=BODY)):
            with self.subTest(row=row):
                self.reject(START, row, END)
        self.reject(START, DEATH, dict(SUMMON, target=9, after=REBORN["after"]), REBORN, END)
        self.reject(START, DEATH, END, START, REBORN, END)
        self.reject(START, DEATH, dict(REBORN, seat=1), END)

    def test_recruit_writes(self):
        merge = dict(SUMMON, kind="Magnetic", phase="Recruit", before=BODY,
                     after=dict(BODY, links=1))
        expire = dict(merge, kind="Expire", before=dict(BODY, temp=2), after=BODY)
        self.assertEqual(run(merge, expire)["evidence"], {})
        self.reject(dict(merge, after=BODY))
        self.reject(dict(merge, after=dict(BODY, id=20, links=2)))
        self.reject(dict(expire, before=BODY))
        self.reject(dict(expire, before=dict(BODY, links=2)))

    def test_raw_frames_only_support_identity(self):
        old = dict(kind="Frame", index=0, boards=[[], [[7, 8]]])
        self.assertEqual(run(START, old, HIT, dict(old, index=1), END)["evidence"],
                         {"identity_only": 1})
        report = run(START, frame(0), SUMMON, DEATH, frame(1), END)
        self.assertEqual(report["evidence"], {"short_lived": 2})
        self.assertEqual(report["suspects"][0]["entity"], 7)

    def test_missing_change_before_a_same_interval_death(self):
        one = dict(BODY, state=[2, 1, 1, 0, 0, 0])
        dead = dict(BODY, state=[2, -2, 1, 0, 0, 0])
        weaken = dict(SUMMON, kind="SetHealth", before=BODY, after=one)
        hit = dict(HIT, before=one["state"], after=dead["state"])
        death = dict(DEATH, before=dead)
        good = run(START, frame(0, BODY), weaken, hit, death, frame(1), END)
        self.assertEqual(good["evidence"], {"coalesced": 2, "exited": 1})
        for writes in ((hit, death), (weaken, death), (death,)):
            bad = run(START, frame(0, BODY), *writes, frame(1), END)
            self.assertEqual(bad["evidence"]["mismatch"], 1)

    def test_destruction_without_a_hit(self):
        destroyed = dict(BODY, state=[2, 5, 5, 0, 0, 1])
        mark = dict(SUMMON, kind="Destroy", before=BODY, after=destroyed)
        death = dict(DEATH, before=destroyed)
        good = run(START, frame(0, BODY), mark, death, frame(1), END)
        self.assertEqual(good["evidence"], {"coalesced": 1, "exited": 1})
        bad = run(START, frame(0, BODY), death, frame(1), END)
        self.assertEqual(bad["evidence"], {"mismatch": 1})
        self.reject(START, dict(mark, after=BODY), END)

    def test_only_local_fights_supply_evidence(self):
        report = run(dict(START, right=None), dict(SUMMON, seat=None), dict(END, right=None),
                     START, SUMMON, END)
        self.assertEqual(report["counts"]["Summon"], 2)
        self.assertEqual(report["evidence"], {"missing_frame": 1})
        self.assertEqual(report["suspects"][0]["seat"], 0)
        self.assertEqual(run(START, END)["evidence"], {"missing_frame": 1})
        self.assertEqual(run(START, frame(0), frame(2), END)["evidence"], {"frame_gap": 1})

    def test_state_fields_and_merged_damage(self):
        # Only attack changes in the buff. Only health changes in the hit.
        buff = dict(HIT, kind="CombatBuff", after=D)
        hit = dict(HIT, before=D, after=[4, 2, 5, 0, 0, 0])
        report = run(START, frame(0, BODY), buff, hit, frame(1, dict(BODY, state=hit["after"])), END)
        self.assertEqual(report["evidence"], {"state_change": 2})
        report = run(START, frame(0, BODY), HIT, dict(HIT, before=B, after=C),
                     frame(1, dict(BODY, state=C)), END)
        self.assertEqual(report["evidence"], {"coalesced": 2})
        report = run(START, frame(0, BODY), HIT, frame(1, BODY), END)
        self.assertEqual(report["evidence"], {"mismatch": 1})
        self.assertEqual(report["suspects"][0]["frame1"], 1)

    def test_shield_and_unattributed_changes(self):
        before = [2, 5, 5, 2, 1, 0]
        loss = dict(HIT, kind="Shield", before=before, after=A)
        report = run(START, frame(0, dict(BODY, state=before)), loss, frame(1, BODY), END)
        self.assertEqual(report["evidence"], {"state_change": 1})
        self.assertEqual(run(START, frame(0), frame(1, BODY), END)["evidence"], {"unattributed": 1})

    def test_opposing_writes_merge_and_bad_net_change_is_flagged(self):
        gain = dict(HIT, kind="CombatBuff", after=D)
        loss = dict(gain, before=D, after=A)
        merged = run(START, frame(0, BODY), gain, loss, frame(1, BODY), END)
        self.assertEqual(merged["evidence"], {"coalesced": 2})
        wrong = run(START, frame(0, BODY), gain, loss, frame(1, dict(BODY, state=D)), END)
        self.assertEqual(wrong["evidence"], {"mismatch": 2})

    def test_no_evidence_leaks_between_battles_or_sides(self):
        other = dict(frame(0), boards=[[[7, 8]], []], states=[[A], []])
        report = run(START, other, HIT, dict(other, index=1), END, START, SUMMON, END)
        self.assertEqual(report["evidence"], {"mismatch": 1, "missing_frame": 1})
        self.assertEqual([item["event"] for item in report["suspects"]], [5, 13])

    def test_frame_integrity_and_order(self):
        for row in (dict(frame(0), index=True), dict(frame(0), boards=[[]]),
                    dict(frame(0), phase="Recruit"), frame(0, BODY, BODY),
                    dict(frame(0, BODY), states=[[], []]), frame(0, dict(BODY, state=[])),
                    dict(frame(0), seed=1), dict(frame(0), turn=2)):
            with self.subTest(row=row):
                self.reject(START, row, END)
        self.reject(frame(0))
        self.reject(START, frame(0), frame(0), END)
        self.reject(START, frame(0), dict(HIT, event=3), END)
        self.reject(START, frame(0), dict(HIT, after=A), END)
        self.reject(START, frame(0), dict(HIT, entity=[]), frame(1), END)
        self.reject(START, dict(END, step=2))


if __name__ == "__main__":
    unittest.main()
