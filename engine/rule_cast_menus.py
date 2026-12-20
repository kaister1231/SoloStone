"""Construct selected offers and grants through typed, ordered program ports."""
import re


def with_count(engine, expanded, count, *, loops=False, matches=False):
    recipe, ports = engine.FlowEmitter().emit(expanded, False, loops=loops, matches=matches)
    columns = recipe.split()
    operands = columns[3].split("_") if len(columns) > 3 else []
    assert ports.count("reviewed_count()") == 1
    ports = ports.replace("reviewed_count()", f"usize::from(__plan.value({len(operands)}))")
    return " ".join(columns[:3] + ["_".join([*operands, str(count)])]), ports


def offer_made(body, engine):
    golden = body == (
        "discover_made( c, me, |d| d.pools.tier7 && d.golden.is_some(), "
        "|c, x| c.new_minion(me.side, db().golden_of(x)), );"
    )
    reborn = body == (
        "let tier = c.tier(me.side); discover_made( c, me, |d| "
        "d.mech.has(Mech::DEATHRATTLE) && d.tier >= 5 && (d.tier <= 6 || tier >= 7), "
        "|c, x| { let mut m = c.new_minion(me.side, x); m.give(Kw::REBORN); m }, );"
    )
    if not (golden or reborn):
        return None
    setup = "let tier = c.tier(me.side);" if reborn else ""
    filt = ("d.mech.has(Mech::DEATHRATTLE) && d.tier >= 5 && (d.tier <= 6 || tier >= 7)"
            if reborn else "d.pools.tier7 && d.golden.is_some()")
    make = ("let mut item = c.new_minion(me.side, x); item.give(Kw::REBORN);"
            if reborn else "let item = c.new_minion(me.side, db().golden_of(x));")
    return with_count(engine, f"""
        {setup}
        let candidates = c.g.universe.iter().copied()
            .filter(|&card| {{ let d = db().get(card); {filt} }})
            .map(|card| (card, u64::from(c.g.pool.get(card)))).collect();
        let chosen = c.weighted_distinct(candidates, reviewed_count());
        let mut options = Vec::new();
        for x in chosen {{
            {make}
            options.push(Item::Minion(item));
        }}
        c.offer_discover(me.side, me.card, options);
    """.replace(f"{{ let d = db().get(card); {filt} }}",
                filt.replace("d.", "db().get(card).")), 3)


def target_menu(body, engine):
    transform = re.fullmatch(
        r"offer_targeted_transform\(c, me\.side, me\.card, t, 3, \|d\| d\.tier == ([1-7])\);?", body
    )
    if transform:
        return with_count(engine, f"""
            let options = c.minion_options(me.side, reviewed_count(), |d| d.tier == {transform[1]});
            if options.is_empty() {{ return; }}
            let Some(p) = c.player(me.side) else {{ return; }};
            p.discover_targets.push((me.card, t));
            c.offer_discover(me.side, me.card, options);
        """, 3)
    if body == (
        "let cands = choose_one_cards(c, me.side); let picks = c.g.rng.sample_indices(cands.len(), 3); "
        "let options = picks .into_iter() .map(|i| choose_one_item(c, me.side, cands[i])) .collect(); "
        "c.offer_discover(me.side, me.card, options);"
    ):
        return with_count(engine, """
            let candidates = choose_one_cards(c, me.side);
            let picks = c.g.rng.sample_indices(candidates.len(), reviewed_count());
            let mut options = Vec::new();
            for i in picks {
                options.push(choose_one_item(c, me.side, candidates[i]));
            }
            c.offer_discover(me.side, me.card, options);
        """, 3)
    if body == (
        "if c.minion(me.eid).is_none_or(|m| m.counter == WAIT) { return; } "
        "let own = db().normal_of(me.card); let cands = minor_timewarp(c, |d| "
        "{ d.kind == crate::cards::CardKind::Minion && d.cid != own }); let cards = c.g.rng "
        ".sample_indices(cands.len(), 2) .into_iter() .map(|i| { if me.golden "
        "{ db().golden_of(cands[i]) } else { cands[i] } }) .collect(); offer_forms(c, me, cards);"
    ):
        return with_count(engine, """
            if c.minion(me.eid).is_none_or(|m| m.counter == WAIT) { return; }
            let own = db().normal_of(me.card);
            let candidates = minor_timewarp(c, |d| d.kind == crate::cards::CardKind::Minion && d.cid != own);
            let picks = c.g.rng.sample_indices(candidates.len(), reviewed_count());
            let mut options = Vec::new();
            for i in picks {
                let card = if me.golden { db().golden_of(candidates[i]) } else { candidates[i] };
                options.push(card);
            }
            offer_forms(c, me, options);
        """, 2)
    return None


