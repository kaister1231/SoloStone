"""Lower remaining shared cast scaffolding without hiding game-changing branches."""
import re


def prize_cast(body, live, engine):
    from rule_cast_menus import with_count

    scheduled = body == "big_winner(c, me)"
    if scheduled:
        if not re.search(r"^fn big_winner\(c: &mut Ctx, me: Me\) \{\s*"
                         r"darkmoon::discover_prize\(c, me\.side, me\.card, 3\);"
                         r"\s*schedule\(\s*c,\s*me\.side,\s*Scheduled \{\s*"
                         r"turns_left: BIG_WINNER_TURNS,\s*script: me\.card,\s*target: 0,"
                         r"\s*a: 0,\s*b: 0,\s*if_won: false,\s*\},\s*\);\s*\}", live, re.M):
            return None
    elif body != "super::darkmoon::discover_prize(c, me.side, me.card, 3)":
        return None
    tail = ("schedule(c, me.side, Scheduled { turns_left: BIG_WINNER_TURNS, "
            "script: me.card, target: 0, a: 0, b: 0, if_won: false });") if scheduled else ""
    return with_count(engine, f"""
        let candidates: Vec<CardId> = db().iter()
            .filter(|d| d.prize_tier == 3 && d.normal.is_none()).map(|d| d.cid).collect();
        let picks = c.g.rng.sample_indices(candidates.len(), reviewed_count());
        let mut options = Vec::new();
        for i in picks {{
            let card = candidates[i];
            if db().get(card).is_minion() {{
                options.push(Item::Minion(c.new_minion(me.side, card)));
            }} else {{
                options.push(Item::spell(card));
            }}
        }}
        c.offer_discover(me.side, me.card, options);
        {tail}
    """, 3)


def simple_shared(body, live, engine):
    from rule_cast_direct import direct_body, program

    if re.fullmatch(
        r"schedule\(\s*c, me\.side, Scheduled \{ turns_left: 1, script: me\.card, "
        r"target: 0, a: 0, b: 0, if_won: false, \}, ?\);?", body
    ):
        return direct_body(
            "schedule( c, me.side, Scheduled { turns_left: 1, script: me.card, "
            "target: 0, a: 0, b: 0, if_won: false, }, );", engine
        )
    if body == (
        "c.add_player_effect(me.side, me.card, 1); new_recruit(c, me.side);"
    ) and re.search(
        r"^fn new_recruit\(c: &mut Ctx, side: Side\) \{\s*let tier = c\.tier\(side\);\s*"
        r"if let Some\(e\) = c\.add_shop_minion\(side, 1, tier, Races::NONE\) \{\s*"
        r"c\.buff\(e, 2, 2\);\s*\}\s*\}", live, re.M,
    ):
        return engine.FlowEmitter().emit("""
            c.add_player_effect(me.side, me.card, 1);
            let tier = c.tier(me.side);
            if let Some(e) = c.add_shop_minion(me.side, 1, tier, Races::NONE) {
                c.buff(e, 2, 2);
            }
        """, False)
    if body == (
        "if !c .minion(t) .is_some_and(|m| m.alive() && m.is(Races::UNDEAD)) { return; } "
        "c.destroy(t); c.resolve_deaths(); let (ea, eh) = c.spell_extra(me.side); "
        "c.bump_player_stat(me.side, |s| { s.undead_atk = s.undead_atk.saturating_add(ea.saturating_add(8)); "
        "s.undead_hp = s.undead_hp.saturating_add(eh); });"
    ):
        nodes = engine.statements("""
            if !c.minion(t).is_some_and(|m| m.alive() && m.is(Races::UNDEAD)) { return; }
            c.destroy(t);
            c.resolve_deaths();
            let (ea, eh) = c.spell_extra(me.side);
            let atk = ea.saturating_add(i32::from(__plan.value(0)));
            update_undead_stats();
        """)
        recipe, ports = program(engine, nodes, ["8"])
        return recipe, ports.replace("update_undead_stats()", (
            "c.bump_player_stat(me.side, |s| { s.undead_atk = s.undead_atk.saturating_add(atk); "
            "s.undead_hp = s.undead_hp.saturating_add(eh); })"
        ))
    return None


def tiered_tavern_program(body, engine):
    if body != (
        "let Some(p) = c.owner[me.side] else { return }; let slots: Vec<(EntityId, u8, bool)> = c.g.players[p] "
        ".shop .iter() .map(|s| match &s.item { Item::Minion(m) => (s.sid, m.tier, true), "
        "Item::Spell { card, .. } => (s.sid, db().get(*card).tier, false), }) .collect(); "
        "for (sid, tier, minion) in slots { let t = (tier + 1).min(c.recruit_tier_limit(me.side)); "
        "let Some(i) = c.g.players[p].shop.iter().position(|s| s.sid == sid) else { continue; }; "
        "let item = if minion { match c.draw_pool_minion(me.side, t, t, Races::NONE) { "
        "Some(m) => Item::Minion(m), None => continue, } } else { match c.draw_pool_spell(|d| d.tier == t) { "
        "Some(s) => Item::spell(s), None => continue, } }; let new_sid = match &item { "
        "Item::Minion(m) => m.eid, _ => c.g.alloc_eid(), }; let old = std::mem::replace( "
        "&mut c.g.players[p].shop[i], crate::state::ShopSlot::new(new_sid, item), ); "
        "if let Item::Minion(m) = old.item { c.g.pool.return_minion(&m); } }"
    ):
        return None
    recipe, ports = engine.FlowEmitter().emit("""
        let Some(p) = c.owner[me.side] else { return; };
        let slots: Vec<(EntityId, u8, bool)> = projected_slots();
        for (sid, tier, was_minion) in slots {
            let t = (tier + 1).min(c.recruit_tier_limit(me.side));
            let Some(i) = c.g.players[p].shop.iter().position(|s| s.sid == sid) else { continue; };
            let drawn = match was_minion {
                true => c.draw_pool_minion(me.side, t, t, Races::NONE).map(Item::Minion),
                false => c.draw_pool_spell(|d| d.tier == t).map(Item::spell),
            };
            let Some(item) = drawn else { continue; };
            let existing = item.as_minion().map(|m| m.eid);
            let new_sid = if existing.is_some() { existing.unwrap() } else { c.g.alloc_eid() };
            let old = std::mem::replace(&mut c.g.players[p].shop[i], crate::state::ShopSlot::new(new_sid, item));
            if let Item::Minion(m) = old.item { c.g.pool.return_minion(&m); }
        }
    """, False, matches=True, loops=True)
    return recipe, ports.replace("projected_slots()", (
        "c.g.players[p].shop.iter().map(|s| match &s.item { "
        "Item::Minion(m) => (s.sid, m.tier, true), "
        "Item::Spell { card, .. } => (s.sid, db().get(*card).tier, false), }).collect()"
    ))


