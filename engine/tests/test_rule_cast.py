from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rule_cast import cast_sites


class CastImportTests(unittest.TestCase):
    def test_filtered_discover_keeps_count_in_core_and_provider_filter(self):
        source = """fn discover_where(c: &mut Ctx, me: Me, f: impl Fn(&crate::cards::CardDef, u8) -> bool) {
    let tier = c.tier(me.side);
    c.discover_minion(me.side, me.card, 3, |d| f(d, tier));
}
fn registration() {
    sp(|c, me, _| discover_where(c, me, |d, t| d.tier == t));
}
"""
        [(_, _, hook, _, recipe, ports)] = cast_sites(source)
        self.assertEqual(hook, "spell")
        self.assertEqual(recipe, "flow 0 read3_read2_read1_call 3")
        self.assertIn("usize::from(__plan.value(0))", ports)
        self.assertIn("|d| d.tier == tier", ports)
        self.assertLess(ports.index("c.minion_options"), ports.index("c.offer_discover"))
        self.assertEqual(list(cast_sites(source.replace("me.card, 3", "me.card, 2"))), [])
        self.assertEqual(list(cast_sites(source.replace("d.tier == t", "other(d, t)"))), [])

    def test_turn_gold_keeps_fixed_increment_in_core(self):
        source = """active(TargetSpec::None, |c, me, _| {
            let n = 1 + c.g.turn as i32;
            c.gain_gold(me.side, n);
        })"""
        [(_, _, hook, _, recipe, ports)] = cast_sites(source)
        self.assertEqual(hook, "hero_power")
        self.assertEqual(recipe, "flow 0 read1_give 1")
        self.assertIn("i32::from(__plan.value(0)) + c.g.turn as i32", ports)
        self.assertEqual(list(cast_sites(source.replace("c.g.turn", "c.g.next_eid"))), [])