def collect_menu(body, engine):
    many = re.fullmatch(
        r"let options = ([A-Z][A-Z_]+)\.iter\(\)\.map\(\|e\| Item::spell\(cid\(e\)\)\)\.collect\(\); "
        r"c\.offer_discover\(me\.side, me\.card, options\);", body
    )
    if many:
        return engine.FlowEmitter().emit(f"""
            let mut options = Vec::new();
            for e in {many[1]}.iter() {{
                options.push(Item::spell(cid(e)));
            }}
            c.offer_discover(me.side, me.card, options);
        """, False)
    filtered = re.fullmatch(
        r"let last = c \.power_mut\(me\.side, me\.card\) \.and_then\(\|h\| h\.memory\.first\(\)\.copied\(\)\); "
        r"let options = ([A-Z][A-Z_]+) \.iter\(\) \.map\(\|x\| cid\(x\)\) "
        r"\.filter\(\|&x\| Some\(x\) != last\) \.map\(Item::spell\) \.collect\(\); "
        r"c\.offer_discover\(me\.side, me\.card, options\);", body
    )
    if filtered:
        return engine.FlowEmitter().emit(f"""
            let last = c.power_mut(me.side, me.card).and_then(|h| h.memory.first().copied());
            let mut options = Vec::new();
            for x in {filtered[1]}.iter() {{
                let card = cid(x);
                if Some(card) != last {{
                    options.push(Item::spell(card));
                }}
            }}
            c.offer_discover(me.side, me.card, options);
        """, False)
    return None


def undead_grant(body, live, engine):
    jail = re.fullmatch(r"(\w+)\(c, me\.side, t, ([12])\);?", body)
    if not jail:
        return None
    helper = re.search(
        rf"^fn {re.escape(jail[1])}\(c: &mut Ctx, side: Side, t: EntityId, n: usize\) \{{"
        r"\s*c\.destroy\(t\);\s*c\.resolve_deaths\(\);"
        r"\s*(\w+)\(c, side, Races::UNDEAD, n\);\s*\}", live, re.M
    )
    if not helper:
        return None
    picker = re.search(
        rf"^fn {re.escape(helper[1])}\(c: &mut Ctx, side: Side, r: Races, n: usize\) \{{"
        r"\s*let tier = c\.tier\(side\);\s*for _ in 0\.\.n \{"
        r"\s*if let Some\(x\) = c\.random_minion\(\|d\| d\.tier <= tier && d\.races\.intersects\(r\)\) \{"
        r"\s*c\.give_card\(side, x\);\s*\}\s*\}\s*\}", live, re.M
    )
    if not picker:
        return None
    return with_count(engine, """
        c.destroy(t);
        c.resolve_deaths();
        let tier = c.tier(me.side);
        for _ in 0..reviewed_count() {
            if let Some(x) = c.random_minion(|d| d.tier <= tier && d.races.intersects(Races::UNDEAD)) {
                c.give_card(me.side, x);
            }
        }
    """, int(jail[2]))


def menu_sites(text):
    from rule_remaining_cast import normalized
    import rule_import as engine

    masked = engine.TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    for site in engine.FLOW_SITE.finditer(masked):
        field = site["field"] or engine.FLOW_HELPERS[site["helper"]]
        if field not in ("activate", "spell", "hero_power") or site["actor"] != "me" or not site["arg"]:
            continue
        if site["brace"]:
            close = engine.close_at(masked, site.start("brace"))
            source = text[site.end():close]
        elif site["call"]:
            close = engine.close_at(masked, site.end() - 1)
            source = text[site.start("call"):close + 1]
        else:
            continue
        if not re.match(r"\s*,?\s*\)", masked[close + 1:]):
            continue
        body = normalized(source, engine)
        try:
            lowered = (offer_made(body, engine) or target_menu(body, engine)
                       or collect_menu(body, engine) or undead_grant(body, text, engine))
        except engine.NotProgram:
            continue
        if lowered:
            yield site.start("signature"), close + 1, field, site["arg"], *lowered
