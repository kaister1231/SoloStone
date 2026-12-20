"""Synthetic inputs for the one-time compatibility import. No catalog needed."""
from hashlib import sha256
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rule_import import convert, link_previews, lower, migrate
from rule_import import EVENT_KEYS, FlowEmitter, compile_flows, event_filter, flow_sites


class ImportTests(unittest.TestCase):
    def test_match_flow_preserves_guard_order_and_return(self):
        source = """
            on_event: Some(|c, me, e| {
                let n = match e {
                    Event::Bought { side, price, .. } if *side == me.side => *price,
                    Event::GoldSpent { amount, .. } => *amount,
                    _ => return,
                };
                c.buff(me.eid, n, n);
            })
        """
        [(begin, end, hook, arg, recipe, ports)] = flow_sites(source)
        self.assertTrue(source[begin:end].startswith("|c, me, e|"))
        self.assertEqual((hook, arg), ("on_event", "e"))
        self.assertEqual(recipe, "flow 0 matchval6_case_case_case1_stop_resume1_buff")
        self.assertIn("if *side == me.side => __op.match_value(0, || { *price })", ports)
        self.assertIn("__op.match_stop(2); return;", ports)
        self.assertIn("__op.match_resume()", ports)

    def test_match_flow_dispatches_effects_to_separate_blocks(self):
        source = """
            on_event: Some(|c, me, e| {
                match e {
                    Event::Attacks { attacker, .. } => { c.buff(*attacker, 1, 1); }
                    Event::Killed { killer, .. } => c.buff(*killer, 3, 3),
                    _ => {}
                }
            })
        """
        [(*_, recipe, ports)] = flow_sites(source)
        self.assertEqual(recipe, "flow 0 switch5_case1_buff_case1_buff_case 1_1_3_3")
        self.assertIn("__op.match_arm(0)", ports)
        self.assertIn("__op.match_arm(1)", ports)

    def test_shop_stats_require_complete_ordered_effects(self):
        source = """    sp(|c, me, _| {
        let (ea, eh) = c.spell_extra(me.side);
        if let Some(p) = c.player(me.side) {
            p.stats.tavern_atk = p.stats.tavern_atk.saturating_add(ea.saturating_add(3));
            p.stats.tavern_hp = p.stats.tavern_hp.saturating_add(eh.saturating_add(7));
        }
        c.buff_tavern(me.side, ea.saturating_add(3), eh.saturating_add(7), Races::NONE);
    }),
"""
        rewritten, sites = lower(source)
        self.assertEqual(sites, [("sp", "shop_stats 3 7 spell_game")])
        self.assertIn("c.shop_stats()", rewritten)
        self.assertIn(source.strip().removeprefix("sp(|c, me, _| ").removesuffix("),"), rewritten)
        for rejected in (
            source.replace("Races::NONE", "Races::DEMON"),
            source.replace("ea.saturating_add(3),", "ea.saturating_add(4),"),
            source.replace("c.buff_tavern(me.side,", "c.buff_tavern(1,"),
            source.replace("c.buff_tavern(me.side,", "c.gain_gold(me.side, 1); c.buff_tavern(me.side,"),
            source.replace("sp(|c, me, _|", "battlecry: Some(|c, me, _|"),
        ):
            self.assertEqual(lower(rejected), (rejected, []))

    def test_combat_buffs_keep_source_arithmetic_and_lookup_order(self):
        bodies = [
            ("{ let (a, aura) = c.minion(me.eid).map_or((0, 0), |m| (m.atk, m.pbonus_atk)); "
             "c.buff(me.eid, a.saturating_add(aura), 0); }", "combat_self attack_aura"),
            ("{ let k = me.g().saturating_add(c.minion(me.eid).map_or(0, |m| m.counter)); "
             "for t in c.friendly(me.side) { c.buff(t, k.saturating_mul(7), k.saturating_mul(2)); } }",
             "combat_counter 7 2 any"),
            ("{ let (mut a, mut h) = (0, 0); for n in c.neighbors(me.eid) "
             "{ if let Some(m) = c.minion(n) { a += m.atk; h += m.hp; } } "
             "c.buff(me.eid, a.saturating_mul(me.g()), h.saturating_mul(me.g())); }",
             "combat_neighbors add"),
            ("{ for _ in 0..me.g() { "
             "let a = c.leftmost(me.side).and_then(|t| c.minion(t)).map_or(0, |m| m.atk); "
             "let h = c.rightmost(me.side).and_then(|t| c.minion(t)).map_or(0, |m| m.hp); "
             "c.buff(me.eid, a, h); } }", "combat_edges 1/2"),
        ]
        for body, recipe in bodies:
            original = f"start_of_combat: Some(|c, me| {body}),"
            with self.subTest(recipe=recipe):
                rewritten, sites = lower(original)
                self.assertEqual(sites, [("start_of_combat", recipe)])
                live, probe, capture = rewritten.split('#[cfg(feature = "rule-checks")]')
                self.assertNotIn(body, live)
                self.assertIn(body, probe)
                self.assertIn(body, capture)
                for invalid in [
                    original.replace("start_of_combat", "start_of_turn"),
                    original.replace("me.eid", "other.eid", 1),
                    original.replace(" }),", " c.other(); }),"),
                    "// " + original,
                ]:
                    self.assertEqual(lower(invalid), (invalid, []))
        for changed in [
            bodies[1][0].replace("mul(7)", "mul(256)"),
            bodies[2][0].replace("a += m.atk", "a = a.wrapping_add(m.atk)"),
            bodies[3][0].replace("rightmost", "leftmost"),
        ]:
            original = f"start_of_combat: Some(|c, me| {changed}),"
            self.assertEqual(lower(original), (original, []))

    def test_consume_preserves_target_guard_and_rejects_additional_work(self):
        body = """{
            // The target is optional.
            if t == 0 { return; }
            c.consume_random(me.side, t, me.g());
        }"""
        source = "battlecry: Some(|c, me, t| " + body + "),"
        output, sites = lower(source)
        self.assertEqual(sites, [("battlecry", "consume 1 1/2 chosen_if_set")])
        live, probe, recording = output.split('#[cfg(feature = "rule-checks")]')
        self.assertIn("fire(c, me, t, 0)", live)
        self.assertIn(body, probe)
        self.assertIn(body, recording)
        for changed in (
            source.replace("t == 0", "t != 0"),
            source.replace("consume_random(me.side, t,", "consume_random(me.side, me.eid,"),
            source.replace("        }),", "side_effect(); }),"),
            source.replace("battlecry", "on_event"),
        ):
            self.assertEqual(lower(changed), (changed, []))

    def test_repeated_consume_requires_complete_local_helper(self):
        helper = """fn consume_n(c: &mut Ctx, side: Side, eater: EntityId, n: usize, mult: i32) {
    for _ in 0..n {
        c.consume_random(side, eater, mult);
    }
}
"""
        hook = "spell: Some(|c, me, t| consume_n(c, me.side, t, 3, 1)),"
        output, sites = lower(helper + hook)
        self.assertEqual(sites, [("spell", "consume 3 1 chosen")])
        self.assertIn("for _ in 0..n", output.split("RULE_RECORDINGS:")[1])
        for changed in (hook, helper.replace("0..n", "1..n") + hook,
                        helper + hook.replace("t, 3", "me.eid, 3")):
            self.assertEqual(lower(changed), (changed, []))

    def test_eclipse_offers_require_the_reviewed_helper_and_hook(self):
        body = "{ let _ = (c, me, kind); }"
        helper = "fn eclipse_offer(c: &mut Ctx, me: Me, kind: CardKind) {\n    let _ = (c, me, kind);\n}\n"
        with patch("rule_import.ECLIPSE_BODY", sha256(body.encode()).hexdigest()):
            for field, args in (("on_attach", "c, me"), ("spell", "c, me, _")):
                for kind in ("Lesser", "Greater"):
                    callback = f"{field}: Some(|{args}| eclipse_offer(c, me, CardKind::Trinket{kind})),"
                    lowered, sites = lower(helper + callback)
                    self.assertEqual(sites, [(field, f"offer_eclipse {kind.lower()}")])
                    self.assertIn("pub(super) fn eclipse_offer(", lowered)
                    self.assertIn(f"record::eclipse_offer; eclipse_offer(c, me, CardKind::Trinket{kind})", lowered)
                    for bad in (callback, helper + callback.replace(field, "end_of_turn"),
                                helper + callback.replace(f"Trinket{kind}", "Minion"),
                                helper.replace("me, kind", "kind, me") + callback):
                        self.assertEqual(lower(bad), (bad, []))

    def test_own_tier_discovery_and_power_offers_preserve_original_blocks(self):
        for body, recipe in [
            ("{ let t = c.tier(me.side); c.discover_minion(me.side, me.card, 3, |d| d.tier == t); }",
             "discover_own_minion 3"),
            ("{ let tier = c.tier(me.side); for _ in 0..me.g() { "
             "c.discover_spell(me.side, me.card, 3, |d| d.tier <= tier); } }",
             "discover_own_spell 1/2 3 at_most"),
            ("drop(c.offer_hero_powers(me.side, 3, 1, &[]))", "power_options 3 1"),
            ("{ c.offer_hero_powers(me.side, 3, 1, &[]); c.gain_gold(me.side, 3); }",
             "power_options_gold 3 1 3"),
        ]:
            src = f"on_attach: Some(|c, me| {body}),"
            output, sites = lower(src)
            self.assertEqual(sites, [("on_attach", recipe)])
            self.assertEqual(output.count(body), 2)
            changed = src.replace("me.side", "1")
            self.assertEqual(lower(changed), (changed, []))

    def test_timewarp_hooks_require_a_reviewed_local_helper_and_tier(self):
        body = "{ let _ = (c, me, tier); }"
        helper = "fn discover_timewarp(c: &mut Ctx, me: Me, tier: u8) {\n    let _ = (c, me, tier);\n}\n"
        callback = "on_attach: Some(|c, me| discover_timewarp(c, me, 5)),"
        with patch("rule_import.TIMEWARP_BODY", sha256(body.encode()).hexdigest()):
            lowered, sites = lower(helper + callback)
            self.assertEqual(sites, [("on_attach", "discover_timewarp major")])
            self.assertIn("record::discover_timewarp; discover_timewarp(c, me, 5)", lowered)
            for bad in (callback, helper + callback.replace(", 5", ", 4"),
                        helper.replace("tier);", "tier + 1);") + callback):
                self.assertEqual(lower(bad), (bad, []))

    def test_only_reviewed_grants_and_guards_are_linked(self):
        grant = "if let Some(x) = db().get(me.card).reward_card { c.give_card(me.side, x); }"
        spell = "let Some(s) = db().get(me.card).spellcraft { c.give_temp_spell(me.side, s, 0); }"
        for hook, body, mode in [
            ("on_attach", grant, "reward"),
            ("on_attach", "if !c.combat && " + spell, "recruit"),
            ("start_of_turn", "if " + spell, "temporary"),
        ]:
            source = f"{hook}: Some(|c, me| {{ {body} }}),"
            output, rows = lower(source)
            self.assertEqual(rows, [(hook, "linked " + mode)])
            self.assertIn("record_link(me,", output)
            for changed in (source.replace("me.side", "0"), source.replace(hook, "end_of_turn"),
                            source.replace("me.card", "other.card"), "//" + source):
                self.assertEqual(lower(changed), (changed, []))

    def test_target_sequence_preserves_order_and_refuses_partial_blocks(self):
        source = """    friendly_spell(|c, _, t| {
        c.give_kw(t, Kw::WINDFURY);
        c.give_kw(t, Kw::DIVINE_SHIELD);
        c.buff(t, 5, 2);
    }),
"""
        output, sites = lower(source)
        self.assertEqual(sites, [("spell", "target_sequence windfury divine_shield buff_5_2")])
        self.assertIn("TargetSteps::new(c)", output)
        for invalid in (
            source.replace("Kw::WINDFURY", "Kw::STEALTH"),
            source.replace("c.buff(t, 5", "c.buff(t, 256"),
            source.replace("    }),", "        c.buff(t, 1, 1);\n    }),"),
            source.replace("friendly_spell", "unknown_spell"),
        ):
            self.assertEqual(lower(invalid), (invalid, []))

    def test_tier_spellcraft_preserves_old_lookup_and_requires_the_exact_spell_hook(self):
        source = """    sc_spell(|c, me, t| {
        let k = c.tier(me.side) as i32 * sc_g(me);
        sc_buff(c, me, t, k, k, Kw::NONE)
    }),
"""
        output, sites = lower(source)
        self.assertEqual(sites, [("sc_spell", "tier_craft both")])
        self.assertIn("spell_form_lookup()", output)
        for invalid in (
            source.replace("sc_spell", "tsp"),
            source.replace("t, k, k", "t, k, 0"),
            source.replace("Kw::NONE", "Kw::TAUNT"),
        ):
            self.assertEqual(lower(invalid), (invalid, []))

    def test_ordered_taunt_and_health_preview(self):
        source = """    "sample",
    Script {
        shown: Some(|c, sh| vec![c.spell_extra(sh.side).1.saturating_add(3)]),
        ..tsp(ANY, |c, me, t| { spell_buff(c, me, t, 0, 3); c.give_kw(t, Kw::TAUNT); })
    },"""
        output, sites = lower(source)
        self.assertEqual(sites, [("tsp", "target_taunt 0 3")])
        self.assertIn("Preview::Health", link_previews(output, sites, []))
        with self.assertRaises(ValueError):
            link_previews(output, [("tsp", "target_taunt 0 4")], [])
        for changed in (source.replace("t, Kw::", "me.eid, Kw::"),
                        source.replace("0, 3);", "0, 256);"), source.replace("TAUNT", "OTHER")):
            self.assertEqual(lower(changed), (changed, []))

    def test_taunted_summons_require_the_reviewed_helper(self):
        source = """fn beetles(c: &mut Ctx, side: Side, n: usize) {
    for _ in 0..n {
        let mut b = c.new_minion(side, cid(BEETLE));
        b.give(Kw::TAUNT);
        let pos = c.boards[side].len();
        c.summon(side, pos, b);
    }
}
avenge: Some((5, 5, |c, me| beetles(c, me.side, 1))),"""
        self.assertEqual(lower(source)[1], [("avenge", "summon_taunt 1")])
        for changed in (source.replace("b.give(Kw::TAUNT);", ""),
                        source.replace("side, pos", "side, 0"), source.replace("me.side, 1", "me.side, 0")):
            self.assertEqual(lower(changed), (changed, []))
        empty = """fn get_choose_one(c: &mut Ctx, side: Side, n: usize) {
}
every_turn!(|c, me| get_choose_one(c, me.side, 1)),"""
        self.assertEqual(lower(empty), (empty, []))

    def test_catalog_draw_keeps_the_old_predicate_and_grant(self):
        source = """deathrattle: Some(|c, me| {
            let tier = c.tier(me.side);
            for _ in 0..me.g() {
                if let Some(pick) = c.random_minion(|d| d.races.intersects(Races::DEMON) && d.tier <= tier) {
                    c.give_card(me.side, pick);
                }
            }
        }),"""
        output, sites = lower(source)
        self.assertEqual(sites, [("deathrattle", "draw_minion 1/2 up_to_own demon")])
        self.assertEqual(output.count("c.random_minion(|d|"), 2)
        self.assertEqual(output.count("c.give_card(me.side, pick);"), 2)
        for old, new in [("me.side, pick", "me.side, other"),
                         ("d.tier <= tier", "d.tier < tier"),
                         ("c.tier(me.side)", "c.tier(other.side)"),
                         ("c.give_card(me.side, pick);", "c.give_card(me.side, pick); extra();")]:
            changed = source.replace(old, new)
            self.assertEqual(lower(changed), (changed, []))

    def test_bare_tier_helper_retains_the_original_death_probe(self):
        source = """fn tier6(c: &mut Ctx, me: Me) {
    for _ in 0..me.g() {
        if let Some(m) = c.random_minion(|d| d.tier == 6) {
            c.give_card(me.side, m);
        }
    }
}
deathrattle: Some(tier6),
rally: Some(|c, me, _| tier6(c, me)),
"""
        output, sites = lower(source)
        self.assertEqual(sites, [("deathrattle", "draw_minion 1/2 6 any"),
                                 ("rally", "draw_minion 1/2 6 any")])
        self.assertIn("(|c, me, _| tier6(c, me),", output)
        self.assertIn("deathrattle: Some(|c, me| crate::content::compiled::fire", output)
        changed = source.replace("d.tier == 6", "d.tier == 5")
        self.assertEqual(lower(changed), (changed, []))

    def test_spellcraft_uses_the_card_lookup_and_preserves_the_helper_call(self):
        body = "sc_buff(c, me, t, 2 * sc_g(me), 0, Kw::TAUNT)"
        source = f"    sc_spell(|c, me, t| {body}),"
        output, sites = lower(source)
        self.assertEqual(sites, [("sc_spell", "spellcraft 2/4 0 taunt")])
        live, probe, record = output.split('#[cfg(feature = "rule-checks")]')
        self.assertIn("::fire(c, me, t, 0)", live)
        self.assertIn(body, probe)
        self.assertIn(body, record)
        for old, new in [("sc_spell", "other_spell"), ("sc_g(me)", "me.g()"),
                         (", t, 2", ", me.eid, 2"), ("Kw::TAUNT", "me.keyword"),
                         ("2 *", "128 *"), ("sc_g(me)", "sc_g(other)")]:
            changed = source.replace(old, new)
            self.assertEqual(lower(changed), (changed, []))

    def test_conditional_spellcraft_requires_the_reviewed_helper_and_hook(self):
        source = """    sc_spell(|c, me, t| naga_bonus(c, me, t, Kw::REBORN)),
fn naga_bonus(c: &mut Ctx, me: Me, t: EntityId, kw: Kw) {
    let k = 2 * sc_g(me);
    c.buff(t, k, k);
    if c.find_any(t).is_some_and(|m| m.is(Races::NAGA)) {
        sc_buff(c, me, t, 0, 0, kw);
    }
}
"""
        output, sites = lower(source)
        self.assertEqual(sites, [("sc_spell", "craft_race 2/4 2/4 naga reborn")])
        live, probe, record = output.split('#[cfg(feature = "rule-checks")]')
        self.assertIn("::fire(c, me, t, 0)", live)
        self.assertIn("naga_bonus(c, me, t, Kw::REBORN)", probe)
        self.assertLess(record.index("c.buff(t, k, k)"), record.index("c.find_any(t)"))
        self.assertIn("race_sc_buff(c, me, t, 0, 0, kw)", record)
        for decoy in ("/*\n" + source + "\n*/", source + source):
            self.assertEqual(lower(decoy), (decoy, []))
        for old, new in [("sc_spell", "tsp"), ("Kw::REBORN", "Kw::STEALTH"),
                         ("2 * sc_g(me)", "2 * me.g()"), ("Races::NAGA", "Races::ALL"),
                         ("c.find_any(t)", "c.minion(t)"), ("0, 0, kw", "0, 1, kw")]:
            changed = source.replace(old, new)
            self.assertEqual(lower(changed), (changed, []))

    def test_tavern_bonus_requires_the_local_helper_and_complete_callbacks(self):
        helper = """fn tavern_this_game(c: &mut Ctx, side: Side, a: i32, h: i32) {
    if let Some(p) = c.player(side) {
        p.stats.tavern_atk = p.stats.tavern_atk.saturating_add(a);
        p.stats.tavern_hp = p.stats.tavern_hp.saturating_add(h);
    }
    c.buff_tavern(side, a, h, Races::NONE);
}
"""
        body = "tavern_this_game(c, me.side, 12 * me.g(), 12 * me.g())"
        callback = f"    battlecry: Some(|c, me, _| {body}),"
        source = helper + callback + "\n" + f"    deathrattle: Some(|c, me| {body}),"
        output, sites = lower(source)
        self.assertEqual(sites, [(hook, "tavern_bonus 12/24 12/24")
                                 for hook in ("battlecry", "deathrattle")])
        _, old, recording = output.split('#[cfg(feature = "rule-checks")]')
        self.assertEqual(old.count(body), 2)
        self.assertEqual(recording.count(body), 2)
        for changed in [
            callback,
            "/*\n" + helper + "*/\n" + callback,
            helper + helper + callback,
            helper + callback.replace("me, _|", "me|"),
            helper.replace("saturating_add", "wrapping_add") + callback,
            helper.replace("Races::NONE", "Races::BEAST") + callback,
            helper + callback.replace("me.side", "other"),
            helper + callback.replace("12 *", "128 *"),
            helper + callback.replace("_,", "t,").replace("me, _|", "me, t|"),
            helper + callback.replace(body, "{ " + body + "; other(); }"),
        ]:
            self.assertEqual(lower(changed), (changed, []))

    def test_creation_runs_on_the_object_before_zone_insertion(self):
        body = "m.counter = if m.golden { 4 } else { 2 }"
        source = f"    on_create: Some(|m| {body}),\n"
        sequence = source + "    on_sell: Some(|c, me| c.gain_gold(me.side, 1)),\n"
        sequence += source.replace(body, "m.counter = m.eid as i32")
        sequence += source.replace(body, "m.races = Races::ALL")
        output, slots = lower(sequence, 13)
        self.assertEqual(slots, [("on_create", "counter 2/4"), ("on_sell", "gold 1"),
                                 ("on_create", "create source_id"), ("on_create", "create all_tribes")])
        live, probe, record = output.split('#[cfg(feature = "rule-checks")]')
        self.assertIn("|m| crate::content::compiled::initialize(m, 13)", live)
        self.assertIn("fire(c, me, 0, 14)", live)
        self.assertIn("initialize(m, 16)", live)
        self.assertIn(body, probe)
        self.assertIn(body, record)
        for other in (source.replace("4", "256"), source.replace("m.golden", "other.golden"),
                      source.replace("on_create", "on_attach"), source.replace(body, "{ " + body + "; }"),
                      "/*\n" + source + "*/", "//" + source, 'r#"\n' + source + '"#'):
            self.assertEqual(lower(other), (other, []))

    def test_complete_creation_bodies_are_preserved_in_probes_and_recordings(self):
        threshold = "{\n  if m.atk >= 6 {\n m.counter = 1;\n m.give(Kw::DIVINE_SHIELD);\n }\n}"
        golden = "{\n make_golden(m);\n m.triple_reward = false;\n}"
        helper = "{\n m.shield_max = if m.golden { 4 } else { 3 };\n m.shield_hits = m.shield_max;\n}"
        source = (f"    on_create: Some(|m| {threshold}),\n"
                  f"    on_create: Some(|m| {golden}),\n"
                  "    on_create: Some(paradox_shield),\n"
                  f"fn paradox_shield(m: &mut Minion) {helper}\n")
        output, slots = lower(source, 4)
        self.assertEqual(slots, [("on_create", "create attack_shield 6 1"),
                                 ("on_create", "create golden_without_reward"),
                                 ("on_create", "create shield_hits 3/4")])
        live, probe, record = output.split('#[cfg(feature = "rule-checks")]')
        for offset in range(4, 7):
            self.assertIn(f"initialize(m, {offset})", live)
        for body in (threshold, golden):
            self.assertIn(body, probe)
            self.assertIn(body, record)
        self.assertIn(helper, record)
        guarded = f"    on_create: Some(|m| {threshold}),\n"
        for invalid in (guarded.replace(">=", ">"), guarded.replace("DIVINE_SHIELD", "TAUNT"),
                        guarded.replace("m.counter = 1;", "m.counter = 1; extra(m);"),
                        guarded.replace("6", "256")):
            self.assertEqual(lower(invalid), (invalid, []))
        wrong_helper = "    on_create: Some(paradox_shield),\n" + source[source.index("fn paradox_shield"):]
        wrong_helper = wrong_helper.replace("m.shield_hits = m.shield_max;", "m.shield_hits = 1;")
        self.assertEqual(lower(wrong_helper), (wrong_helper, []))

    def test_frozen_primitive_order_and_content(self):
        fixture = Path(__file__).resolve().parents[1] / "core/tests/reference.rules"
        rows = fixture.read_text(encoding="ascii")
        self.assertEqual(len(rows.splitlines()), 437)
        self.assertEqual(sha256(rows.encode("ascii")).hexdigest(),
                         "2d4ad1df761ca8c73d9669fef23a973a05877db0b82c0596cab666ad608bf07f")

    def test_hooks_keep_order_and_bindings(self):
        shop = """    on_fill_shop: Some(|c, me| {
        let tier = c.tier(me.side);
        for _ in 0..me.g() {
            c.add_shop_minion(me.side, 1, tier, Races::PIRATE);
        }
    }),
"""
        output, sites = lower(shop, first=10)
        self.assertEqual(sites, [("on_fill_shop", "shop_minion 1/2 pirate tier")])
        live, probe, record = output.split('#[cfg(feature = "rule-checks")]')
        self.assertIn("fire(c, me, 0, 10)", live)
        for old in (probe, record):
            self.assertIn("c.add_shop_minion(me.side, 1, tier, Races::PIRATE);", old)
        for other in (shop.replace("on_fill_shop", "end_of_turn"),
                      shop.replace("on_fill_shop", "pretend_on_fill_shop"),
                      shop.replace("0..me.g()", "0..3"),
                      shop.replace("Races::PIRATE);", "Races::PIRATE); c.gain_gold(me.side, 1);"),
                      "/*" + shop + "*/"):
            self.assertEqual(lower(other), (other, []))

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
        self.assertIn('("give 2/4", Some(&[FIRST]))', live)
        self.assertIn('("summon 2 match", Some(&[local::SECOND]))', live)
        self.assertNotIn("give_n(", live)
        self.assertIn("give_n(c, me.side, FIRST, 2 * me.g() as usize)", test)
        self.assertIn("give_n(c, me.side, FIRST, 2 * me.g() as usize)", recording)
        self.assertNotIn("::fire(", recording)

    def test_counter_lookup_timing_and_body(self):
        def check(body, recipe=None):
            source = "    start_of_turn: Some(|c, me| { " + body + " }),"
            output, entries = lower(source)
            if recipe is None:
                self.assertEqual((output, entries), (source, []))
            else:
                self.assertEqual(entries, [("start_of_turn", recipe)])
                self.assertIn(body, output.split("RULE_RECORDINGS:")[1])

        for method, scope in [("find_any_mut", "any"), ("minion_mut", "board")]:
            body = "if let Some(m) = c." + method + "(me.eid) { m.counter = m.counter.saturating_add(me.g()); }"
            check(body, scope + "_counter_add 1/2")
            check(body.replace("me.eid", "other"))
            check(body.replace("saturating_add", "wrapping_add"))
        body = "if c.tick_counter(me.side, me.card, 2) { give_n(c, me.side, SAMPLE, 1); }"
        check(body, "tick_give 2 1")
        check(body.replace("me.card", "other"))
        check(body.replace("me.side, SAMPLE", "other, SAMPLE"))
        check(body.replace("1);", "1); extra();"))

    def test_amounts_and_destinations(self):
        self.assertEqual(convert("gem_bonus", "c, me.side, me.g(), 3 * me.g()"), ("gem 1/2 3/6", None))
        self.assertEqual(convert("c.add_max_gold", "me.side, 1"), ("max_gold 1", None))
        self.assertEqual(convert("c.gold_next_turn", "me.side, me.g()"), ("next_gold 1/2", None))
        self.assertEqual(convert("summon_n", "c, me, X, me.g() as usize, false"),
                         ("summon 1/2 normal", "X"))

    def test_bound_sets_and_player_actions_keep_scope_order_and_grade(self):
        source = """    spell: Some(|c, me, _| c.add_player_effect(me.side, me.card, me.g())),
    start_of_turn: Some(|c, me| c.set_card_data(me.side, me.card, 0)),
    on_attach: Some(|c, me| give_all(c, me.side, &[SECOND, FIRST, FIRST])),
    every_turn!(|c, me| give_random_of(c, me.side, &POOL, 2 * me.g())),
    activate: Some((1, TargetSpec::None, |c, me, _| {
        give_n(c, me.side, FIRST, 1);
        // trailing comment
    })),
"""
        output, sites = lower(source)
        self.assertEqual(sites, [("spell", "effect 1/2"), ("start_of_turn", "data 0"),
                                 ("on_attach", "bundle 3"), ("every_turn!", "random 2/4"),
                                 ("activate", "give 1")])
        live, _, old = output.split('#[cfg(feature = "rule-checks")]')
        self.assertIn('("bundle 3", Some(&[SECOND, FIRST, FIRST]))', live)
        self.assertIn('("random 2/4", Some(&POOL))', live)
        self.assertIn("1, TargetSpec::None, |c, me, _| crate::content::compiled::fire", live)
        self.assertIn("give_random_of(c, me.side, &POOL, 2 * me.g())", old)
        self.assertNotIn("::fire(", old)

    def test_only_exact_paired_literal_template_can_expand(self):
        source = """macro_rules! spellcraft_trinket {
    ($spell:literal) => {
        Script {
            on_attach: Some(|c, me| {
                c.give_temp_spell(me.side, cid($spell), 0);
            }),
            start_of_turn: Some(|c, me| {
                c.give_temp_spell(me.side, cid($spell), 0);
            }),
            ..E
        }
    };
}
    spellcraft_trinket!("sample"),
"""
        output, sites = lower(source)
        self.assertEqual(sites, [("on_attach", "temporary 1"), ("start_of_turn", "temporary 1")])
        live, old, recording = output.split('#[cfg(feature = "rule-checks")]')
        self.assertEqual(live.count('Some(&["sample"])'), 2)
        self.assertEqual(old.count('cid("sample"), 0);'), 2)
        self.assertEqual(recording.count('cid("sample"), 0)'), 2)
        with self.assertRaises(ValueError):
            lower(source.replace(", 0);", ", me.eid);", 1))
        with self.assertRaises(ValueError):
            lower(source.replace('"sample"', "dynamic()"))

    def test_unsupported_hooks_and_computed_effects_are_not_changed(self):
        for source in [
            # No eligible draw on the frozen pool. Retain the original callback
            # until a non-empty provider case can exercise the old effect.
            "on_attach: Some(|c, me| give_random_spellcraft(c, me.side, 3)),",
            "on_attach: Some(|c, me| c.set_card_data(me.side, other.card, 1)),",
            "on_attach: Some(|c, me| give_random_of(c, me.side, &[], 1)),",
            "on_attach: Some(|c, me| give_random_of(c, me.side, &POOL, me.data)),",
            "on_attach: Some(|c, me| {\n give_n(c, me.side, KEY, 1);\n do_more();\n}),",
            "on_attach: Some(|c, me| {\n c.give_temp_spell(me.side, cid(\"fake\"), me.eid);\n}),",
            "activate: Some((2, TargetSpec::Friendly, |c, me, _| {\n c.gain_gold(me.side, 2);\n})),",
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

    def test_card_data_requires_exact_source_transform_and_hook(self):
        flip = ("end_of_turn: Some(|c, me| { let n = 3 - c.card_data(me.side, me.card); "
                "c.set_card_data(me.side, me.card, n); }),")
        scale = ("start_of_turn: Some(|c, me| { let n = c.card_data(me.side, me.card).max(4); "
                 "c.set_card_data(me.side, me.card, n.saturating_mul(5)); }),")
        for source, site in (
            (flip, ("end_of_turn", "card_data_flip 3")),
            (scale, ("start_of_turn", "card_data_scale 4 5")),
        ):
            converted, sites = lower(source)
            self.assertEqual(sites, [site])
            self.assertIn("c.record_card_data(|c|", converted)
            self.assertIn(source.split("{ ", 1)[1].split(" }),", 1)[0], converted)
        for source in (
            flip.replace("end_of_turn", "on_attach"),
            flip.replace("me.card", "replacement"),
            flip.replace("3 -", "256 -"),
            scale.replace("start_of_turn", "end_of_turn"),
            scale.replace("saturating_mul(5)", "wrapping_mul(5)"),
            scale.replace("max(4)", "min(4)"),
            scale.replace("n.saturating_mul(5)", "n * 5"),
            scale.replace(" }),", " c.gain_gold(me.side, 1); }),"),
        ):
            self.assertEqual(lower(source), (source, []))

    def test_exact_writes_preserve_guard_and_order(self):
        header = "start_of_turn: Some(|c, me| { "
        player = "if let Some(p) = c.player(me.side) { "
        cases = [
            ("if let Some(m) = c.minion_mut(me.eid) { m.counter = 0; }", "counter 0"),
            (player + "p.free_refreshes += 2 * me.g(); }", "refresh 2/4"),
            (player + "p.stats.spell_hp = p.stats.spell_hp.saturating_add(me.g()); }", "spell_bonus 0 1/2"),
            ("if let Some(t) = c.leftmost(me.side) { c.buff(t, 3, 0); }", "left 3 0"),
            ("for t in c.friendly(me.side) { c.buff(t, 2, 1); }", "all 2 1"),
        ]
        for body, expected in cases:
            source = header + body + " }),"
            result, sites = lower(source)
            self.assertEqual(sites, [("start_of_turn", expected)])
            live, probe, recording = result.split('#[cfg(feature = "rule-checks")]')
            self.assertNotIn(body, live)
            self.assertIn(body, probe)
            self.assertIn(body, recording)
            for changed in (body.replace("me.", "other."), body + " side_effect();"):
                bad = header + changed + " }),"
                self.assertEqual(lower(bad), (bad, []))

    def test_target_and_source_are_not_interchangeable(self):
        for text, name in [
            ("sc_spell(|c, _, t| c.give_kw(t, Kw::DIVINE_SHIELD)),", "shield_target 1"),
            ("spell: Some(|c, _, t| c.buff(t, 1, 4)),", "direct 1 4"),
            ("tsp(ANY, |c, me, t| spell_buff(c, me, t, 1, 4)),", "target 1 4"),
        ]:
            live, sites = lower(text)
            self.assertEqual(sites[0][1], name)
            self.assertIn("|c, me, t| crate::content::compiled::fire(c, me, t, 0)", live.splitlines()[0])
        self.assertEqual(convert("all_friendly", "c, me, 1, 2, 3"), ("spell_all 3 1 2", None))
        self.assertEqual(convert("random_friendly_n", "c, me, 3, 1, 2"), ("spell_random 3 1 2", None))
        for text in ["sc_spell(|c, _, t| c.give_kw(t, Kw::UNKNOWN)),",
                     "spell: Some(|c, me, t| c.buff(other, 1, 4)),",
                     "sp(|c, me, _| all_friendly(c, me, me.data, 2, 1)),"]:
            self.assertEqual(lower(text), (text, []))

    def test_offers_require_exact_scope_filter_and_complete_body(self):
        source = """    on_attach: Some(|c, me| {
        c.discover_minion(me.side, me.card, 3, |d| d.tier == 6 && !d.races.is_none())
    }),
    spell: Some(|c, me, _| {
        c.offer_hero_powers(me.side, 3, 0, &[]);
    }),
"""
        output, sites = lower(source)
        self.assertEqual(sites, [("on_attach", "discover_minion 3 6 tribal"), ("spell", "power_options 3 0")])
        _, old, captured = output.split('#[cfg(feature = "rule-checks")]')
        for body in [old, captured]:
            self.assertIn("d.tier == 6 && !d.races.is_none()", body)
            self.assertIn("c.offer_hero_powers(me.side, 3, 0, &[])", body)
        for changed in [source.replace("== 6", "<= 6"), source.replace("me.card", "other.card"),
                        source.replace("&[]", "&excluded"), source.replace("0, &[]", "slot, &[]"),
                        source.replace("    }),", "        c.other();\n    }),", 1)]:
            self.assertEqual(len(lower(changed)[1]), 1)

    def test_repeated_spell_offers_require_reviewed_provider_helper(self):
        source = """fn discover_spells(c: &mut Ctx, me: Me, n: usize) {
    let tier = c.tier(me.side);
    for _ in 0..n {
        c.discover_spell(me.side, me.card, 3, |d| d.tier <= tier);
    }
}
    every_turn!(|c, me| discover_spells(c, me, 2)),
"""
        generated, sites = lower(source)
        self.assertEqual(sites, [("every_turn!", "discover_spells 2")])
        recording = generated.split('#[cfg(feature = "rule-checks")]')[-1]
        self.assertIn("let n: usize = 2", recording)
        self.assertIn("d.tier <= tier", recording)
        for changed in [source.replace("<= tier", "< tier"), source.replace("0..n", "1..n"),
                        source.replace("3, |d|", "2, |d|"), source.replace("me, 2)", "me, me.g())")]:
            self.assertEqual(lower(changed), (changed, []))

    def test_discount_requires_reviewed_helper_and_complete_paired_hook(self):
        helper = """fn reduce_upgrade(c: &mut Ctx, side: Side, n: i32) {
    if let Some(p) = c.player(side) {
        p.upgrade_cost = (p.upgrade_cost - n).max(0);
    }
}
"""
        hooks = (
            "    on_attach: Some(|c, me| reduce_upgrade(c, me.side, 3)),\n"
            "    start_of_turn: Some(|c, me| reduce_upgrade(c, me.side, 3)),\n"
        )
        generated, sites = lower(helper + hooks)
        self.assertEqual(sites, [("on_attach", "discount 3"), ("start_of_turn", "discount 3")])
        for n in (1, 4, 255):
            _, other = lower(helper + hooks.replace("me.side, 3", f"me.side, {n}"))
            self.assertEqual(other, [(hook, f"discount {n}") for hook, _ in sites])
        recording = generated.split("RULE_RECORDINGS")[-1]
        self.assertEqual(recording.count("reduce_upgrade(c, me.side, 3)"), 2)
        self.assertEqual(recording.count("(p.upgrade_cost - n).max(0)"), 2)
        for rejected in (
            hooks,
            "/*\n" + helper + "*/\n" + hooks,
            'const DECOY: &str = r#"\n' + helper + '"#;\n' + hooks,
            "macro_rules! decoy { () => {\n" + helper + "}; }\n" + hooks,
            helper.replace("fn reduce_upgrade", "// fn reduce_upgrade") + hooks,
            helper.replace(".max(0)", ".max(1)") + hooks,
            helper + hooks.replace("me.side, 3", "me.side, me.g()"),
            helper + hooks.replace("me.side, 3", "me.side, 0"),
            helper + hooks.replace("me.side, 3", "me.side, 256"),
            helper + hooks.replace("me.side, 3", "me.side, 03"),
            helper + helper.replace(".max(0)", ".max(1)") + hooks,
            helper + "/*\n" + hooks + "\n*/",
            helper + hooks.replace("c, me.side, 3", "c, foe.side, 3"),
            helper + hooks.replace("reduce_upgrade(c", "other::reduce_upgrade(c"),
            helper + hooks.replace("reduce_upgrade(c, me.side, 3)", "nested(reduce_upgrade(c, me.side, 3))"),
        ):
            self.assertEqual(lower(rejected), (rejected, []))

    def test_power_guards_accept_complete_updates(self):
        a = "hero_power: Some(|c, me, _| { if let Some(h) = c.power_mut(me.side, me.card) { "
        end = " } }),"
        for statement, row in [
            ("h.counter += 1;", "power_counter_add 1"),
            ("h.counter = 0;", "power_counter_set 0"),
            ("h.counter = 255;", "power_counter_set 255"),
            ("h.memory.clear();", "power_memory_clear memory"),
        ]:
            source = a + statement + end
            generated, sites = lower(source)
            self.assertEqual(sites, [("hero_power", row)])
            self.assertEqual(generated.count(statement), 2)
        target = a.replace(", _|", ", t|") + "h.counter = t as i32;" + end
        self.assertEqual(lower(target)[1], [("hero_power", "power_counter_target target")])
        for bad in [
            a + "h.counter = t as i32;" + end,
            a + "h.counter = 256;" + end,
            a + "h.counter = -1;" + end,
            a + "h.counter += 2;" + end,
            a + "h.memory.clear(); h.counter = 0;" + end,
            target.replace("me.card", "other.card"),
            target.replace("power_mut", "player"),
            target.replace("h.counter", "p.counter"),
        ]:
            self.assertEqual(lower(bad), (bad, []))

    def test_next_power_requires_source_slot_lookup_and_literal_binding(self):
        helper = """fn next_pool(c: &mut Ctx, me: Me, next: &str) {
    let slot = c
        .player_ref(me.side)
        .and_then(|p| p.powers.iter().position(|h| h.card == me.card))
        .unwrap_or(0);
    c.set_hero_power(me.side, slot, cid(next));
}
"""
        call = 'hero_power: Some(|c, me, _| next_pool(c, me, "fake_next")),'
        generated, sites = lower(helper + call)
        self.assertEqual(sites, [("hero_power", "next_power source_slot")])
        self.assertIn('("next_power source_slot", Some(&["fake_next"]))', generated)
        self.assertEqual(generated.count("h.card == me.card"), 2)
        for bad in [
            call,
            helper.replace(".unwrap_or(0)", ".unwrap_or(1)") + call,
            helper.replace("me.card", "other.card") + call,
            helper + call.replace("hero_power:", "spell:"),
            helper + call.replace('"fake_next"', "next"),
            helper + call.replace(", _|", ", t|"),
        ]:
            self.assertEqual(lower(bad), (bad, []))

    def test_tavern_spell_draw_requires_complete_ordered_grant(self):
        source = """    end_of_turn: Some(|c, me| {
        let tier = c.tier(me.side);
        for _ in 0..2 * me.g() {
            if let Some(pick) = c.random_spell(|d| d.cost == 1 && d.tier <= tier) {
                c.give_card(me.side, pick);
            }
        }
    }),
"""
        generated, sites = lower(source)
        self.assertEqual(sites, [("end_of_turn", "draw_spell 2/4 exact_1")])
        self.assertEqual(generated.count("c.give_card(me.side, pick);"), 2)
        for original, replacement in [
            ("d.tier <= tier", "d.tier < tier"),
            ("let tier = c.tier(me.side);", "let tier = c.tier(0);"),
            ("me.side, pick", "me.side, other"),
            ("c.give_card(me.side, pick);", "c.give_card(me.side, pick); change_state();"),
            ("random_spell", "random_spellcraft"),
        ]:
            changed = source.replace(original, replacement)
            self.assertEqual(lower(changed), (changed, []))

    def test_tavern_spell_helper_keeps_named_callback_and_recorder_body(self):
        helper = """fn get_spells(c: &mut Ctx, me: Me) {
    let tier = c.tier(me.side);
    for _ in 0..me.g() {
        if let Some(s) = c.random_spell(|d| d.tier <= tier) {
            c.give_card(me.side, s);
        }
    }
}
"""
        hook = "    deathrattle: Some(get_spells),\n"
        generated, sites = lower(helper + hook)
        self.assertEqual(sites, [("deathrattle", "draw_spell 1/2 any")])
        old, capture = generated.split('#[cfg(feature = "rule-checks")]')[-2:]
        self.assertIn("get_spells(c, me)", old)
        self.assertIn("c.give_card(me.side, s);", capture)
        for changed in [hook, helper.replace("0..me.g()", "1..me.g()") + hook]:
            self.assertEqual(lower(changed), (changed, []))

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
        self.assertIn("::shown(c, sh, 0, crate::content::compiled::Preview::Both)", linked)
        self.assertIn("::fire(c, me, t, 0)", linked)
        with self.assertRaises(ValueError):
            link_previews(output, [("tsp", "target 3 8")], [])

    def test_missing_bindings_and_target_miswiring_fail_closed(self):
        with self.assertRaises(ValueError):
            migrate({}, "test")
        with self.assertRaises(ValueError):
            lower("spell: Some(|c, me, _| spell_buff(c, me, t, 3, 4)),")


class FlowImportTests(unittest.TestCase):
    @staticmethod
    def source(hook, args, body):
        return f"    {hook}: Some(|c, me{args}| {{ {body} }}),\n"

    def test_flow_keeps_order_grade_and_only_test_builds_keep_old_callback(self):
        body = "for _ in 0..me.g() { c.gain_gold(me.side, 2); c.buff(me.eid, 1, 2); }"
        source = self.source("end_of_turn", "", body)
        prefix = "synthetic/src/content/"
        key = prefix + "synthetic.rs"
        files = {key: source.encode()}
        sites = [("on_sell", "give 1")]
        bindings = []
        self.assertEqual(compile_flows(files, prefix, sites, bindings), ["synthetic"])
        recipe = "flow 0 grade2_give_buff 2_1_2"
        self.assertEqual(sites[1:], [("end_of_turn", recipe)])
        self.assertEqual(bindings, [
            {"slot": 1, "module": "synthetic", "hook": "end_of_turn", "action": "flow"},
        ])

        live, tests = files[key].decode().split('#[cfg(feature = "rule-checks")]')
        self.assertIn("end_of_turn: Some(__flow_1)", live)
        self.assertIn("#[inline(never)] fn __flow_1(", live)
        self.assertIn("run_flow(c, me, 0, None, 1)", live)
        self.assertIn("FLOW_ROWS", live)
        self.assertIn(f'("{recipe}",', live)
        self.assertRegex(recipe, r"^flow \d+ [a-z0-9_]+ [0-9_]+$")
        self.assertLess(live.index("__op.repeat()"), live.index("c.gain_gold("))
        self.assertLess(live.index("c.gain_gold("), live.index("c.buff("))
        self.assertNotIn("FLOW_TESTS", live)
        self.assertNotIn(body, live)
        self.assertIn("FLOW_TESTS", tests)
        self.assertIn(body, tests)

    def test_every_turn_keeps_one_program_with_a_dual_registration(self):
        body = "if let Some(m) = c.minion(me.eid) { c.gain_gold(me.side, m.atk); }"
        source = f"every_turn!(|c, me| {{ {body} }}),"
        prefix = "synthetic/src/content/"
        key = prefix + "synthetic.rs"
        files = {key: source.encode()}
        sites, bindings = [], []
        self.assertEqual(compile_flows(files, prefix, sites, bindings), ["synthetic"])
        self.assertEqual([hook for hook, _ in sites], ["every_turn!"])
        self.assertEqual(bindings, [
            {"slot": 0, "module": "synthetic", "hook": "every_turn!", "action": "flow"},
        ])
        self.assertIn("every_turn!(__flow_0)", files[key].decode())

    def test_event_flow_keeps_route_and_preserves_friendly_and_phase_guards(self):
        body = (
            "let Event::SpellCast { side, tavern: true, .. } = e else { return; }; "
            "if *side == me.side && !c.combat { c.gain_gold(me.side, 2); }"
        )
        for hook in ("on_event", "persistent_event"):
            with self.subTest(hook=hook):
                [(_, _, field, arg, recipe, ports)] = list(flow_sites(self.source(hook, ", e", body)))
                self.assertEqual((field, arg), (hook, "e"))
                self.assertEqual(recipe, f"flow {EVENT_KEYS['SpellCast']} require3_if2_unless1_give 2")
                self.assertIn("let Event::SpellCast { side, tavern: true, .. } = e else", ports)
                self.assertIn("if __op.required() { return; }", ports)
                self.assertLess(ports.index("*side == me.side"), ports.index("c.combat"))
                self.assertLess(ports.index("c.combat"), ports.index("c.gain_gold("))

    def test_event_route_only_applies_if_all_effects_require_the_variant(self):
        predicate = "matches!(e, Event::GoldSpent { side, .. } if *side == me.side)"
        effect = "c.gain_gold(me.side, 3);"
        gated = [
            f"if {predicate} {{ {effect} }}",
            f"if {predicate} && !c.combat {{ {effect} }}",
            f"if !{predicate} {{ return; }} {effect}",
        ]
        ungated = [
            f"if {predicate} {{ {effect} }} c.buff(me.eid, 1, 2);",
            f"if {predicate} || c.combat {{ {effect} }}",
            f"if {predicate.replace('e,', 'event,', 1)} {{ {effect} }}",
        ]
        for body, key in [(b, EVENT_KEYS["GoldSpent"]) for b in gated] + [(b, 0) for b in ungated]:
            with self.subTest(body=body):
                self.assertEqual(event_filter(body), key)
                arg = ", event" if "matches!(event," in body else ", e"
                [row] = list(flow_sites(self.source("on_event", arg, body)))
                self.assertEqual(row[4].split()[:2], ["flow", str(key)])

    def test_flow_preserves_short_circuit_and_returns_before_target_lookup(self):
        body = (
            "if t == 0 || c.combat { return; } "
            "let Some(m) = c.minion(t) else { return; }; "
            "let attack = m.atk; c.buff(t, attack, me.g());"
        )
        [row] = list(flow_sites(self.source("battlecry", ", t", body)))
        self.assertEqual(row[4], "flow 0 if1_stop_require2_read1_buff")
        ports = row[5]
        self.assertIn("__op.branch(t == 0 || c.combat)", ports)
        self.assertLess(ports.index("return;"), ports.index("let Some(m) = c.minion(t) else"))
        self.assertLess(ports.index("let attack = m.atk"), ports.index("c.buff(t, attack, __plan.grade())"))

    def test_choice_evaluates_the_test_once_and_closes_before_the_next_step(self):
        body = "if c.combat { c.gain_gold(me.side, 1); } else { c.gain_gold(me.side, 2); }"
        [row] = flow_sites(self.source("end_of_turn", "", body))
        self.assertEqual(row[4], "flow 0 choice4_if1_give_unless1_give 1_2")
        body = body.replace("c.combat", "c.test(me)") + " c.buff(me.eid, 3, 4);"
        [row] = flow_sites(self.source("on_sell", "", body))
        self.assertEqual(row[4], "flow 0 choice4_if1_give_unless1_give_buff 1_2_3_4")
        ports = row[5]
        self.assertEqual(ports.count("c.test(me)"), 1)
        self.assertEqual(ports.count("Branch::Then"), 1)
        self.assertEqual(ports.count("Branch::Else"), 1)
        self.assertLess(ports.index("match __op.choose"), ports.index("Branch::Then"))
        self.assertIn("match __op.choose(c.test(me))", ports)
        self.assertLess(ports.index("Branch::Then"), ports.index("__plan.value(0)"))
        self.assertLess(ports.index("__plan.value(0)"), ports.index("Branch::Else"))
        self.assertLess(ports.index("Branch::Else"), ports.index("__plan.value(1)"))
        self.assertLess(ports.index("__plan.value(1)"), ports.index("c.buff("))

    def test_local_function_requires_matching_types_and_preserves_other_callers(self):
        prefix = "synthetic/src/content/"
        path = prefix + "test.rs"
        function = "fn pay(c: &mut Ctx, me: Me) { if c.combat { c.gain_gold(me.side, 2); } }\n"
        entry = "on_sell: Some(pay),\n"
        for extra in ("", "fn other(c: &mut Ctx, me: Me) { pay(c, me); }\n"):
            files = {path: (function + entry + extra).encode()}
            sites = []
            self.assertEqual(compile_flows(files, prefix, sites, []), ["test"])
            self.assertEqual(sites, [("on_sell", "flow 0 if1_give 2")])
            out = files[path].decode()
            self.assertIn("on_sell: Some(__flow_0)", out)
            self.assertIn("Plain(|c, me, _| pay(c, me)", out)
            self.assertEqual('#[cfg(feature = "rule-checks")]\nfn pay(' in out, not extra)
        for source in (function + function + entry, function + "spell: Some(pay),",
                       function.replace("me: Me", "me: Side") + entry,
                       "// " + function + entry):
            self.assertEqual(list(flow_sites(source)), [])

    def test_local_target_and_event_functions_bind_the_correct_input(self):
        direct = "fn act(c: &mut Ctx, me: Me, t: EntityId) { if c.combat { c.buff(t, 1, 3); } }\n"
        [row] = flow_sites(direct + "battlecry: Some(act),")
        self.assertEqual(row[2:5], ("battlecry", "t", "flow 0 if1_buff 1_3"))
        event = ("fn react(c: &mut Ctx, me: Me, e: &Event) { "
                 "if matches!(e, Event::Bought { .. }) { c.gain_gold(me.side, 1); } }\n")
        [row] = flow_sites(event + "on_event: Some(react),")
        self.assertEqual(row[2:5], ("on_event", "e", f"flow {EVENT_KEYS['Bought']} if1_give 1"))
        self.assertFalse(list(flow_sites(direct + "on_event: Some(act),")))

    def test_delegate_binds_scalars_once_and_keeps_provider_keys_out_of_rows(self):
        fn = ('fn apply(c: &mut Ctx, owner: Side, repeat: bool) { '
              'if repeat { c.grant(owner, "KEY_123"); } }\n')
        source = "on_sell: Some(|c, me| apply(c, me.side, me.golden)),"
        [row] = flow_sites(fn + source)
        self.assertEqual(row[4], "flow 0 read3_read2_if1_call")
        self.assertIn("let owner: Side = me.side", row[5])
        self.assertIn("let repeat: bool = __plan.golden()", row[5])
        self.assertIn('c.grant(owner, "KEY_123")', row[5])
        for bad in ('r"KEY_123"', '"KEY 123"', '"KEY,123"', '"KEY\\"123"'):
            self.assertEqual(list(flow_sites(fn.replace('"KEY_123"', bad) + source)), [])
        self.assertFalse(list(flow_sites(fn + source.replace("me.side", "c.read(me)"))))

    def test_unused_actor_does_not_capture_an_outer_identifier(self):
        for name in ("_", "_me"):
            source = "spell: Some(|c, " + name + ", t| { if c.combat { c.buff(t, 1, 2); } }),"
            [row] = flow_sites(source)
            self.assertEqual(row[2:5], ("spell", "t", "flow 0 if1_buff 1_2"))
            self.assertNotIn("me.", row[5])
            for actor in ("me", "_me"):
                self.assertFalse(list(flow_sites(source.replace("c.combat", actor + ".golden"))))

    def test_flow_leaves_unsupported_control_flow_intact(self):
        for body in (
            "if c.combat { c.step(); } else if me.golden { c.step(); }",
            "if let Some(t) = c.find(me) { c.step(t); } else { c.pass(); }",
            "if c.combat { c.step(); } else { }",
            "while c.combat { c.gain_gold(me.side, 1); } c.buff(me.eid, 1, 2);",
            "for t in c.friendly(me.side) { if t == me.eid { continue; } c.buff(t, 1, 2); }",
            "for t in c.friendly(me.side) { if t == me.eid { break; } c.buff(t, 1, 2); }",
            "if c.combat || me.golden && me.eid != 0 { c.gain_gold(me.side, 2); }",
            "if c.combat { return 1; } c.gain_gold(me.side, 2);",
        ):
            with self.subTest(body=body):
                prefix = "synthetic/src/content/"
                key = prefix + "synthetic.rs"
                data = self.source("end_of_turn", "", body).encode()
                files, sites, bindings = {key: data}, [], []
                self.assertEqual(compile_flows(files, prefix, sites, bindings), [])
                self.assertEqual((files, sites, bindings), ({key: data}, [], []))

    def test_flow_allows_missing_bindings_to_exit_only_inside_for(self):
        for action in ("break", "continue"):
            binding = f"let Some(m)=c.minion(t) else {{ {action}; }}; c.buff(m.eid, 1, 2);"
            body = "for t in c.friendly(me.side) {" + binding + "}"
            [row] = list(flow_sites(self.source("end_of_turn", "", body)))
            self.assertEqual(row[4], f"flow 0 each2_require{action}1_buff 1_2")
            self.assertIn("match __op.loop_exit()", row[5])
            self.assertFalse(list(flow_sites(self.source("end_of_turn", "", binding))))

    def test_flow_accepts_compact_option_bindings_without_rewriting_assignments(self):
        body = "if let Some(m)=c.minion_mut(me.eid){m.counter=1;}"
        [row] = list(flow_sites(self.source("activate", ", _", body)))
        self.assertEqual(row[4], "flow 0 with1_set")
        self.assertIn("m.counter=1;", row[5])

    def test_flow_ignores_fake_registrations_in_strings_and_comments(self):
        decoy = self.source("on_sell", "", "if c.combat { return; } c.gain_gold(me.side, 3);").strip()
        body = "if c.combat { return; } // } ), {\nc.gain_gold(me.side, 5);"
        source = (
            f'let text = "{decoy}";\nlet raw = r#"unbalanced }} {decoy}"#;\n'
            f"// {decoy}\n/* {decoy} */\n"
            + self.source("on_sell", "", body)
        )
        [(begin, end, hook, _, recipe, ports)] = list(flow_sites(source))
        self.assertEqual(source[begin:end], "|c, me| { " + body + " }")
        self.assertEqual((hook, recipe), ("on_sell", "flow 0 if1_stop_give 5"))
        self.assertNotIn("//", ports)

        for unsupported in (
            'if c.combat { return; } c.emit_text("sample }");',
            'if c.combat { return; } c.emit_text(r#"sample }"#);',
            "if c.combat { return; } /* comment { */ c.gain_gold(me.side, 5);",
        ):
            with self.subTest(body=unsupported):
                self.assertEqual(list(flow_sites(self.source("on_sell", "", unsupported))), [])
    def test_select_keeps_lazy_inputs_and_a_shared_continuation(self):
        body = "let x = if me.golden { c.left() } else { c.right() }; c.buff(me.eid, x, x);"
        [row] = flow_sites(self.source("on_sell", "", body))
        self.assertEqual(row[4], "flow 0 select1_buff")
        self.assertIn("__op.select(__plan.golden(), || c.left(), || c.right())", row[5])
        self.assertEqual(row[5].count("c.buff("), 1)
        for invalid in ("c.step(); 4", "return", "if me.golden { 2 } else { 0 }"):
            src = self.source("on_sell", "", body.replace("c.left()", invalid))
            self.assertFalse(list(flow_sites(src)))

    def test_sequence_requires_ordered_typed_effects_and_bound_amounts(self):
        body = "c.gain_gold(me.side, 2); c.set_counter(me.side, 7);"
        [row] = flow_sites(self.source("on_sell", "", body))
        self.assertEqual(row[4], "flow 0 give_set 2_7")
        self.assertIn("__plan.sequence(__event_key)", row[5])
        self.assertIn("(0, tavern_core::rule::Operation::Grant)", row[5])
        self.assertIn("(1, tavern_core::rule::Operation::State)", row[5])
        for opaque in ("c.one(me, 1); c.two(me);", "c.give(me); c.finish(me);",
                       "c.gain_gold(me.side, 2); return;"):
            self.assertFalse(list(flow_sites(self.source("on_sell", "", opaque))))

    def test_script_builders_preserve_the_event_mask_and_callback_type(self):
        for helper in ("quest", "counted"):
            source = helper + "(ev::A | ev::B, |c, me, e| { if c.friendly(e) { c.step(me); } })"
            [row] = flow_sites(source)
            self.assertEqual(row[2:5], ("on_event", "e", "flow 0 if1_call"))
            self.assertTrue(source[row[0]:row[1]].startswith("|c, me, e|"))
        [row] = flow_sites("next_combat(|c, me| { if me.golden { c.step(me); } })")
        self.assertEqual(row[2], "start_of_combat")
        [row] = flow_sites("refresh_effect(|c, me, e| { if c.owns(e) { c.step(me); } })")
        self.assertEqual(row[2], "persistent_event")

    def test_flow_refuses_opaque_blocks_and_preserves_negation_precedence(self):
        for body in ("let v = c.read(me); c.apply(v);",
                     "if c.active { let v = { c.step(); c.read(me) }; c.apply(v); }"):
            self.assertFalse(list(flow_sites(self.source("on_sell", "", body))))
        source = self.source("on_sell", "", "if !c.left & c.right { c.apply(me); }")
        [row] = flow_sites(source)
        self.assertEqual(row[4], "flow 0 if1_call")
        self.assertIn("__op.branch(!c.left & c.right)", row[5])

    def test_flow_review_rejects_different_sources_even_with_the_same_tree(self):
        prefix = "synthetic/src/content/"
        key = prefix + "sample.rs"
        for body in ("if c.active { c.first(me); }", "if c.active { c.second(me); }"):
            files = {key: self.source("on_sell", "", body).encode()}
            with self.assertRaisesRegex(ValueError, "Changed control tree"):
                compile_flows(files, prefix, [], [], pinned=True)



    def test_gold_counter_lowers_only_the_whole_typed_callback(self):
        from rule_import import counter_program, NotProgram

        for leaf in ("reward(c, me)", "{ if me.golden { return; } reward(c, me); }"):
            recipe, ports = counter_program(f"gold_counter(c, me, e, 7, |c, me| {leaf});")
            self.assertTrue(recipe.startswith("flow 14 require"))
            self.assertTrue(recipe.endswith(" 7"))
            self.assertEqual(ports.count(leaf), 1)
            self.assertEqual(ports.count("__op.each(0..__counter_count)"), 2)
            self.assertIn("fn(&mut crate::engine::Ctx, crate::script::Me)", ports)
            for update in ("c.set_card_data", "__counter_minion.counter ="):
                self.assertLess(ports.index(update), ports.index("__op.each", ports.index(update)))

        for body in (
            "gold_counter(c, me, e, 0, |c, me| reward(c, me));",
            "gold_counter(c, me, e, 256, |c, me| reward(c, me));",
            "gold_counter(c, me, e, 7, |c, me| reward(c, me)); reward(c, me);",
            "gold_counter(c, me, e, 7, |c, me| reward(c, me), false);",
            "gold_counter(c, me, event, 7, |c, me| reward(c, me));",
        ):
            with self.assertRaises(NotProgram):
                counter_program(body)


    def test_extra_primitive_stages_refresh_and_spellcraft(self):
        from rule_import import EVENT_KEYS, NotProgram, extra_primitive_program

        refresh = "refresh_random_tavern_minion(c, me, e, 4, 9)"
        recipe, ports = extra_primitive_program(refresh, "refresh_effect", True, "e")
        self.assertTrue(recipe.startswith(f"flow {EVENT_KEYS['Refreshed']} require"))
        self.assertTrue(recipe.endswith(" 4_9"))
        self.assertIn("__op.choose(crate::content::is_tavern_spell(me.card))", ports)
        self.assertLess(ports.index("c.event_picks.retain"), ports.index("c.g.rng.pick"))
        self.assertLess(ports.index("*side == me.side"), ports.index("= __refresh_pick(c, me)"))
        self.assertNotIn("refresh_random_tavern_minion(", ports)
        for helper, event, arg in (("quest", True, "e"), ("refresh_effect", True, "event"),
                                   ("refresh_effect", False, "e")):
            with self.assertRaises(NotProgram):
                extra_primitive_program(refresh, helper, event, arg)

        recipe, ports = extra_primitive_program("give_random_spellcraft(c, me.side, 3);", None, False, None)
        self.assertEqual(recipe, "flow 0 each1_give 3")
        self.assertIn("__op.each(0..i32::from(__plan.value(0)))", ports)
        self.assertIn("give_random_spellcraft(c, me.side, 1_i32)", ports)
        for count in ("0", "256", "me.g()"):
            with self.assertRaises(NotProgram):
                extra_primitive_program(f"give_random_spellcraft(c, me.side, {count})", None, False, None)


    def test_explicit_grade_arithmetic_and_counter_reset(self):
        from rule_import import NotProgram, amount_program, reset_avenge_program

        recipe, ports = amount_program("let n = 3 * me.g() as usize; grant(c, me.side, n);", False)
        self.assertEqual(recipe, "flow 0 read1_call 3")
        self.assertIn("__plan.scale_grade(0, i32::from(__plan.value(0))) as usize", ports)
        recipe, ports = amount_program(
            "let count = history(c); let n = me.g() * (1 + count); grant(c, me.side, n);", False
        )
        self.assertEqual(recipe, "flow 0 read2_read1_call 1")
        self.assertIn("__plan.scale_grade(count, i32::from(__plan.value(0)))", ports)
        with self.assertRaises(NotProgram):
            amount_program("let n = other(); grant(c, me.side, n);", False)
        with self.assertRaises(NotProgram):
            amount_program("let n = 128 * me.g() as u8; grant(c, me.side, n);", False)
        self.assertEqual(
            reset_avenge_program("reset_avenge", "c.set_card_data(me.side, me.card, 0);", "start_of_combat")[0],
            "flow 0 reset",
        )
        with self.assertRaises(NotProgram):
            reset_avenge_program("reset_avenge", "c.set_card_data(me.side, me.card, 1);", "start_of_combat")


    def test_shared_secret_lowers_gates_and_effect_ports(self):
        from rule_import import NotProgram, secret_shared_sites

        source = """
fn secret_on_attack() -> Script {
    Script {
        on_event: Some(|c, me, e| {
            let Some(t) = attacked(c, me, e) else { return };
            if !c.use_secret(me.side, me.card) { return; }
            match db().get(me.card).id.as_str() {
                "a" | "b" => { reward(c, t); }
                "c" => { for _ in 0..3 { reward(c, t); } }
                "d" => { if let Some(m) = copy_of(c, t) { reward(c, m); } }
                "e" => { reward(c, t); }
                "f" => { reward(c, t); }
                _ => {}
            }
        }),
        listens: ev::ATTACKS,
        ..E
    }
}
"""
        (left, right, hook, arg, recipe, ports), = list(secret_shared_sites(source))
        self.assertEqual((hook, arg), ("on_event", "e"))
        self.assertTrue(source[left:right].startswith("|c, me, e|"))
        self.assertEqual(
            recipe,
            "flow 2 require13_unless12_switch11_case1_call_case1_call_case1_call_case1_call_case1_call_case",
        )
        self.assertIn('"a" | "b" =>', ports)
        self.assertIn("for _ in 0..3 { reward(c, t); }", ports)
        self.assertEqual(ports.count("__op.match_arm("), 6)
        self.assertLess(ports.index("attacked(c, me, e)"), ports.index("c.use_secret(me.side, me.card)"))
        self.assertLess(ports.index("c.use_secret(me.side, me.card)"), ports.index("match db()"))
        with self.assertRaises(NotProgram):
            list(secret_shared_sites(source.replace("attacked(c, me, e)", "changed(c, me, e)")))


    def test_shared_discard_activation_preserves_effect_order(self):
        from rule_import import NotProgram, discard_shared_sites
        from rule_inventory import flow_builder_slots

        source = """
const DISCARD_ACTIVATE: Script = Script {
    activate: Some((0, TargetSpec::Hand, discard_then)),
    ..E
};
fn discard_then(c: &mut Ctx, me: Me, t: EntityId) {
    let g = me.g();
    let id = db().get(db().normal_of(me.card)).id.as_str();
    if id == "a" {
        if locked(c, t) { return; }
        first(c, g);
        crate::recruit::discard_card(c, me.side, t);
        return;
    }
    if crate::recruit::discard_card(c, me.side, t).is_none() { return; }
    match id {
        "b" => second(c, g),
        "c" => third(c, g),
        "d" => fourth(c, g),
        "e" => fifth(c, g),
        _ => {}
    }
}
fn scripts() -> Vec<(&'static str, Script)> {
    let mut v = Vec::new();
    for id in [
        "a",
        "b",
        "c",
        "d",
        "e",
    ] {
        v.push((id, DISCARD_ACTIVATE));
    }
    v
}
"""
        (left, right, hook, arg, recipe, ports), = list(discard_shared_sites(source))
        self.assertEqual((hook, arg, source[left:right]), ("activate", "t", "discard_then"))
        self.assertTrue(recipe.startswith("flow 0 read13_if12_switch11_"))
        self.assertIn('id == "a" || crate::recruit::discard_card(c, me.side, t).is_some()', ports)
        self.assertIn("__plan.grade()", ports)
        special = ports.split('"a" =>', 1)[1].split('"b" =>', 1)[0]
        self.assertLess(special.index("first(c, g)"), special.index("discard_card"))
        replaced = source[:left] + "__flow_123" + source[right:]
        self.assertEqual(flow_builder_slots(replaced), {123: ("activate", 5)})
        with self.assertRaises(NotProgram):
            list(discard_shared_sites(source.replace(".is_none() { return;", ".is_some() { return;")))


    def test_shared_timewarp_keeps_all_four_specializations(self):
        from rule_import import NotProgram, timewarp_shared_sites

        source = """
fn extra_timewarp(major: bool) -> Script {
    Script {
        on_attach: Some(if major { tw_arm::<8> } else { tw_arm::<5> }),
        start_of_turn: Some(if major { tw_visit::<true> } else { tw_visit::<false> }),
        ..E
    }
}
fn tw_arm<const TURN: u32>(c: &mut Ctx, me: Me) {
    let at = TURN;
    if let Some(h) = c.power_mut(me.side, me.card) {
        h.counter = at as i32;
    }
}
fn tw_visit<const MAJOR: bool>(c: &mut Ctx, me: Me) {
    let turn = c.g.turn as i32;
    if c.power_mut(me.side, me.card)
        .is_some_and(|h| h.counter == turn)
    {
        timewarp::open(c, me.side, MAJOR);
    }
}
"""
        sites = list(timewarp_shared_sites(source))
        self.assertEqual(
            [(source[begin:end], hook, recipe) for begin, end, hook, _, recipe, _ in sites],
            [
                ("tw_arm::<8>", "on_attach", "flow 0 with1_set 8"),
                ("tw_arm::<5>", "on_attach", "flow 0 with1_set 5"),
                ("tw_visit::<true>", "start_of_turn", "flow 0 read2_if1_call 1"),
                ("tw_visit::<false>", "start_of_turn", "flow 0 read2_if1_call 0"),
            ],
        )
        self.assertIn("h.counter = __plan.value(0).into()", sites[0][-1])
        self.assertIn("timewarp::open(c, me.side, __plan.value(0) != 0)", sites[2][-1])
        with self.assertRaises(NotProgram):
            list(timewarp_shared_sites(source.replace("h.counter == turn", "h.counter < turn")))


    def test_extra_event_owns_grade_and_gate_before_stat_writes(self):
        from rule_import import NotProgram, VOLUMIZER_PLAY, extra_event_program

        body = """
if matches!(e, Event::AttackDone { side, .. } if *side == me.side) {
    let n = 4 * me.g();
    c.bump_player_stat(me.side, |stats| {
        stats.beetle_atk = stats.beetle_atk.saturating_add(n);
        stats.beetle_hp = stats.beetle_hp.saturating_add(n);
    });
}
"""
        recipe, ports = extra_event_program(body)
        self.assertEqual(recipe, "flow 1 if2_read1_set 4/8")
        self.assertLess(ports.index("*side == me.side"), ports.index("c.bump_player_stat"))
        self.assertIn("n: i32 = __plan.value(0).into()", ports)
        self.assertEqual(ports.count("saturating_add(n)"), 2)
        with self.assertRaises(NotProgram):
            extra_event_program(body.replace("saturating_add", "saturating_sub"))

        recipe, ports = extra_event_program(VOLUMIZER_PLAY)
        self.assertEqual(recipe, "flow 18 require5_if4_require3_if2_set_call")
        self.assertLess(ports.index("!c.magnet_play"), ports.index("c.minion_mut"))
        self.assertLess(ports.index("last_volumizer(m)"), ports.index("first_play_reward_used = true"))
        self.assertLess(ports.index("first_play_reward_used = true"), ports.index("volumizer_bonus(c, me)"))


    def test_recruit_and_death_use_core_grade_quantities(self):
        from rule_import import NotProgram, extra_recruit_death_program

        deity = "buff_deity(c, me.side, me.eid, Some(me.card), 2 * me.g(), me.g())"
        for hook in ("battlecry", "deathrattle"):
            recipe, ports = extra_recruit_death_program(deity, hook)
            self.assertEqual(recipe, "flow 0 read1_buff 2/4_1/2")
            self.assertIn("i32::from(__plan.value(1))", ports)
        summon = ("let pos = c.pos_right_of(me.eid); "
                  "c.summon_card(me.side, pos, cid(SYNTHETIC), 2 * me.g() as usize);")
        recipe, ports = extra_recruit_death_program(summon, "battlecry")
        self.assertEqual(recipe, "flow 0 read1_summon 2/4")
        self.assertLess(ports.index("c.pos_right_of"), ports.index("c.summon_card"))

        death = """
let tier = c.tier(me.side);
let mut pos = me.pos;
for _ in 0..4 * me.g() {
    let Some(card) = c.random_minion(|d| d.races.intersects(Races::PIRATE) && d.tier <= tier)
    else { break; };
    let m = c.new_minion(me.side, card);
    if c.summon(me.side, pos, m).is_some() { pos += 1; }
    c.give_card(me.side, card);
}
"""
        recipe, ports = extra_recruit_death_program(death, "deathrattle")
        self.assertEqual(recipe, "flow 0 read3_read2_each1_summon 4/8")
        self.assertLess(ports.index("__op.each"), ports.index("break;"))
        self.assertLess(ports.index("c.summon"), ports.index("c.give_card"))
        with self.assertRaises(NotProgram):
            extra_recruit_death_program(death.replace("break;", "continue;"), "deathrattle")


    def test_named_death_repeat_keeps_one_provider_effect_per_core_iteration(self):
        from rule_import import late_named_state_sites, repeat_death_program

        source = """
fn prize(c: &mut Ctx, me: Me) {
    give_random_of(c, me.side, &PRIZES, me.g());
}
fn scripts() -> Script {
    Script {
        deathrattle: Some(prize),
        ..E
    }
}
"""
        (left, right, hook, _, recipe, ports), = list(late_named_state_sites(source))
        self.assertEqual((source[left:right], hook, recipe), ("prize", "deathrattle", "flow 0 grade1_give"))
        self.assertIn("__op.repeat()", ports)
        self.assertLess(ports.index("c.g.rng.below(PRIZES.len())"), ports.index("c.give_card"))
        body = """
let tier = c.tier(me.side);
for _ in 0..(2 * me.g()) {
    let Some(card) = c.random_minion(|d| d.tier <= tier) else { break; };
    c.summon_card(me.side, me.pos, card, 1);
}
"""
        recipe, ports = repeat_death_program(body, {})
        self.assertEqual(recipe, "flow 0 read2_each1_call 2/4")
        self.assertLess(ports.index("__op.each"), ports.index("break;"))
        self.assertLess(ports.index("break;"), ports.index("c.summon_card"))


    def test_catalog_upgrade_assignments_keep_their_dispatch_family(self):
        from rule_upgrade import (
            catalog_upgrade_checks, catalog_upgrade_expectations, upgrade_assignment_sites,
        )

        source = """
fn upgrade_script(family: Option<char>) -> Script {
    let mut s = E;
    match family {
        Some('c') => {
            s.start_of_combat = Some(|c, me| {
                let twice = flag(c, me);
                for _ in 0..if twice { 2 } else { 1 } { reward(c, me); }
            });
        }
        Some('d') => {
            s.rally = Some(|c, me, _| { if flag(c, me) { reward(c, me); } });
        }
        Some('e') => {
            s.deathrattle = Some(|c, me| { if flag(c, me) { reward(c, me); } });
        }
        Some('h') => {
            s.end_of_turn = Some(|c, me| { if flag(c, me) { reward(c, me); } });
        }
        _ => {}
    }
    s
}
"""
        sites = list(upgrade_assignment_sites(source))
        self.assertEqual([site[2] for site in sites],
                         ["start_of_combat", "rally", "deathrattle", "end_of_turn"])
        self.assertIn("__op.select(twice", sites[0][-1])
        self.assertIn("__op.each(0..count)", sites[0][-1])
        slots = {900: ("deathrattle", '"FAKE_"', "e")}
        catalog = [
            {"id": "FAKE_e1", "kind": "tavern_spell"},
            {"id": "FAKE_FAKE_e2", "kind": "tavern_spell"},
            {"id": "FAKE_h2", "kind": "tavern_spell"},
            {"id": "FAKE_e3", "kind": "minion"},
        ]
        self.assertEqual(catalog_upgrade_expectations(slots, catalog), {900: ("deathrattle", 2)})
        (check,) = catalog_upgrade_checks(slots, ["spell", "deathrattle"])
        self.assertIn('calls.contains(&(1, 901))', check)
        self.assertIn('key.trim_start_matches("FAKE_").starts_with(\'e\')', check)


    def test_sampled_discovery_keeps_the_count_and_pick_order_in_the_program(self):
        from rule_discovery import sampled_discovery_program

        original = """
            let side = me.side;
            let source = me.card;
            let ids = available(c, side);
            let picks = c.g.rng.sample_indices(ids.len(), 3);
            let options = picks.into_iter()
                .map(|i| Item::Minion(c.new_minion(side, ids[i]))).collect();
            c.offer_discover(side, source, options);
        """
        recipe, ports = sampled_discovery_program(original, FlowEmitter().emit)
        self.assertTrue(recipe.endswith(" 3"))
        self.assertIn("sample_indices(ids.len(), __plan.value(0).into())", ports)
        self.assertLess(ports.index("__op.each(picks)"), ports.index("c.new_minion"))
        self.assertLess(ports.index("c.new_minion"), ports.index("c.offer_discover"))
        self.assertIsNone(sampled_discovery_program(original.replace("ids[i]", "ids[0]"), FlowEmitter().emit))

    def test_optional_cast_runs_only_in_the_selected_target_branch(self):
        from rule_discovery import optional_cast_program

        helper = """
fn cast(c: &mut Ctx, side: Side, target: Option<EntityId>) {
    if let Some(t) = target {
        c.you_cast(side, cid(DEMO), 0, t, 0);
    }
}
"""
        body = "let t = c.leftmost(me.side); cast(c, me.side, t);"
        recipe, ports = optional_cast_program(body, helper, FlowEmitter().emit)
        self.assertEqual(recipe, "flow 0 read2_with1_call 0_0")
        self.assertLess(ports.index("__op.first(t)"), ports.index("c.you_cast"))
        self.assertIsNone(optional_cast_program(body, helper.replace("0, t, 0", "0, 0, 0"), FlowEmitter().emit))

if __name__ == "__main__":
    unittest.main()
