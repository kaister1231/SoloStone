"""Compile remaining shop refresh effects and nested freeform dispatch."""
import re


def shop_spells_program(engine):
    return engine.FlowEmitter().emit("""
        let Some(p) = c.owner[me.side] else { return; };
        c.clear_shop(me.side);
        let tier = c.g.players[p].tier;
        let slots = c.shop_minion_slots(me.side);
        for _ in 0..slots {
            let Some(card) = c.draw_pool_spell(|d| d.tier <= tier) else { break; };
            let sid = c.g.alloc_eid();
            c.g.players[p].shop.push(crate::state::ShopSlot::new(sid, Item::spell(card)));
        }
        for _ in 0..c.g.cfg.shop_spell_slots {
            if let Some(card) = c.draw_pool_spell(|d| d.tier <= tier) {
                let sid = c.g.alloc_eid();
                c.g.players[p].shop.push(crate::state::ShopSlot::new(sid, Item::spell(card)));
            }
        }
        c.finish_refresh(me.side, false);
    """, False, loops=True)


def battlecry_refresh_program(text, engine):
    declaration = re.search(r"^fn battlecry_refresh\(c: &mut Ctx, side: Side\) \{", text, re.M)
    if not declaration:
        return None
    end = engine.close_at(text, declaration.end()-1)
    helper = text[declaration.end():end]
    identity = re.search(rf"p\.has_trinket\(({engine.LITERAL})\)", helper)
    if not identity:
        return None
    # Pin the significant legacy paths before using their respective ports.
    for expected in ("c.g.rng.next_u64() % total", "let mut pick = cands[0].0;",
                     "m.pool_copies = u8::from(c.g.pool.take(pick));",
                     "c.apply_tavern_buffs(side, &mut m);", "slot.price = Some(1);",
                     "c.random_spell(|d| d.tier <= tier)", "c.finish_refresh(side, false);"):
        if helper.count(expected) != 1:
            return None
    recipe, ports = engine.FlowEmitter().emit(f"""
        let Some(p) = c.owner[me.side] else {{ return; }};
        let tier = c.tier(me.side);
        let min_tier = if c.player_ref(me.side).is_some_and(|p| p.has_trinket({identity[1]})) {{
            3.min(tier)
        }} else {{ 1 }};
        c.clear_shop(me.side);
        for _ in 0..c.shop_minion_slots(me.side) {{
            let Some(pick) = weighted_battlecry_pick() else {{ break; }};
            let m = prepare_battlecry_minion();
            let mut slot = crate::state::ShopSlot::new(m.eid, Item::Minion(m));
            slot.price = Some(1);
            c.g.players[p].shop.push(slot);
        }}
        for _ in 0..c.g.cfg.shop_spell_slots {{
            if let Some(card) = c.random_spell(|d| d.tier <= tier) {{
                let sid = c.g.alloc_eid();
                c.g.players[p].shop.push(crate::state::ShopSlot::new(sid, Item::spell(card)));
            }}
        }}
        c.finish_refresh(me.side, false);
    """, False, loops=True)
    pick = """({
        let d = db();
        let cands: Vec<(CardId, u16)> = c.g.universe.iter().copied().filter(|x| {
            d.get(*x).tier <= tier && d.get(*x).tier >= min_tier && d.get(*x).mech.has(Mech::BATTLECRY)
        }).map(|x| (x, c.g.pool.get(x))).filter(|x| x.1 > 0).collect();
        let total: u64 = cands.iter().map(|x| x.1 as u64).sum();
        if total == 0 { None } else {
            let mut r = c.g.rng.next_u64() % total;
            let mut pick = cands[0].0;
            for (x, n) in cands {
                if r < n as u64 { pick = x; break; }
                r -= n as u64;
            }
            Some(pick)
        }
    })"""
    minion = """{
        let mut m = c.new_minion(me.side, pick);
        m.pool_copies = u8::from(c.g.pool.take(pick));
        c.apply_tavern_buffs(me.side, &mut m);
        m
    }"""
    return recipe, ports.replace("weighted_battlecry_pick()", " ".join(pick.split())).replace(
        "prepare_battlecry_minion()", " ".join(minion.split())
    )


