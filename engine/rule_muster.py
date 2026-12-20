"""Control combat snapshots, capped returns and shop replacement iterations."""

import re


def _shop_upgrade(text):
    shop = re.fullmatch(
        r"let Some\(p\) = c\.owner\[me\.side\] else \{ return \}; let up = me\.g\(\) as u8; "
        r"let slots: Vec<\(EntityId, u8, bool\)> = (c\.g\.players\[p\] \.shop \.iter\(\) "
        r"\.map\(\|s\| match &s\.item \{ Item::Minion\(m\) => \(s\.sid, m\.tier, true\), "
        r"Item::Spell \{ card, \.\. \} => \(s\.sid, db\(\)\.get\(\*card\)\.tier, false\), \}\) \.collect\(\)); "
        r"for \(sid, tier, minion\) in slots \{ let t = \(tier \+ up\)\.min\(c\.recruit_tier_limit\(me\.side\)\); "
        r"let Some\(i\) = c\.g\.players\[p\]\.shop\.iter\(\)\.position\(\|s\| s\.sid == sid\) else \{ continue; \}; "
        r"let item = if minion \{ match c\.draw_pool_minion\(me\.side, t, t, Races::NONE\) \{ "
        r"Some\(m\) => Item::Minion\(m\), None => continue, \} \} else \{ "
        r"match c\.random_spell\(\|d\| d\.tier == t\) \{ Some\(s\) => Item::spell\(s\), None => continue, \} \}; "
        r"let new_sid = match &item \{ Item::Minion\(m\) => m\.eid, _ => c\.g\.alloc_eid\(\), \}; "
        r"let old = std::mem::replace\( &mut c\.g\.players\[p\]\.shop\[i\], "
        r"crate::state::ShopSlot::new\(new_sid, item\), \); if let Item::Minion\(m\) = old\.item "
        r"\{ c\.g\.pool\.return_minion\(&m\); \} \}", text
    )
    if not shop:
        return None
    return [("require", "Some(p) = c.owner[me.side]", [
        ("read", f"slots: Vec<(EntityId, u8, bool)> = {shop[1]}", [
            ("each", "(sid, tier, minion) in slots", [
                ("read", "t = (tier + __plan.value(0)).min(c.recruit_tier_limit(me.side))", [
                    ("requirecontinue", "Some(i) = c.g.players[p].shop.iter().position(|s| s.sid == sid)", [
                        ("matchval", ("item", "minion", [
                            ("true", "c.draw_pool_minion(me.side, t, t, Races::NONE).map(Item::Minion)"),
                            ("false", "c.random_spell(|d| d.tier == t).map(Item::spell)"),
                        ]), [
                            ("requirecontinue", "Some(item) = item", [
                                ("read", "new_sid = match &item { Item::Minion(m) => m.eid, _ => c.g.alloc_eid() }", [
                                    ("read", "old = std::mem::replace(&mut c.g.players[p].shop[i], "
                                     "crate::state::ShopSlot::new(new_sid, item))", [
                                        ("with", "Item::Minion(m) = old.item", [
                                            ("set", "c.g.pool.return_minion(&m)", []),
                                        ]),
                                    ]),
                                ]),
                            ]),
                        ]),
                    ]),
                ]),
            ]),
        ]),
    ])], "1/2"


