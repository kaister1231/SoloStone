"""Reviewed loop and form-replacement callbacks using the typed flow engine."""
import re


def normalized(source, engine):
    return " ".join(engine.TRIVIA.sub(
        lambda m: " " if m[0].startswith("//") else m[0], source
    ).split())


def fill_program(body, live, engine):
    helper = re.search(
        r"^fn (?P<name>\w+)\(c: &mut Ctx, side: Side, mut next: "
        r"impl FnMut\(&mut Ctx\) -> Option<CardId>\) \{", live, re.M
    )
    if not helper:
        return None
    close = engine.close_at(live, helper.end() - 1)
    expected = (
        "let size = c.g.cfg.hand_size; while c.player_ref(side).is_some_and(|p| p.hand.len() < size) { "
        "let Some(x) = next(c) else { break }; if c.give_card(side, x).is_none() { break; } }"
    )
    if normalized(live[helper.end():close], engine) != expected:
        return None
    name = re.escape(helper["name"])
    fixed = re.fullmatch(rf"{name}\(c, me\.side, \|_\| Some\(cid\(({engine.LITERAL})\)\)\);?", body)
    filtered = re.fullmatch(
        rf"let tier = c\.tier\(me\.side\); {name}\(c, me\.side, "
        r"\|c\| c\.random_spell\(\|d\| d\.tier <= tier\)\);?", body
    )
    if fixed:
        setup, source = "", f"Some(cid({fixed[1]}))"
    elif filtered:
        setup, source = "let tier = c.tier(me.side);", "c.random_spell(|d| d.tier <= tier)"
    else:
        return None
    expanded = f"""
        {setup}
        let size = c.g.cfg.hand_size;
        let mut granted = true;
        while granted && c.player_ref(me.side).is_some_and(|p| p.hand.len() < size) {{
            let Some(x) = {source} else {{ break; }};
            granted = c.give_card(me.side, x).is_some();
        }}
    """
    return engine.FlowEmitter().emit(expanded, False, loops=True)


def direct_loop(body, engine):
    shop = (
        "let Some(p) = c.owner[me.side] else { return }; let size = c.g.cfg.hand_size; "
        "while c.g.players[p].hand.len() < size && !c.g.players[p].shop.is_empty() { "
        "let item = c.g.players[p].shop.remove(0).item; c.add_to_hand(me.side, item); } "
        "c.refresh_shop(me.side);"
    )
    buy = (
        "let Some(p) = c.owner[me.side] else { return }; "
        "let sids: Vec<EntityId> = c.g.players[p].shop.iter().map(|s| s.sid).collect(); "
        "for sid in sids { let size = c.g.cfg.hand_size; "
        "if c.player_ref(me.side).is_none_or(|pl| pl.hand.len() >= size) { break; } "
        "let Some(i) = c.g.players[p].shop.iter().position(|s| s.sid == sid) else { continue; }; "
        "let item = c.g.players[p].shop.remove(i).item; c.add_to_hand(me.side, item); }"
    )
    boost = re.fullmatch(
        rf"let size = c\.g\.cfg\.hand_size; while c\.player_ref\(me\.side\)\.is_some_and"
        rf"\(\|p\| p\.hand\.len\(\) < size\) \{{ if c\.give_card\(me\.side, cid\({engine.LITERAL}\)\)"
        r"\.is_none\(\) \{ break; \} \} if let Some\(p\) = c\.player\(me\.side\) \{ "
        r"p\.stats\.spell_atk = p\.stats\.spell_atk\.saturating_add\(3\); "
        r"p\.stats\.spell_hp = p\.stats\.spell_hp\.saturating_add\(3\); \}", body
    )
    if body in (shop, buy) or boost:
        return engine.FlowEmitter().emit(body, False, loops=True)
    return None


