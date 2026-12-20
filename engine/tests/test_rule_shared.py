import re
import unittest

from rule_import import TRIVIA
from rule_shared import catalog_spell_factory


class SharedSpellTests(unittest.TestCase):
    def test_catalog_spell_factory_counts_only_its_verified_registration_loop(self):
        source = """fn factory(family: Option<char>) -> Script {
    // The registered callback is shared, which is distinct from its hook variants.
    let mut script = Script {
        spell: Some(__flow_42),
        ..E
    };
    script
}
fn scripts() -> Vec<(&'static str, Script)> {
    let mut v = vec![];
    for d in db().iter() {
        if d.id.starts_with("Demo") && d.kind == crate::cards::CardKind::TavernSpell {
            v.push((
                leak(&d.id),
                factory(d.id.trim_start_matches("Demo").chars().next()),
            ));
        }
    }
    v
}
"""

        def count(live):
            masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), live)
            return catalog_spell_factory(masked, live)

        self.assertEqual(count(source), {42: '"Demo"'})
        for changed in (
            source.replace("TavernSpell", "Spell"),
            source.replace('trim_start_matches("Demo")', 'trim_start_matches("Wrong")'),
            source.replace("    v\n}", "    let _ = factory(None);\n    v\n}"),
        ):
            with self.assertRaises(ValueError):
                count(changed)