def _muster_nodes(text, field):
    from rule_import import NotProgram

    if field == "battlecry" and (shop := _shop_upgrade(text)):
        return shop
    if field == "battlecry" and (target := _select_spell(text)):
        return target
    if field == "battlecry" and re.fullmatch(
        r"let Some\(p\) = c\.owner\[me\.side\] else \{ return \}; let mut cards = vec!\[\]; "
        r"for q in 0\.\.c\.g\.players\.len\(\) \{ if q == p \{ continue; \} "
        r"let board = c\.g\.fought_board\(q\); let keyed: Vec<\(CardId, i64\)> = board "
        r"\.iter\(\) \.map\(\|m\| \(db\(\)\.normal_of\(m\.card\), m\.tier as i64\)\) \.collect\(\); "
        r"if let Some\(x\) = c\.pick_max\(keyed\) \{ cards\.push\(x\); \} \} "
        r"cards\.truncate\(7\); refresh_with_cards\(c, me\.side, cards\);", text
    ):
        return [("require", "Some(p) = c.owner[me.side]", [
            ("read", "mut cards = vec![]", [
                ("each", "q in 0..c.g.players.len()", [
                    ("if", "q != p", [
                        ("read", "board = c.g.fought_board(q)", [
                            ("read", "keyed: Vec<(CardId, i64)> = board.iter()"
                             ".map(|m| (db().normal_of(m.card), m.tier as i64)).collect()", [
                                ("with", "Some(x) = c.pick_max(keyed)", [("set", "cards.push(x)", [])]),
                            ]),
                        ]),
                    ]),
                ]),
                ("set", "cards.truncate(usize::from(__plan.value(0)))", []),
                ("call", "refresh_with_cards(c, me.side, cards)", []),
            ]),
        ])], "7"
    if field == "deathrattle" and (match := re.fullmatch(
        r"let n = 2 \* me\.g\(\) as usize; let d = db\(\); "
        r"let dead: Vec<\(CardId, i32, i32\)> = (c\.cs\[me\.side\] \.dead \.iter\(\) "
        r"\.filter\(\|r\| \{ let deity = crate::flow::DEITIES \.iter\(\) "
        r"\.any\(\|x\| d\.normal_of\(r\.card\) == d\.id\(x\)\); "
        r"r\.races\.intersects\(Races::ABERRATION\) && !deity \}\) "
        r"\.map\(\|r\| \(r\.card, r\.peak_atk, r\.peak_hp\)\) \.take\(n\) \.collect\(\)); "
        r"let mut pos = me\.pos; for \(card, a, h\) in dead \{ let mut m = c\.new_minion\(me\.side, card\); "
        r"m\.set_stats\(a, h\.max\(1\)\); if c\.summon\(me\.side, pos, m\)\.is_some\(\) \{ "
        r"pos \+= 1; let st = &mut c\.cstats\[me\.side\]; "
        r"st\.returned_max = st \.returned_max \.max\(a\.saturating_add\(h\.max\(1\)\)\.max\(0\) as u32\); \} \}",
        text,
    )):
        return [("read", "n = usize::from(__plan.value(0))", [
            ("read", "d = db()", [
                ("read", f"dead: Vec<(CardId, i32, i32)> = {match[1]}", [
                    ("read", "mut pos = me.pos", [
                        ("each", "(card, a, h) in dead", [
                            ("read", "mut m = c.new_minion(me.side, card)", [
                                ("buff", "m.set_stats(a, h.max(1))", []),
                                ("if", "c.summon(me.side, pos, m).is_some()", [
                                    ("set", "pos += 1", []),
                                    ("read", "st = &mut c.cstats[me.side]", [
                                        ("set", "st.returned_max = st.returned_max"
                                         ".max(a.saturating_add(h.max(1)).max(0) as u32)", []),
                                    ]),
                                ]),
                            ]),
                        ]),
                    ]),
                ]),
            ]),
        ])], "2/4"
    raise NotProgram


