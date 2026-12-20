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

    def test_shared_builders_are_counted_from_source_not_marker_totals(self):
        live = """fn shared(s: Script) -> Script {
    Script {
        spell: Some(|c, me, _| crate::content::compiled::fire(c, me, 0, 1)),
        ..s
    }
}
// shared(E)
let label = "shared(E)";
let calls = [shared(E), wrap(shared(E)), shared(E)];"""
        expected = inv.builder_slots(live)
        self.assertEqual(expected, {1: ("spell", 3)})
        other = live.replace("        spell:", "        on_create: Some(|m| m.counter = 1),\n        start_of_turn:")
        self.assertEqual(inv.builder_slots(other), {1: ("start_of_turn", 3)})
        both = other.replace("m.counter = 1", "crate::content::compiled::initialize(m, 0)")
        self.assertEqual(inv.builder_slots(both), {0: ("on_create", 3), 1: ("start_of_turn", 3)})
        fields, tags = ["spell"], ["spell", "spell"]
        rows = [[[0, 1]], [[0, 2]], [[0, 2]], [[0, 2]]]
        self.assertEqual(inv.check_slots(fields, rows, tags, expected), {"1": 1, "3": 1})
        with self.assertRaises(ValueError):
            inv.check_slots(fields, rows[:-1], tags, expected)
        with self.assertRaises(ValueError):
            inv.check_slots(fields, rows[:-1] + [[[0, 1]]], tags, expected)

    def test_flow_builder_counts_literal_registrations(self):
        source = """fn attach() -> Script {
    Script {
        on_attach: Some(__flow_1),
        ..E
    }
}
fn cast() -> Script {
    Script {
        spell: Some(__flow_2),
        ..E
    }
}
fn scripts() -> Vec<(&'static str, Script)> {
    let mut v = vec![
        ("A", attach()),
        ("B", attach()),
        // ("C", attach()),
    ];
    for id in [
        "X",
        "Y",
        "Z",
    ] {
        v.push((id, cast()));
    }
    v
}
"""
        expected = inv.flow_builder_slots(source.replace("\n", "\r\n"))
        self.assertEqual(expected, {1: ("on_attach", 2), 2: ("spell", 3)})
        self.assertEqual(inv.flow_builder_slots(source.replace("on_attach", "hero_power")),
                         {1: ("hero_power", 2), 2: ("spell", 3)})
        self.assertEqual(inv.flow_builder_slots(source.replace("on_attach", "start_of_turn")),
                         {1: ("start_of_turn", 2), 2: ("spell", 3)})
        fields = ["on_attach", "spell"]
        tags = ["spell", "on_attach", "spell"]
        rows = [[[1, 1]], [[0, 2]], [[0, 2]], [[1, 3]], [[1, 3]], [[1, 3]]]
        self.assertEqual(inv.check_slots(fields, rows, tags, expected), {"1": 1, "2": 1, "3": 1})
        with self.assertRaises(ValueError):
            inv.check_slots(fields, rows[:-1] + [[[1, 1]]], tags, expected)
        for broken in (
            source.replace('"Z"', '"X"'),
            source.replace('"Z"', 'lookup()'),
            source.replace('v.push((id, cast()));', 'if enabled { v.push((id, cast())); }'),
            source.replace('    v\n}', '    let unregistered = cast();\n    v\n}'),
        ):
            with self.subTest(source=broken), self.assertRaises(ValueError):
                inv.flow_builder_slots(broken)

    def test_flow_constant_counts_commented_registrations_and_rejects_ambiguous_uses(self):
        source = """const SHARED: Script = Script {
    on_event: Some(__flow_1),
    listens: ev::CARD_PLAYED,
    ..E
};
fn scripts() -> Vec<(&'static str, Script)> {
    vec![
        ("A", SHARED), // Powers with equivalent effects
        ("B", SHARED),
        ("C", SHARED), // starts on a later turn
        // ("D", SHARED),
    ]
}
"""
        found = []
        tagged = inv.tag_source(source, ["on_event"], [{"hook": "on_event"}] * 2, found)
        self.assertEqual(found, [1])
        self.assertIn("fn __inventory_const_shared() -> Script", tagged)
        self.assertIn("on_event: Some(crate::inventory::on_event::<2>(__flow_1)),", tagged)
        self.assertEqual(tagged.count(", __inventory_const_shared()),"), 3)
        self.assertIn('// ("D", SHARED),', tagged)
        expected = {1: ("on_event", 3)}
        self.assertEqual(inv.flow_builder_slots(source.replace("\n", "\r\n")), expected)
        fields = ["on_event"]
        tags = ["on_event", "on_event"]
        rows = [[[0, 1]], [[0, 2]], [[0, 2]], [[0, 2]]]
        self.assertEqual(inv.check_slots(fields, rows, tags, expected), {"1": 1, "3": 1})
        with self.assertRaises(ValueError):
            inv.check_slots(fields, rows[:-1] + [[[0, 1]]], tags, expected)

        for broken in (
            source.replace('"C"', '"A"'),
            source.replace('"C"', 'dynamic()'),
            source.replace('("C", SHARED)', '("C", alias(SHARED))'),
            source.replace('("C", SHARED)', '("C", OTHER)')
            + '\nconst OTHER: Script = SHARED;\n',
            source.replace('        ("C", SHARED),', '')
            + '\nfn other() {\n    let _ = [\n        ("C", SHARED),\n    ];\n}\n',
            source.replace('    listens:', '    spell: Some(__flow_1),\n    listens:'),
            source.replace('    listens:', '    unsupported: Some(__flow_2),\n    listens:'),
        ):
            with self.subTest(source=broken), self.assertRaises(ValueError):
                inv.flow_builder_slots(broken)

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
shown: Some(|c, sh| crate::content::compiled::shown(c, sh, 0, crate::content::compiled::Preview::Attack)),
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
