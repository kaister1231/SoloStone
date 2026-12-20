"""Lower hero powers that transfer an owned unit or build a buddy offer."""
import re


def sale_program(body, engine):
    key = re.search(rf"\.is_card\(({engine.LITERAL})\)", body)
    if not key:
        return None
    sell = (
        "let Some((_, i)) = c.locate(t) else { return }; "
        "let (a, h) = (c.boards[me.side][i].atk, c.boards[me.side][i].max_hp); "
        f"let extra = {{ let m = &c.boards[me.side][i]; if m.is_card({key[1]}) "
        "{ if m.golden { 2 } else { 1 } } else { 0 } }; c.sell_minion(me.side, i); "
        "let mut others = c.friendly(me.side); c.g.rng.shuffle(&mut others); "
        "for t in others.into_iter().take(1 + extra) { c.buff(t, a, h); }"
    )
    if body == sell:
        return engine.FlowEmitter().emit(f"""
            let Some((_, i)) = c.locate(t) else {{ return; }};
            let m = &c.boards[me.side][i];
            let (a, h) = (m.atk, m.max_hp);
            let extra = if m.is_card({key[1]}) {{ 1 + usize::from(m.golden) }} else {{ 0 }};
            c.sell_minion(me.side, i);
            let mut others = c.friendly(me.side);
            c.g.rng.shuffle(&mut others);
            for t in others.into_iter().take(1 + extra) {{ c.buff(t, a, h); }}
        """, False)

    discover = (
        "let Some((s, i)) = c.locate(t) else { return }; let m = c.boards[s].remove(i); "
        "c.g.pool.return_minion(&m); let k: i32 = c.boards[me.side] .iter() "
        f".filter(|x| x.is_card({key[1]})) .map(|x| if x.golden {{ 2 }} else {{ 1 }}) .sum(); "
        "if k > 0 { c.gain_gold(me.side, k * m.tier as i32); } "
        "let tier = m.tier.saturating_sub(1).max(1); "
        "c.discover_minion(me.side, me.card, 3, |d| d.tier == tier);"
    )
    if body == discover:
        return engine.FlowEmitter().emit(
            body.replace("if x.golden { 2 } else { 1 }", "1 + i32::from(x.golden)"), False
        )
    return None


def swap_program(body, engine):
    body = body.replace("else { return };", "else { return; };")
    if body != (
        "let tav = c.tavern_minions(me.side); let Some(&sid) = c.g.rng.pick(&tav) else { return; }; "
        "let Some((s, i)) = c.locate(t) else { return; }; "
        "let Some(pos) = slot_in_shop(c, me.side, sid) else { return; }; "
        "let Some(mut incoming) = c.take_from_shop(me.side, sid) else { return; }; "
        "let outgoing = std::mem::replace(&mut c.boards[s][i], { incoming.attacked = false; incoming }); "
        "shop_insert(c, me.side, pos, outgoing);"
    ):
        return None
    nodes = engine.statements("""
        let tav = c.tavern_minions(me.side);
        let Some(&sid) = c.g.rng.pick(&tav) else { return; };
        let Some((s, i)) = c.locate(t) else { return; };
        let Some(pos) = slot_in_shop(c, me.side, sid) else { return; };
        let Some(mut incoming) = c.take_from_shop(me.side, sid) else { return; };
        incoming.attacked = false;
        let outgoing = std::mem::replace(&mut c.boards[s][i], incoming);
        shop_insert(c, me.side, pos, outgoing);
    """)
    emitter = engine.FlowEmitter()
    ports = emitter.block(nodes, "__plan.start(__event_key)")
    return f"flow 0 {'_'.join(emitter.ops)}", ports