def form_program(body, engine):
    form = re.fullmatch(
        r"let Some\(\((?P<tuple>tier, (?:a, h, )?pool)\)\) = c\s*\.find_any\(t\)\s*\.map\(\|m\| "
        r"\(m\.tier, (?P<stats>m\.atk, m\.max_hp, )?m\.pool_entries\(\)\)\) else \{ return; \}; "
        r"let next_tier = \(tier \+ 1\)\.min\(c\.recruit_tier_limit\(me\.side\)\); "
        r"let Some\(new\) = c\.random_minion\(\|d\| d\.tier == next_tier\) else \{ return; \}; "
        r"for \(card, copies\) in pool \{ c\.g\.pool\.put\(card, copies\); \} "
        r"let mut m = c\.new_minion\(me\.side, new\); (?P<write>m\.set_stats\(a, h\); )?"
        r"c\.take_pool_copy\(&mut m\); let observed_form = c\.observe_form\(t\); "
        r"if let Some\(slot\) = c\.find_any_mut\(t\) \{ m\.eid = slot\.eid; \*slot = m; "
        r"c\.finish_form\(observed_form\); \} c\.unfreeze_shop\(t\);", body
    )
    if form is None:
        return None
    has_stats = form["tuple"] != "tier, pool"
    if has_stats != bool(form["stats"]) or has_stats != bool(form["write"]):
        return None
    return engine.FlowEmitter().emit(body, False, loops=True)


def hero_transfer_program(body, engine):
    swap = (
        "let tav = c.tavern_minions(me.side); let Some(&sid) = c.g.rng.pick(&tav) else { return; }; "
        "let Some((s, i)) = c.locate(t) else { return; }; "
        "let Some(pos) = slot_in_shop(c, me.side, sid) else { return; }; "
        "let Some(mut incoming) = c.take_from_shop(me.side, sid) else { return; }; "
        "let outgoing = std::mem::replace(&mut c.boards[s][i], { incoming.attacked = false; incoming }); "
        "shop_insert(c, me.side, pos, outgoing);"
    )
    if body == swap:
        expanded = body.replace(
            "let outgoing = std::mem::replace(&mut c.boards[s][i], { incoming.attacked = false; incoming });",
            "incoming.attacked = false; let outgoing = std::mem::replace(&mut c.boards[s][i], incoming);",
        )
        return engine.FlowEmitter().emit(expanded, False)

    pot = (
        "let m = match c.locate(t) { Some((s, i)) => c.boards[s].remove(i), "
        "None => match c.take_from_shop(me.side, t) { Some(m) => m, None => return, }, }; "
        "c.g.pool.return_minion(&m); let Some(h) = c.power_mut(me.side, me.card) else { return; }; "
        "h.memory.push(db().normal_of(m.card)); if h.memory.len() < 3 { return; } "
        "let pot = std::mem::take(&mut h.memory); let types = pot .iter() "
        ".fold(Races::NONE, |r, x| Races(r.0 | db().get(*x).races.0)); "
        "let tier = c.tier(me.side); c.discover_minion(me.side, me.card, 3, |d| "
        "{ (types.is_none() || d.races.intersects(types)) && d.tier <= tier });"
    )
    if body == pot:
        expanded = body.replace(
            "let m = match c.locate(t) { Some((s, i)) => c.boards[s].remove(i), "
            "None => match c.take_from_shop(me.side, t) { Some(m) => m, None => return, }, };",
            "let target = match c.locate(t) { Some((s, i)) => Some(c.boards[s].remove(i)), "
            "None => c.take_from_shop(me.side, t), }; let Some(m) = target else { return; };",
        )
        return engine.FlowEmitter().emit(expanded, False, matches=True)

    projection = (
        "let Some(p) = c.owner[me.side] else { return }; let board = match c.g.players[p].next_opponent { "
        "Some(o) => c.g.fought_board(o), None => match c.g.eliminated.last() { "
        "Some(&e) if c.g.players[p].next_is_ghost => c.g.fought_board(e), _ => return, }, }; "
        "let mut cards: Vec<CardId> = board.iter().map(|m| db().normal_of(m.card)).collect(); "
        "let mut seen = Vec::new(); cards.retain(|x| { let new = !seen.contains(x); "
        "seen.push(*x); new }); let picks = c.g.rng.sample_indices(cards.len(), 3); "
        "let options = picks .into_iter() .map(|i| Item::Minion(c.new_minion(me.side, cards[i]))) "
        ".collect(); c.offer_discover(me.side, me.card, options);"
    )
    if body == projection:
        return engine.FlowEmitter().emit("""
            let Some(p) = c.owner[me.side] else { return; };
            let opponent = c.g.players[p].next_opponent;
            let selected = if opponent.is_some() {
                opponent
            } else {
                c.g.eliminated.last().copied().filter(|_| c.g.players[p].next_is_ghost)
            };
            let Some(o) = selected else { return; };
            let board = c.g.fought_board(o);
            let mut cards = Vec::new();
            for minion in board.iter() {
                let card = db().normal_of(minion.card);
                if !cards.contains(&card) {
                    cards.push(card);
                }
            }
            let picks = c.g.rng.sample_indices(cards.len(), 3);
            let options = picks.into_iter().map(|i| Item::Minion(c.new_minion(me.side, cards[i]))).collect();
            c.offer_discover(me.side, me.card, options);
        """, False)
    return None


