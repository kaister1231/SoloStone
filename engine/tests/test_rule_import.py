"""Synthetic inputs for the one-time compatibility import. No catalog needed."""
from hashlib import sha256
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rule_import import convert, link_previews, lower, migrate


class ImportTests(unittest.TestCase):
    def test_frozen_primitive_order_and_content(self):
        fixture = Path(__file__).resolve().parents[1] / "core/tests/reference.rules"
        rows = fixture.read_text(encoding="ascii")
        self.assertEqual(len(rows.splitlines()), 126)
        self.assertEqual(sha256(rows.encode("ascii")).hexdigest(),
                         "00932e909a97ca9a0abc4a82cbf5f08cd09475620f41322066b6f916057f71c7")

    def test_hooks_keep_order_and_bindings(self):
        source = """    battlecry: Some(|c, me, _| give_n(c, me.side, FIRST, 2 * me.g() as usize)),
    deathrattle: Some(|c, me| summon_n(c, me, local::SECOND, 2, me.golden)),
    on_sell: Some(|c, me| give_n(c, me.side, "fake", 1)),
    end_of_turn: Some(|c, me| c.buff(me.eid, 0, me.g())),
"""
        output, sites = lower(source, first=11)
        self.assertEqual(sites, [("battlecry", "give 2/4"), ("deathrattle", "summon 2 match"),
                                 ("on_sell", "give 1"), ("end_of_turn", "self 0 1/2")])
        live, test, recording = output.split('#[cfg(feature = "rule-checks")]')
        for i, (field, _) in enumerate(sites, 11):
            line = live.splitlines()[i-11]
            self.assertIn(field + ": Some(", line)
            self.assertIn(f"::fire(c, me, 0, {i})", line)
        self.assertIn('("give 2/4", Some(FIRST))', live)
        self.assertIn('("summon 2 match", Some(local::SECOND))', live)
        self.assertNotIn("give_n(", live)
        self.assertIn("give_n(c, me.side, FIRST, 2 * me.g() as usize)", test)
        self.assertIn("give_n(c, me.side, FIRST, 2 * me.g() as usize)", recording)
        self.assertNotIn("::fire(", recording)

    def test_amounts_and_destinations(self):
        self.assertEqual(convert("gem_bonus", "c, me.side, me.g(), 3 * me.g()"), ("gem 1/2 3/6", None))
        self.assertEqual(convert("c.add_max_gold", "me.side, 1"), ("max_gold 1", None))
        self.assertEqual(convert("c.gold_next_turn", "me.side, me.g()"), ("next_gold 1/2", None))
        self.assertEqual(convert("summon_n", "c, me, X, me.g() as usize, false"),
                         ("summon 1/2 normal", "X"))

    def test_unsupported_hooks_and_computed_effects_are_not_changed(self):
        for source in [
            "battlecry: Some(|c, me, _| give_n(c, me.side, $id, 1)),",
            "spell: Some(|c, me, _| c.gain_gold(me.side, me.data)),",
            "rally: Some(|c, me, t| c.buff(t, 1, 1)),",
            "scheduled: Some(|c, me, s| c.gain_gold(me.side, 2)),",
            "on_sell: Some(|c, me| { c.gain_gold(me.side, 2); }),",
            "on_attach: Some(|c, me| give_n(c, me.side, X, 2 + 3)),",
            "start_of_turn: Some(|c, me| c.gain_gold(1, 2)),",
            "end_of_turn: Some(|c, me| c.gain_gold(me.side, 2).next()),",
            "other_spell: Some(|c, me, _| c.gain_gold(me.side, 2)),",
            "// spell: Some(|c, me, _| c.gain_gold(me.side, 2)),",
        ]:
            with self.subTest(source=source):
                self.assertEqual(lower(source), (source, []))

    def test_preview_requires_matching_adjacent_values(self):
        source = """    "fake",
    Script {
        shown: Some(|c, sh| shown_spell_stats(c, sh, 3, 9)),
        ..tsp(ANY, |c, me, t| spell_buff(c, me, t, 3, 9))
    },"""
        output, sites = lower(source)
        previews = []
        linked = link_previews(output, sites, previews)
        self.assertEqual(len(previews), 1)
        self.assertIn("::shown(c, sh, 0, false)", linked)
        self.assertIn("::fire(c, me, t, 0)", linked)
        with self.assertRaises(ValueError):
            link_previews(output, [("tsp", "target 3 8")], [])

    def test_missing_bindings_and_target_miswiring_fail_closed(self):
        with self.assertRaises(ValueError):
            migrate({}, "test")
        with self.assertRaises(ValueError):
            lower("spell: Some(|c, me, _| spell_buff(c, me, t, 3, 4)),")


if __name__ == "__main__":
    unittest.main()
