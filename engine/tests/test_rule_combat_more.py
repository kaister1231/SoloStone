import unittest

from rule_combat_more import combat_more_sites
from rule_combat_snapshots import snapshot_program


class CombatExtensions(unittest.TestCase):
    def test_random_combat_grant_shuffles_before_applied_limit(self):
        source = """
fn kw_random(c: &mut Ctx, side: Side, r: Races, n: usize, kw: Kw) {
    let mut v = c.friendly_where(side, |m| m.is(r));
    c.g.rng.shuffle(&mut v);
    for e in v.into_iter().take(n) { c.give_kw(e, kw); }
}
fn scripts() -> Script {
    Script {
        start_of_combat: Some(|c, me| kw_random(c, me.side, Races::PIRATE, 4, Kw::DIVINE_SHIELD)),
        ..E
    }
}
"""
        (site,) = list(combat_more_sites(source))
        self.assertEqual(site[4], "flow 0 read3_call_each1_buff 4")
        self.assertLess(site[5].index("rng.shuffle"), site[5].index(".take(usize::from(__plan.value(0)))"))

    def test_death_snapshot_default_precedes_minion_creation(self):
        recipe, ports = snapshot_program(
            "let (a, h) = c.deathrattle_stats(me.side, me.eid).unwrap_or((1, 1)); "
            "let mut m = c.new_minion(me.side, cid(SYNTHETIC)); "
            "m.set_stats(a, h.max(1)); c.summon(me.side, me.pos, m);",
            "deathrattle",
        )
        self.assertEqual(recipe, "flow 0 read4_select3_read2_buff_summon")
        self.assertLess(ports.index("|| (1, 1)"), ports.index("c.new_minion"))
        self.assertLess(ports.index("m.set_stats(a, h.max(1))"), ports.index("c.summon"))


if __name__ == "__main__":
    unittest.main()