def _select_spell(text):
    if text != (
        "let Some(n) = c.minion(me.eid).map(|m| m.counter).filter(|n| *n > 0) else { return; }; "
        "let spell = crate::cards::CardId((n - 1) as u16); let sc = script(spell); "
        "let spec = effect_target_spec(spell).unwrap_or(TargetSpec::None); "
        "let target = if spec == TargetSpec::None { 0 } else if t != 0 { t } "
        "else if c.triggered_battlecries == 0 { return; } else { let opts = c.legal_targets(me.side, spec, 0); "
        "if opts.contains(&me.eid) { me.eid } else if let Some(&t) = c.g.rng.pick(&opts) { t } else { return; } }; "
        "let opt = if sc.is_some_and(|s| s.choose_one) { c.g.rng.below(2) as u8 } else { 0 }; "
        "c.cast_spell(me.side, spell, 0, target, opt);"
    ):
        return None
    return [("require", "Some(n) = c.minion(me.eid).map(|m| m.counter).filter(|n| *n > 0)", [
        ("read", "spell = crate::cards::CardId((n - 1) as u16)", [
            ("read", "(sc, spec) = (script(spell), effect_target_spec(spell).unwrap_or(TargetSpec::None))", [
                ("matchval", ("choice", "(spec == TargetSpec::None, t != 0, c.triggered_battlecries != 0)", [
                    ("(true, _, _)", "Some(0)"),
                    ("(false, true, _)", "Some(t)"),
                    ("(false, false, false)", "None"),
                    ("(false, false, true)", "{ let opts = c.legal_targets(me.side, spec, 0); "
                     "if opts.contains(&me.eid) { Some(me.eid) } else { c.g.rng.pick(&opts).copied() } }"),
                ]), [
                    ("require", "Some(target) = choice", [
                        ("select", ("opt", "sc.is_some_and(|s| s.choose_one)",
                                    "c.g.rng.below(usize::from(__plan.value(0))) as u8", "0"), [
                            ("call", "c.cast_spell(me.side, spell, 0, target, opt)", []),
                        ]),
                    ]),
                ]),
            ]),
        ]),
    ])], "2"


def muster_sites(text):
    from rule_import import FLOW_SITE, FlowEmitter, NotProgram, TRIVIA, close_at, local_flows

    class Emitter(FlowEmitter):
        def bind(self, expr):
            return expr

    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    functions = local_flows(text, masked)
    for site in FLOW_SITE.finditer(masked):
        field = site["field"]
        if field == "battlecry" and site["brace"] and site["actor"] == "me":
            start = site.start("signature")
            finish = close_at(masked, site.start("brace")) + 1
            arg = site["arg"]
            body = text[site.end():finish - 1]
        elif field == "deathrattle" and site["named"]:
            definition = functions.get(site["named"])
            if not definition or definition[0] != [("me", "Me")]:
                continue
            start, finish = site.span("named")
            arg, body = None, definition[1]
        else:
            continue
        if (field == "battlecry") != bool(arg) or not re.match(r"\s*,?\s*\)", masked[finish:]):
            continue
        body = " ".join(TRIVIA.sub(lambda m: " " if m[0].startswith("//") else m[0], body).split())
        try:
            nodes, values = _muster_nodes(body, field)
        except NotProgram:
            continue
        emitter = Emitter()
        ports = emitter.block(nodes, "__plan.start(__event_key)")
        if len(emitter.ops) > 15:
            raise NotProgram
        yield start, finish, field, arg, f"flow 0 {'_'.join(emitter.ops)} {values}", ports


def copied_death_sites(text, provider):
    from rule_import import NotProgram, TRIVIA, close_at, repeat_death_program

    def masked(source):
        return TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), source)

    sites = list(re.finditer(
        r"\bstart_of_combat:\s*Some\((super::buddies_a::copy_leftmost_deathrattles)\)",
        masked(text),
    ))
    if not sites:
        return
    source = masked(provider)
    fn = re.search(
        r"^pub\(super\) fn copy_leftmost_deathrattles\(c: &mut Ctx, me: Me\) \{",
        source,
        re.M,
    )
    if not fn:
        raise NotProgram
    ports_body = provider[fn.end():close_at(source, fn.end() - 1)]
    recipe, ports = repeat_death_program(ports_body, {})
    for site in sites:
        left, right = site.span(1)
        yield left, right, "start_of_combat", None, recipe, ports