def quiz_program(body, engine):
    fallback = re.search(rf"\.unwrap_or\(cid\(({engine.LITERAL})\)\);", body)
    if not fallback or body != (
        "let Some(p) = c.owner[me.side] else { return }; let o = match c.g.players[p].next_opponent { "
        "Some(o) => o, None => match c.g.eliminated.last() { Some(&e) if c.g.players[p].next_is_ghost => e, "
        "_ => return, }, }; let board = c.g.fought_board(o); "
        "let theirs: Vec<CardId> = board.iter().map(|m| m.card).collect(); "
        "let plain: Vec<CardId> = theirs.iter().map(|x| db().normal_of(*x)).collect(); "
        "let goldens = board.iter().filter(|m| m.golden).count() as u32; "
        "let main = main_type(board, c.g.lobby_races); let tier = c.g.players[o].tier; "
        f"let right = c.g.rng .pick(&theirs) .copied() .unwrap_or(cid({fallback[1]})); "
        "let fits = |d: &crate::cards::CardDef| d.tier <= tier && !plain.contains(&d.cid); "
        "let Some(wrong) = c .random_minion(|d| { fits(d) && "
        "(d.races.is_none() || main.is_none_or(|t| d.races.intersects(t))) }) "
        ".or_else(|| c.random_minion(fits)) else { return; }; let wrong = match db().get(wrong).golden { "
        "Some(g) if c.g.rng.chance(goldens, theirs.len().max(1) as u32) => g, _ => wrong, }; "
        "if let Some(h) = c.power_mut(me.side, me.card) { h.memory = vec![right]; } "
        "let mut options = vec![right, wrong]; c.g.rng.shuffle(&mut options); "
        "let items = options .into_iter() .map(|x| Item::Minion(c.new_minion(me.side, x))) .collect(); "
        "c.offer_discover(me.side, me.card, items);"
    ):
        return None
    recipe, ports = engine.FlowEmitter().emit(f"""
        let Some(p) = c.owner[me.side] else {{ return; }};
        let Some(o) = c.g.players[p].next_opponent.or_else(||
            c.g.eliminated.last().copied().filter(|_| c.g.players[p].next_is_ghost)
        ) else {{ return; }};
        let (theirs, plain, goldens, main, tier) = read_opponent();
        let right = c.g.rng.pick(&theirs).copied().unwrap_or(cid({fallback[1]}));
        let Some(wrong) = choose_decoy() else {{ return; }};
        let wrong = match db().get(wrong).golden {{
            Some(g) if c.g.rng.chance(goldens, theirs.len().max(1) as u32) => g,
            _ => wrong,
        }};
        if let Some(h) = c.power_mut(me.side, me.card) {{ h.memory = vec![right]; }}
        let mut options = vec![right, wrong];
        c.g.rng.shuffle(&mut options);
        let items = options.into_iter().map(|x| Item::Minion(c.new_minion(me.side, x))).collect();
        c.offer_discover(me.side, me.card, items);
    """, False, matches=True)
    opponent = """{
        let board = c.g.fought_board(o);
        let theirs: Vec<CardId> = board.iter().map(|m| m.card).collect();
        let plain: Vec<CardId> = theirs.iter().map(|x| db().normal_of(*x)).collect();
        let goldens = board.iter().filter(|m| m.golden).count() as u32;
        let main = main_type(board, c.g.lobby_races);
        let tier = c.g.players[o].tier;
        (theirs, plain, goldens, main, tier)
    }"""
    decoy = """({
        let fits = |d: &crate::cards::CardDef| d.tier <= tier && !plain.contains(&d.cid);
        c.random_minion(|d| fits(d) && (d.races.is_none() ||
            main.is_none_or(|t| d.races.intersects(t))))
            .or_else(|| c.random_minion(fits))
    })"""
    return recipe, ports.replace("read_opponent()", " ".join(opponent.split())).replace(
        "choose_decoy()", " ".join(decoy.split())
    )