def dragon_event_program(body, engine):
    summoned = (
        "let n = match e { Event::Summoned { side, eid } if *side == me.side && *eid != me.eid "
        "&& c.minion(*eid).is_some_and(|m| m.is(Races::DRAGON)) => { 1 } "
        "Event::Summoned { eid, .. } if *eid == me.eid => { let top = c.g.next_eid as i32; "
        "if let Some(m) = c.minion_mut(me.eid) { m.counter = top; } 0 } "
        "Event::Refreshed { side, .. } if *side == me.side => { let Some(p) = c.owner[me.side] else { return }; "
        "let seen = c.minion(me.eid).map_or(0, |m| m.counter); let shop = &c.g.players[p].shop; "
        "let n = shop .iter() .filter(|s| s.sid as i32 > seen) .filter_map(|s| s.item.as_minion()) "
        ".filter(|m| m.is(Races::DRAGON)) .count() as i32; let top = shop.iter().map(|s| s.sid as i32).max().unwrap_or(seen); "
        "if let Some(m) = c.minion_mut(me.eid) { m.counter = m.counter.max(top); } n } _ => 0, }; "
        "if n > 0 { c.buff(me.eid, n * me.g(), n * me.g()); }"
    )
    if body != summoned:
        return None
    recipe, ports = engine.FlowEmitter().emit("""
        let (n, top, reset) = match e {
            Event::Summoned { side, eid }
                if *side == me.side && *eid != me.eid
                    && c.minion(*eid).is_some_and(|m| m.is(Races::DRAGON)) => (1, None, false),
            Event::Summoned { eid, .. } if *eid == me.eid => (0, Some(c.g.next_eid as i32), true),
            Event::Refreshed { side, .. } if *side == me.side => count_new_dragons(),
            _ => (0, None, false),
        };
        if let Some(top) = top && let Some(m) = c.minion_mut(me.eid) {
            let next = if reset { top } else { m.counter.max(top) };
            m.counter = next;
        }
        if n > 0 {
            c.buff(me.eid, n * me.g(), n * me.g());
        }
    """, True, matches=True)
    counts = """c.owner[me.side].map_or((0, None, false), |p| {
        let seen = c.minion(me.eid).map_or(0, |m| m.counter);
        let shop = &c.g.players[p].shop;
        let n = shop.iter().filter(|s| s.sid as i32 > seen)
            .filter_map(|s| s.item.as_minion()).filter(|m| m.is(Races::DRAGON)).count() as i32;
        let top = shop.iter().map(|s| s.sid as i32).max().unwrap_or(seen);
        (n, Some(top), false)
    })"""
    assert ports.count("count_new_dragons()") == 1
    return recipe, ports.replace("count_new_dragons()", " ".join(counts.split()))


