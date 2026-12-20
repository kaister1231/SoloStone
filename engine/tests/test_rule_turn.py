import unittest

from rule_import import TRIVIA, FlowEmitter, close_at
from rule_turn import random_grant


class TurnImportTests(unittest.TestCase):
    def test_filtered_draw_moves_the_optional_grant_into_the_program(self):
        source = """
fn draw(c: &mut Ctx, side: Side, f: impl Fn(&CardDef) -> bool) {
    let tier = c.tier(side);
    if let Some(x) = c.random_minion(|d| d.tier <= tier && f(d)) {
        c.give_card(side, x);
    }
}
"""
        body = "for _ in 0..2 { draw(c, me.side, |d| d.mech.has(Mech::MAGNETIC)); }"
        expanded = random_grant(body, source, close_at, TRIVIA)
        recipe, ports = FlowEmitter().emit(expanded, False)
        self.assertEqual(recipe, "flow 0 twice3_read2_with1_give")
        self.assertLess(ports.index("__op.repeat()"), ports.index("c.tier("))
        self.assertLess(ports.index("__op.first("), ports.index("c.give_card("))
        self.assertIsNone(random_grant(body, source.replace("<= tier", "< tier"), close_at, TRIVIA))