def battlecry_dispatch_support(text):
    """Expose the shared guard and the resolved Battlecry operation."""
    start = text.find("    pub fn trigger_battlecry_ext(&mut self, side: Side, eid: EntityId) {")
    if start < 0:
        return None
    prefix, body = text[:start], text[start:]
    guard = "        self.guard(crate::guard::Site::TriggeredBattlecry, u32::from(card.0));"
    if body.count(guard) != 1:
        return None
    body = body.replace(guard, "        self.guard_triggered_battlecry(card);", 1)
    marker = "        // Its random picks triple once every trigger of it is done"
    if body.count(marker) != 1:
        return None
    body = body.replace(marker, """        self.run_resolved_battlecry(side, eid, target);
    }

    pub(crate) fn guard_triggered_battlecry(&mut self, card: CardId) {
""" + guard + """
    }

    pub(crate) fn run_resolved_battlecry(&mut self, side: Side, eid: EntityId, target: EntityId) {
""" + marker, 1)
    return prefix + body


def external_battlecry_program(engine):
    program = engine.FlowEmitter()
    nodes = [
        ("require", "Some(card) = c.minion(t).map(|m| m.card)", [
            ("call", "c.guard_triggered_battlecry(card)", []),
            ("matchval", ("profile", "crate::script::script(card)", [
                ("None", "None"),
                ("Some(s) if s.choose_one", "return"),
                ("Some(s) if s.battlecry_target == TargetSpec::None", "None"),
                ("Some(s)", "Some(s.battlecry_target)"),
            ]), [
                ("matchval", ("target", "profile", [
                    ("None", "Some(0)"),
                    ("Some(profile)", "pick_legal_battlecry_target()"),
                ]), [
                    ("require", "Some(target) = target", [
                        ("call", "c.run_resolved_battlecry(me.side, t, target)", []),
                    ]),
                ]),
            ]),
        ]),
    ]
    ports = program.block(nodes, "__plan.start(__event_key)")
    ports = ports.replace("pick_legal_battlecry_target()", (
        "{ let opts = c.legal_targets(me.side, profile, t); c.g.rng.pick(&opts).copied() }"
    ))
    return "flow 0 " + "_".join(program.ops), ports


def final_shop_sites(text):
    import rule_import as engine
    from rule_remaining_cast import normalized

    masked = engine.TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    triggers = re.compile(
        r"\bactive\(\s*TargetSpec::FriendlyHas\(crate::script::Hook::Battlecry\),\s*"
        r"(\|c,\s*me,\s*t\|\s*c\.trigger_battlecry_ext\(me\.side, t\))(?=\s*,?\s*\))"
    )
    for match in triggers.finditer(masked):
        recipe, ports = external_battlecry_program(engine)
        yield *match.span(1), "hero_power", "t", recipe, ports

    refresh = re.compile(
        r"\b(?:sp|plain)\(\s*(\|c,\s*me,\s*_\|\s*c\.refresh_shop_with\(me\.side, Races::NONE, true\))(?=\s*,?\s*\))"
    )
    for match in refresh.finditer(masked):
        recipe, ports = shop_spells_program(engine)
        yield *match.span(1), "spell", "_", recipe, ports

    cry = re.compile(
        r"\bspell:\s*Some\(\s*(\|c,\s*me,\s*_\|\s*battlecry_refresh\(c, me\.side\))(?=\s*,?\s*\))"
    )
    for match in cry.finditer(masked):
        lowered = battlecry_refresh_program(text, engine)
        if lowered:
            yield *match.span(1), "spell", "_", *lowered

    refresh_event = re.compile(r"\bon_event:\s*Some\(\s*(\|c,\s*me,\s*e\|)\s*(match e \{)")
    for match in refresh_event.finditer(masked):
        end = engine.close_at(masked, match.end()-1) + 1
        body = text[match.start(2):end]
        if normalized(body, engine) != (
            "match e { Event::Refreshed { side, .. } if *side == me.side => { "
            "if let Some(u) = random_upgrade(c, me.side) && let Some(p) = c.owner[me.side] { "
            "let sid = c.g.alloc_eid(); c.g.players[p] .shop "
            ".push(crate::state::ShopSlot::new(sid, Item::spell(u))); } } _ => {} }"
        ):
            continue
        recipe, ports = engine.FlowEmitter().emit(body, True, matches=True)
        yield match.start(1), end, "on_event", "e", recipe, ports