def frozen_shop_event_program(body, engine):
    buddy = re.search(rf"buddy_power\(c, me\.side, ({engine.LITERAL})\)", body)
    if not buddy:
        return None
    expected = (
        "if !matches!(e, Event::Refreshed { side, .. } if *side == me.side) { return; } "
        "let Some(p) = c.owner[me.side] else { return }; let shop = &c.g.players[p].shop; "
        "let top = shop .iter() .filter_map(|s| s.item.as_minion()) .map(|m| m.tier) .max(); "
        "let Some(top) = top else { return }; let cands: Vec<EntityId> = shop .iter() "
        ".filter(|s| s.item.as_minion().is_some_and(|m| m.tier == top)) .map(|s| s.sid) .collect(); "
        "let Some(&orig) = c.g.rng.pick(&cands) else { return; }; "
        "let Some(orig_m) = c.find_any(orig).cloned() else { return; }; let copy = c.full_copy(&orig_m); "
        "let sid = copy.eid; let mut slot = crate::state::ShopSlot::new(sid, Item::Minion(copy)); "
        "slot.frozen = true; let shop = &mut c.g.players[p].shop; let at = shop .iter() "
        ".position(|s| s.sid == orig) .map_or(shop.len(), |i| i + 1); shop.insert(at, slot); "
        "if let Some(s) = shop.iter_mut().find(|s| s.sid == orig) { s.frozen = true; } "
        f"let k = buddy_power(c, me.side, {buddy[1]}) * c.tier(me.side) as i32; "
        "if k > 0 { for t in [orig, sid] { c.buff(t, k, k); } }"
    )
    if body != expected:
        return None
    recipe, ports = engine.FlowEmitter().emit(f"""
        let Event::Refreshed {{ side, .. }} = e else {{ return; }};
        if *side == me.side {{
            let Some(p) = c.owner[me.side] else {{ return; }};
            let Some(cands) = top_shop_candidates() else {{ return; }};
            let Some(&orig) = c.g.rng.pick(&cands) else {{ return; }};
            let Some(orig_m) = c.find_any(orig).cloned() else {{ return; }};
            let (sid, slot) = make_frozen_copy();
            let at = c.g.players[p].shop.iter().position(|s| s.sid == orig)
                .map_or(c.g.players[p].shop.len(), |i| i + 1);
            c.g.players[p].shop.insert(at, slot);
            if let Some(s) = c.g.players[p].shop.iter_mut().find(|s| s.sid == orig) {{ s.frozen = true; }}
            let k = buddy_power(c, me.side, {buddy[1]}) * c.tier(me.side) as i32;
            if k > 0 {{ for t in [orig, sid] {{ c.buff(t, k, k); }} }}
        }}
    """, True)
    candidates = """{
        let shop = &c.g.players[p].shop;
        shop.iter().filter_map(|s| s.item.as_minion()).map(|m| m.tier).max().map(|top| {
            shop.iter().filter(|s| s.item.as_minion().is_some_and(|m| m.tier == top))
                .map(|s| s.sid).collect::<Vec<EntityId>>()
        })
    }"""
    entry = """{
        let copy = c.full_copy(&orig_m);
        let sid = copy.eid;
        let mut slot = crate::state::ShopSlot::new(sid, Item::Minion(copy));
        slot.frozen = true;
        (sid, slot)
    }"""
    for marker, snippet in (("top_shop_candidates()", candidates), ("make_frozen_copy()", entry)):
        assert ports.count(marker) == 1
        source = " ".join(snippet.split())
        # Rust requires a parenthesized block on the right of let-else.
        if marker == "top_shop_candidates()":
            source = f"({source})"
        ports = ports.replace(marker, source)
    return recipe, ports


def remaining_cast_sites(text):
    import rule_import as engine

    masked = engine.TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    for site in engine.FLOW_SITE.finditer(masked):
        field = site["field"] or engine.FLOW_HELPERS[site["helper"]]
        if field not in ("spell", "hero_power", "on_event") or site["actor"] != "me" or not site["arg"]:
            continue
        if site["brace"]:
            close = engine.close_at(masked, site.start("brace"))
            source = text[site.end():close]
        elif site["call"]:
            close = engine.close_at(masked, site.end() - 1)
            source = text[site.start("call"):close + 1]
        else:
            continue
        end = close + 1
        if not re.match(r"\s*,?\s*\)", masked[end:]):
            continue
        body = normalized(source, engine)
        try:
            lowered = (dragon_event_program(body, engine) or frozen_shop_event_program(body, engine)
                       if field == "on_event" else (
                fill_program(body, text, engine)
                or direct_loop(body, engine)
                or form_program(body, engine)
                or (hero_transfer_program(body, engine) if field == "hero_power" else None)
            ))
        except engine.NotProgram:
            continue
        if lowered:
            yield site.start("signature"), end, field, site["arg"], *lowered