def reroll_program(body, engine):
    key = re.search(rf"\.is_card\(({engine.LITERAL})\)", body)
    if not key or body != (
        "if let Some(p) = c.owner[me.side] && let Some(i) = c.g.players[p].shop.iter().position(|s| s.sid == t) "
        "&& let Item::Spell { card, .. } = c.g.players[p].shop[i].item { let tier = db().get(card).tier; "
        "if let Some(new) = c.random_spell(|d| d.tier == tier && d.cid != card) { "
        "c.g.players[p].shop[i].item = Item::spell(new); c.g.players[p].shop[i].frozen = false; } return; } "
        "let Some((tier, card, pool)) = c.find_any(t).map(|m| (m.tier, m.card, m.pool_entries())) else { return; }; "
        f"let up = c.boards[me.side] .iter() .filter(|m| m.is_card({key[1]})) "
        ".map(|m| if m.golden { 2 } else { 1 }) .max() .unwrap_or(0); "
        "let tier = (tier + up).min(c.recruit_tier_limit(me.side)); "
        "let Some(new) = c.random_minion(|d| d.tier == tier && d.cid != db().normal_of(card)) else { return; }; "
        "for (card, copies) in pool { c.g.pool.put(card, copies); } let mut m = c.new_minion(me.side, new); "
        "c.take_pool_copy(&mut m); if c.g.players[c.owner[me.side].unwrap_or(0)] .shop .iter() .any(|s| s.sid == t) "
        "{ c.apply_tavern_buffs(me.side, &mut m); } let observed_form = c.observe_form(t); "
        "if let Some(slot) = c.find_any_mut(t) { m.eid = slot.eid; *slot = m; c.finish_form(observed_form); } "
        "c.unfreeze_shop(t);"
    ):
        return None
    recipe, ports = engine.FlowEmitter().emit("""
        match spell_at_target() {
            Some((p, i, card)) => {
                let tier = db().get(card).tier;
                if let Some(new) = c.random_spell(|d| d.tier == tier && d.cid != card) {
                    replace_tavern_spell();
                }
            }
            None => {
                let Some((tier, card, pool)) = c.find_any(t).map(|m| (m.tier, m.card, m.pool_entries())) else { return; };
                let Some(new) = draw_replacement() else { return; };
                for (card, copies) in pool { c.g.pool.put(card, copies); }
                let mut m = prepare_replacement();
                let observed_form = c.observe_form(t);
                if let Some(slot) = c.find_any_mut(t) { replace_minion(); }
                c.unfreeze_shop(t);
            }
        }
    """, False, matches=True)
    snippets = (
        ("spell_at_target()", """c.owner[me.side].and_then(|p| {
            let i = c.g.players[p].shop.iter().position(|s| s.sid == t)?;
            let Item::Spell { card, .. } = c.g.players[p].shop[i].item else { return None; };
            Some((p, i, card))
        })"""),
        ("replace_tavern_spell()", "{ c.g.players[p].shop[i].item = Item::spell(new); "
                                   "c.g.players[p].shop[i].frozen = false; }"),
        ("draw_replacement()", f"""({{
            let up = c.boards[me.side].iter().filter(|m| m.is_card({key[1]}))
                .map(|m| if m.golden {{ 2 }} else {{ 1 }}).max().unwrap_or(0);
            let tier = (tier + up).min(c.recruit_tier_limit(me.side));
            c.random_minion(|d| d.tier == tier && d.cid != db().normal_of(card))
        }})"""),
        ("prepare_replacement()", """{
            let mut m = c.new_minion(me.side, new);
            c.take_pool_copy(&mut m);
            if c.g.players[c.owner[me.side].unwrap_or(0)].shop.iter().any(|s| s.sid == t) {
                c.apply_tavern_buffs(me.side, &mut m);
            }
            m
        }"""),
        ("replace_minion()", "{ m.eid = slot.eid; *slot = m; c.finish_form(observed_form); }"),
    )
    for marker, snippet in snippets:
        assert ports.count(marker) == 1
        ports = ports.replace(marker, " ".join(snippet.split()))
    return recipe, ports


def final_power_sites(text):
    from rule_remaining_cast import normalized
    from rule_cast_menus import with_count
    import rule_import as engine

    masked = engine.TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    for site in engine.FLOW_SITE.finditer(masked):
        hook = site["field"] or engine.FLOW_HELPERS[site["helper"]]
        if hook != "hero_power" or site["actor"] != "me" or not site["brace"]:
            continue
        end = engine.close_at(masked, site.start("brace")) + 1
        if not re.match(r"\s*,?\s*\)", masked[end:]):
            continue
        body = normalized(text[site.end():end-1], engine)
        try:
            lowered = (sale_program(body, engine) or swap_program(body, engine)
                       or quiz_program(body, engine) or reroll_program(body, engine))
        except engine.NotProgram:
            continue
        if lowered:
            yield site.start("signature"), end, hook, site["arg"], *lowered
    calls = re.compile(
        r"\bhero_power:\s*Some\(\s*(\|c,\s*me,\s*_\|)\s*"
        r"quests::discover_buddy\(c, me\.side, me\.card\)"
    )
    for site in calls.finditer(masked):
        if not re.match(r"\s*,?\s*\)", masked[site.end():]):
            continue
        lowered = with_count(engine, """
            let candidates = quests::buddies_up_to_tier(c, me.side);
            let picks = c.g.rng.sample_indices(candidates.len(), reviewed_count());
            let mut options = Vec::new();
            for i in picks {
                options.push(Item::Minion(c.new_minion(me.side, candidates[i])));
            }
            c.offer_discover(me.side, me.card, options);
        """, 3)
        yield site.start(1), site.end(), "hero_power", "_", *lowered