def move_gems_program(body, engine):
    from rule_cast_direct import program

    if body != (
        "gems_on(c, me.side, t, 3); let mut around = c.neighbors(t); if c.locate(t).is_none() "
        "&& let Some(pl) = c.player_ref(me.side) && let Some(i) = pl.shop.iter().position(|s| s.sid == t) { "
        "let at = |j: usize| pl.shop.get(j).filter(|s| s.item.as_minion().is_some()); "
        "around = [i.checked_sub(1), Some(i + 1)] .into_iter() .flatten() .filter_map(at) "
        ".map(|s| s.sid) .collect(); } for n in around { let Some(m) = c.find_any_mut(n) else { continue }; "
        "let (g, a, h) = (m.gems, m.gem_atk, m.gem_hp); if g == 0 { continue; } "
        "m.add_stats(-a, -h); m.gems = 0; m.gem_atk = 0; m.gem_hp = 0; c.buff(t, a, h); "
        "if let Some(tm) = c.find_any_mut(t) { tm.gems += g; tm.gem_atk += a; tm.gem_hp += h; } }"
    ):
        return None
    nodes = engine.statements("""
        let amount = i32::from(__plan.value(0));
        gems_on(c, me.side, t, amount);
        let mut around = c.neighbors(t);
        if c.locate(t).is_none() && let Some(shops) = neighboring_shop_minions() {
            around = shops;
        }
        for n in around {
            let Some(m) = c.find_any_mut(n) else { continue; };
            let (g, a, h) = (m.gems, m.gem_atk, m.gem_hp);
            if g != 0 {
                remove_gems();
                c.buff(t, a, h);
                if let Some(tm) = c.find_any_mut(t) { add_to_target(); }
            }
        }
    """)
    recipe, ports = program(engine, nodes, ["3"])
    snippets = (
        ("neighboring_shop_minions()", "c.player_ref(me.side).and_then(|pl| { "
         "let i = pl.shop.iter().position(|s| s.sid == t)?; "
         "let at = |j: usize| pl.shop.get(j).filter(|s| s.item.as_minion().is_some()); "
         "Some([i.checked_sub(1), Some(i + 1)].into_iter().flatten().filter_map(at).map(|s| s.sid).collect()) })"),
        ("remove_gems()", "{ m.add_stats(-a, -h); m.gems = 0; m.gem_atk = 0; m.gem_hp = 0; }"),
        ("add_to_target()", "{ tm.gems += g; tm.gem_atk += a; tm.gem_hp += h; }"),
    )
    for marker, snippet in snippets:
        assert ports.count(marker) == 1
        ports = ports.replace(marker, snippet)
    return recipe, ports


QUALIFIED = re.compile(r"\b(spell|hero_power):\s*Some\(\s*(\|c,\s*me,\s*(?:_|t)\|)\s*"
                       r"((?:\w+::)+\w+\()")


def final_cast_sites(text):
    from rule_remaining_cast import normalized
    import rule_import as engine

    masked = engine.TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    functions = engine.local_flows(text, masked)
    for site in engine.FLOW_SITE.finditer(masked):
        hook = site["field"] or engine.FLOW_HELPERS[site["helper"]]
        if hook != "spell":
            continue
        if site["named"]:
            definition = functions.get(site["named"])
            if not definition or len(definition[0]) != 2 or definition[0][0] != ("me", "Me") or definition[0][1][1] != "EntityId":
                continue
            start, end = site.span("named")
            arg, body = definition[0][1][0], definition[1]
        elif site["actor"] != "me" or not site["arg"]:
            continue
        elif site["brace"]:
            end = engine.close_at(masked, site.start("brace")) + 1
            start, arg = site.start("signature"), site["arg"]
            body = text[site.end():end-1]
        elif site["call"]:
            end = engine.close_at(masked, site.end()-1) + 1
            start, arg = site.start("signature"), site["arg"]
            body = text[site.start("call"):end]
        else:
            continue
        if not re.match(r"\s*,?\s*\)", masked[end:]):
            continue
        body = normalized(body, engine)
        try:
            result = (simple_shared(body, text, engine) or prize_cast(body, text, engine)
                      or tiered_tavern_program(body, engine) or move_gems_program(body, engine))
        except engine.NotProgram:
            continue
        if result:
            yield start, end, hook, arg, *result
    for site in QUALIFIED.finditer(masked):
        end = engine.close_at(masked, site.end()-1) + 1
        if not re.match(r"\s*,?\s*\)", masked[end:]):
            continue
        lowered = prize_cast(normalized(text[site.start(3):end], engine), text, engine)
        if lowered:
            yield site.start(2), end, site[1], "_", *lowered
