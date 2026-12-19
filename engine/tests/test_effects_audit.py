"""Synthetic counterexamples. Never read a game catalog here."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import effects_audit as audit


def card(key, kind="minion", **kwargs):
    return dict(id=key, kind=kind, keywords=[], reachable=True, golden="", normal="", tier=1,
                name_zh="", name=key, **kwargs)


class Effects(unittest.TestCase):
    def setUp(self):
        self.cards = [card("a"), card("b", "dark_gift"), card("c", "dark_gift")]
        self.cards[0]["keywords"] = ["CHOOSE_ONE"]
        self.layouts = audit.frozen_layouts(
            'const GIFT_LAYOUTS: ("b", "link", [Printed,Spells,Remaining(2),Printed]) fn gift_fields')
        self.rows = [".HOOK|a|choose_one,activate|0", "HOOK|b|on_attach|-1",
                     "HOOK|c|scheduled|-1", "LAYOUT|b|link||17|1|", "LAYOUT|c|"]

    def check(self):
        return audit.validate(self.cards, self.layouts, self.rows)

    def test_free_activation_and_unmapped_gift(self):
        result = list(audit.inventory(self.cards, self.check(), self.layouts, {}, {"a": ["圣盾"]}))
        self.assertIn("圣盾", result[0][6])
        self.assertEqual(len(result), 3)
        self.assertIn("发动", result[0][6])
        self.assertEqual(result[0][7], 0)
        self.assertIn("动态槽", result[1][6])
        self.assertIn("缺映射", result[2][6])

    def test_drop_or_duplicate_any_observation(self):
        for i, line in enumerate(self.rows):
            for variant in [self.rows[:i] + self.rows[i+1:], self.rows + [line]]:
                with self.assertRaises(ValueError):
                    audit.validate(self.cards, self.layouts, variant)

    def test_mutations_fail_even_at_equal_counts(self):
        for old, new in [("link", "other"), ("17|1", "1|17"), ("choose_one,", ""),
                         ("scheduled", "shown"), ("activate|0", "activate|-1")]:
            with self.subTest(old=old), self.assertRaises(ValueError):
                audit.validate(self.cards, self.layouts, [r.replace(old, new) for r in self.rows])

    def test_unreachable_and_unclassified_are_preserved(self):
        self.cards[0].update(reachable=False, text="Activate (2)")
        self.rows[0] = "HOOK|a||-1"
        result = list(audit.inventory(self.cards, self.check(), self.layouts, {}, {"a": []}))
        self.assertIn("抉择差异", result[0][6])
        self.assertIn("缺发动脚本", result[0][6])
        self.assertEqual(result[0][5], "否")

    def test_wrong_pool_alias_and_dropped_status(self):
        rows = ["BASE|a|CLEAVE"]
        for k in audit.STATUS:
            wire = "IMMUNE_WHILE_ATTACKING" if k == "IMMUNE_ATTACKING" else k
            rows.append(f"STATUS|{k}|{wire}|{int(k in audit.BONUS)}")
        self.assertEqual(audit.statuses(self.cards, rows), {"a": ["顺劈"]})
        for variant in [rows[:-1], rows[1:], rows + rows[:1],
                        [r.replace("STEALTH|1", "STEALTH|0") for r in rows],
                        [r.replace("IMMUNE_WHILE_ATTACKING", "IMMUNE") for r in rows]]:
            with self.assertRaises(ValueError):
                audit.statuses(self.cards, variant)

    def test_printed_and_innate_keyword_count_once(self):
        self.cards[0]["keywords"].append("MAGNETIC")
        rows = list(audit.inventory(self.cards, self.check(), self.layouts, {}, {"a": ["磁力"]}))
        self.assertEqual(rows[0][6].split("、").count("磁力"), 1)

    def test_separate_growth_and_application(self):
        refs, sites = audit.scan({"a.rs": b'gem_bonus("a");\nctx.play_gem(0,t);\n'
                                  b'// ctx.buff(t,1,1);\ns.stats.spell_hp += 1;\n'
                                  b'c.spell_buff(m,t,1,1);\nm.max_hp = 3;\n'}, {"a"})
        self.assertEqual(refs["a"], ["a.rs:1"])
        self.assertEqual([s[1] for s in sites], ["宝石成长", "宝石施加", "法术成长", "法术施加", "属性直接写入"])


if __name__ == "__main__":
    unittest.main()
