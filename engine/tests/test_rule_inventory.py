"""Synthetic controls for the registration census. No private inputs or compiler."""
from pathlib import Path
import json
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import rule_inventory as inv
import migration_report as report


class CensusTests(unittest.TestCase):
    def test_relabeling_a_registration_can_hide_behind_the_same_total(self):
        snapshot = {"scripts": {"total": 1353, "without_callbacks": 98},
                    "hooks": {k: {"total": v} for k, v in inv.POPULATION.items()}}
        inv.check_population(snapshot)
        snapshot["hooks"]["battlecry"]["total"] -= 1
        snapshot["hooks"]["on_event"]["total"] += 1
        with self.assertRaises(ValueError):
            inv.check_population(snapshot)

    def test_report_separates_non_behavior_and_rejects_changed_denominators(self):
        fields = list(inv.POPULATION)
        cast, display, offer = [fields.index(k) for k in ("spell", "shown", "offer_ok")]
        rows = [[[cast, 1], [display, -2]], [[cast, -1]], [[offer, 0]]]
        rules = inv.count(fields, rows, ["sp"], ["gold 1"], 1)
        self.assertEqual(report.summarize(rules), dict(total=2, v1=1, remaining=1))
        host = report.source_check()
        prior = {"rules": rules}
        self.assertIn("+0", report.render(rules, host, prior))
        different = inv.count(fields, rows[:1], ["sp"], ["gold 1"], 1)
        with self.assertRaisesRegex(ValueError, "different registration counts"):
            report.render(different, host, prior)
        rules["hooks"]["spell"]["v1"] = 2
        with self.assertRaises(ValueError):
            report.summarize(rules)

    def test_missing_or_reused_slots_fail_even_if_totals_match(self):
        fields = ["on_attach", "start_of_turn"]
        tags = ["every_turn!", "on_attach"]
        inv.check_slots(fields, [[[0, 1], [1, 1]], [[0, 2]]], tags)
        for rows in ([[[0, 1], [1, 1]], [[0, 1]]], [[[0, 1]], [[0, 2]]]):
            with self.assertRaises(ValueError):
                inv.check_slots(fields, rows, tags)

    def test_failures_do_not_echo_private_paths_or_compiler_output(self):
        with patch.object(sys, "argv", ["inventory", "--from-stage", "private-input"]), \
             patch.object(inv, "inventory", side_effect=ValueError("private-output")), \
             self.assertRaises(SystemExit) as error:
            inv.main()
        self.assertNotIn("private-input", str(error.exception))
        self.assertNotIn("private-output", str(error.exception))

    def test_offline_lock_keeps_only_existing_provider_dependencies(self):
        source = '''version = 4
[[package]]
name = "taverngym"
dependencies = ["child"]
[[package]]
name = "child"
dependencies = ["leaf"]
[[package]]
name = "leaf"
checksum = "abc"
[[package]]
name = "other"
'''
        lock = inv.isolated_lock(source)
        self.assertNotIn("other", lock)
        self.assertIn('checksum = "abc"', lock)
        with self.assertRaises(ValueError):
            inv.isolated_lock(source.replace("other", "leaf"))

    def test_one_slot_can_expand_to_two_real_callbacks(self):
        result = inv.count(
            ["on_attach", "start_of_turn", "shown", "spell"],
            [[[0, 1], [1, 1]], [[2, -2], [3, 2]], [], [[3, -1], [0, 0]]],
            ["every_turn!", "sp", "on_attach"], ["give 1", "gold 1", "give 1"], 5)
        self.assertEqual(result["source"], dict(modules=5, v1_slots=3, v1_recipes=2,
                                               unbound_slots=1, multi_bound_slots=1))
        self.assertEqual(result["scripts"], dict(total=4, with_callbacks=3, without_callbacks=1,
                                                with_v1=2, fully_v1=1, partly_v1=1))
        self.assertEqual(result["callbacks"], dict(total=6, v1=3, remaining=3, previews=1,
                                                  complex=1, unclassified=1))
        self.assertEqual(result["actions"], {"give": 2, "gold": 1})
        self.assertEqual(result["hooks"]["spell"]["total"], 2)
        self.assertNotIn("every_turn!", json.dumps(result))

    def test_bad_slot_or_field_does_not_inflate_the_count(self):
        for row in [[[0, 1], [0, 1]], [[1, 1]], [[-1, 1]], [[0, 2]], [[0, -3]], [[0, -2]],
                    [[True, 0]], [[0, False]]]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                inv.count(["spell", "on_sell"], [row], ["tsp"], ["gold 1"], 1)

    def test_schema_counts_only_optional_callbacks(self):
        fields = inv.schema("""
pub struct Script {
    pub power: Option<Fx>,
    pub price: i32,
    pub activate: Option<(i32, TargetSpec, FxT)>,
}
""")
        self.assertEqual(len(fields), 2)
        source = inv.rust(fields, "/*MARKERS*/\n/*FIELDS*/")
        self.assertIn("s.activate.map(|callback| callback.2 as usize)", source)
        self.assertIn("marker!(activate, FxT", source)

    def test_control_masks_comments_literals_and_the_test_only_copy(self):
        text = r'''
// spell: Some(|c, me, t| { simple() }),
let s = "spell: Some(|c, me, t| { simple() })";
spell: Some(|c, me, t| { if yes { skip("}") } /* } */ }),
on_sell: Some(|c, me| crate::content::compiled::fire(c, me, 0, 0)),
shown: Some(|c, sh| crate::content::compiled::shown(c, sh, 0, true)),
pub(super) const RULE_ROWS: dummy;
on_sell: Some(|c, me| crate::content::compiled::fire(c, me, 0, 0)),
'''
        found = []
        result = inv.tag_source(text, ["spell", "on_sell", "shown"], [{"hook": "on_sell"}], found)
        self.assertEqual(found, [0])
        self.assertEqual(result.count("crate::inventory::"), 3)
        self.assertIn("spell::<-1>", result)
        self.assertIn("shown::<-2>", result)
        self.assertIn("on_sell::<1>", result)


if __name__ == "__main__":
    unittest.main()
