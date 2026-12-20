"""Lower filtered Discover and typed numeric cast inputs in reviewed callbacks."""
import re


def outcome(emitter_factory, nodes, values):
    emitter = emitter_factory()
    ports = emitter.block(nodes, "__plan.start(__event_key)")
    if len(emitter.ops) > 15:
        return None
    return "flow 0 " + "_".join(emitter.ops) + " " + values, ports


DISCOVER_HELPER = (
    "let tier = c.tier(me.side); "
    "c.discover_minion(me.side, me.card, 3, |d| f(d, tier));"
)
DISCOVER_DECL = re.compile(
    r"^fn (?P<name>\w+)\(c: &mut Ctx, me: Me, "
    r"f: impl Fn\(&crate::cards::CardDef, u8\) -> bool\) \{", re.M
)
DISCOVER_FILTER = (
    r"d\.(?:tier == \w+|tier <= \w+|"
    r"races\.intersects\(Races::[A-Z_]+\)|mech\.has\(Mech::[A-Z_]+\)|"
    r"kw\.has\(Kw::[A-Z_]+\))"
)


def discover_outcome(body, live, engine):
    helper = DISCOVER_DECL.search(live)
    direct = re.fullmatch(
        r"let tier = c\.tier\(me\.side\); "
        r"c\.discover_minion\(me\.side, me\.card, 3, \|d\| \{ (.+) \}\);", body
    )
    if direct:
        predicate = direct[1]
    elif helper:
        end = engine.close_at(live, helper.end() - 1)
        if " ".join(live[helper.end():end].split()) != DISCOVER_HELPER:
            return None
        selected = re.fullmatch(rf"{re.escape(helper['name'])}\(c, me, \|d, t\| (.+)\)\s*;?", body)
        if not selected:
            return None
        predicate = re.sub(r"\bt\b", "tier", selected[1].removeprefix("{").removesuffix("}").strip())
    else:
        return None
    if not re.fullmatch(rf"{DISCOVER_FILTER}(?: && {DISCOVER_FILTER})*", predicate):
        return None
    return outcome(engine.FlowEmitter, [("read", "tier = c.tier(me.side)", [
        ("read", "count = usize::from(__plan.value(0))", [
            ("read", f"options = c.minion_options(me.side, count, |d| {predicate})", [
                ("call", "c.offer_discover(me.side, me.card, options)", []),
            ]),
        ]),
    ])], "3")


def numeric_outcome(body, engine):
    shapes = [
        (r"let n = (c \.player_ref\(me\.side\) \.map_or\(0, \|p\| p\.stats\.elementals_played_turn\)); "
         r"let k = 4 \* \(1 \+ n\); (spell_buff\(c, me, t, k, k\));",
         "n", "k = i32::from(__plan.value(0)) * (1 + n)", "4"),
        (r"let cast = (c \.player_ref\(me\.side\) \.map\(\|p\| p\.stats\.spells_cast\) \.unwrap_or\(0\)); "
         r"let k = \(1 \+ cast / 3\) \* sc_g\(me\); (sc_buff\(c, me, t, k, k, Kw::NONE\));?",
         "cast", "k = (1 + cast / i32::from(__plan.value(0))) * sc_g(me)", "3"),
        (r"let k = 2 \* \(1 \+ (c \.power_mut\(me\.side, me\.card\) "
         r"\.map\(\|h\| h\.counter / 4\) \.unwrap_or\(0\))\); (c\.buff\(t, k, k\));",
         "counter", "k = i32::from(__plan.value(0)) * (1 + counter)", "2"),
    ]
    for pattern, binding, formula, value in shapes:
        if match := re.fullmatch(pattern, body):
            return outcome(engine.FlowEmitter, [("read", f"{binding} = {match[1]}", [
                ("read", formula, [("buff", match[2], [])]),
            ])], value)
    if body == "let n = 1 + c.g.turn as i32; c.gain_gold(me.side, n);":
        return outcome(engine.FlowEmitter, [
            ("read", "n = i32::from(__plan.value(0)) + c.g.turn as i32", [
                ("give", "c.gain_gold(me.side, n)", []),
            ]),
        ], "1")
    return None


def fallback_discover_outcome(body, engine):
    coin = re.search(r'c\.give_card\(me\.side, cid\(("[A-Za-z0-9_]+")\)\);', body)
    if not coin:
        return None
    key = re.escape(coin[1])
    give = rf"c\.give_card\(me\.side, cid\({key}\)\);"
    choice = (
        r"let \(r, card\) = match c\.find_any\(t\) \{ Some\(m\) => "
        r"\(m\.races, db\(\)\.normal_of\(m\.card\)\), None => return, \}; "
        rf"let r = target_type\(c, r\); if r\.is_none\(\) \{{ {give} return; \}} "
        r"let tier = c\.tier\(me\.side\); if let Some\(x\) = "
        r"(c\.random_minion\(\|d\| d\.races\.intersects\(r\) && d\.cid != card && d\.tier <= tier\)) "
        rf"\{{ c\.give_card\(me\.side, x\); \}} else \{{ {give} \}}"
    )
    if selected := re.fullmatch(choice, body):
        expanded = f"""
            let Some((r, card)) = c.find_any(t).map(|m| (m.races, db().normal_of(m.card))) else {{ return; }};
            let r = target_type(c, r);
            if r.is_none() {{
                c.give_card(me.side, cid({coin[1]}));
                return;
            }}
            let tier = c.tier(me.side);
            match {selected[1]} {{
                Some(x) => c.give_card(me.side, x),
                None => c.give_card(me.side, cid({coin[1]})),
            }}
        """
        return engine.FlowEmitter().emit(expanded, False, matches=True)
    common = (
        rf"let Some\(r\) = c\.most_common_race\(me\.side\) else \{{ {give} return; \}}; "
        r"let tier = c\.tier\(me\.side\); "
        r"let options = c\.minion_options\(me\.side, 3, \|d\| d\.races\.intersects\(r\) && d\.tier <= tier\); "
        rf"if options\.is_empty\(\) \{{ {give} \}} else \{{ c\.offer_discover\(me\.side, me\.card, options\); \}}"
    )
    if re.fullmatch(common, body):
        expanded = f"""
            match c.most_common_race(me.side) {{
                Some(r) => {{
                    let tier = c.tier(me.side);
                    let options = c.minion_options(me.side, 3, |d| d.races.intersects(r) && d.tier <= tier);
                    if options.is_empty() {{
                        c.give_card(me.side, cid({coin[1]}));
                    }} else {{
                        c.offer_discover(me.side, me.card, options);
                    }}
                }}
                None => c.give_card(me.side, cid({coin[1]})),
            }}
        """
        return engine.FlowEmitter().emit(expanded, False, matches=True)
    return None


def sample_outcome(body, engine):
    options = re.fullmatch(
        r"let mut cards = c \.power_mut\(me\.side, me\.card\) "
        r"\.map\(\|h\| h\.memory\.clone\(\)\) \.unwrap_or_default\(\); "
        r"c\.g\.rng\.shuffle\(&mut cards\); let options: Vec<Item> = cards \.into_iter\(\) "
        r"\.take\(3\) \.map\(\|card\| Item::Minion\(c\.new_minion\(me\.side, card\)\)\) "
        r"\.collect\(\); c\.offer_discover\(me\.side, me\.card, options\);", body
    )
    if options:
        return outcome(engine.FlowEmitter, engine.statements("""
            let mut cards = c.power_mut(me.side, me.card).map(|h| h.memory.clone()).unwrap_or_default();
            c.g.rng.shuffle(&mut cards);
            let mut options = Vec::new();
            for card in cards.into_iter().take(usize::from(__plan.value(0))) {
                options.push(Item::Minion(c.new_minion(me.side, card)));
            }
            c.offer_discover(me.side, me.card, options);
        """), "3")
    board = re.fullmatch(
        r"let Some\(p\) = c\.owner\[me\.side\] else \{ return;? \}; "
        r"let Some\(o\) = c\.g\.last_fought\(p\) else \{ return;? \}; "
        r"let board = c\.g\.fought_board\(o\)\.clone\(\); "
        r"let picks = c\.g\.rng\.sample_indices\(board\.len\(\), 3\); "
        r"let options = picks \.into_iter\(\) \.map\(\|i\| \{ let mut m = board\[i\]\.clone\(\); "
        r"m\.eid = c\.g\.alloc_eid\(\); m\.pool_copies = 0; m\.attacked = false; "
        r"m\.combat_only = false; Item::Minion\(m\) \}\) \.collect\(\); "
        r"c\.offer_discover\(me\.side, me\.card, options\);", body
    )
    if board:
        return outcome(engine.FlowEmitter, engine.statements("""
            let Some(p) = c.owner[me.side] else { return; };
            let Some(o) = c.g.last_fought(p) else { return; };
            let board = c.g.fought_board(o).clone();
            let picks = c.g.rng.sample_indices(board.len(), usize::from(__plan.value(0)));
            let mut options = Vec::new();
            for i in picks {
                let mut m = board[i].clone();
                m.eid = c.g.alloc_eid();
                m.pool_copies = 0;
                m.attacked = false;
                m.combat_only = false;
                options.push(Item::Minion(m));
            }
            c.offer_discover(me.side, me.card, options);
        """), "3")
    return None


def event_outcome(body, engine):
    discovered = (
        "let Event::Discovered { side, card, hid } = e else { return; }; "
        "if *side != me.side || !db().get(*card).is_minion() { return; } "
        "let k = me .g() .saturating_add(c.minion(me.eid).map_or(0, |m| m.counter)) .saturating_mul(2); "
        "let in_hand = c .player_ref(me.side) .is_some_and(|p| p.hand.iter().any(|h| h.hid == *hid)); "
        "if in_hand { c.buff(*hid, k, k); } else if let Some(m) = c.player(me.side).and_then(|p| { "
        "let i = p.queue_marks().iter().position(|m| m.hid == *hid)?; p.hand_queue[i].as_minion_mut() "
        "}) { m.add_stats(k, k); } else { return; } c.counter_perm(me.side, me.eid, me.g());"
    )
    if body == discovered:
        return engine.FlowEmitter().emit("""
            let Event::Discovered { side, card, hid } = e else { return; };
            if *side != me.side || !db().get(*card).is_minion() { return; }
            let k = me.g().saturating_add(c.minion(me.eid).map_or(0, |m| m.counter)).saturating_mul(2);
            let in_hand = c.player_ref(me.side).is_some_and(|p| p.hand.iter().any(|h| h.hid == *hid));
            if in_hand {
                c.buff(*hid, k, k);
            } else {
                let Some(m) = c.player(me.side).and_then(|p| {
                    p.queue_marks().iter().position(|m| m.hid == *hid)
                        .and_then(|i| p.hand_queue[i].as_minion_mut())
                }) else { return; };
                m.add_stats(k, k);
            }
            c.counter_perm(me.side, me.eid, me.g());
        """, True)

    attacking = (
        "if !c.combat { return; } match e { Event::Attacks { attacker, .. } => { "
        "if let Some(m) = c.minion_mut(me.eid) { if *attacker == me.eid { "
        "m.counter |= PAGLE_ATTACKING; } else { m.counter &= !PAGLE_ATTACKING; } } } "
        "Event::Killed { side, killer, .. } if *side == me.side && *killer == me.eid => { "
        "let counter = match c.minion(me.eid) { Some(m) => m.counter, "
        "None => c.dead_record(me.side, me.eid).map_or(0, |d| d.counter), }; "
        "if counter & PAGLE_ATTACKING == 0 || counter & PAGLE_USED != 0 { return; } "
        "if let Some(m) = c.minion_mut(me.eid) { m.counter |= PAGLE_USED; } "
        "for _ in 0..me.g() { give_triple_reward(c, me.side); } } _ => {} }"
    )
    if body == attacking:
        return engine.FlowEmitter().emit("""
            if c.combat {
                match e {
                    Event::Attacks { attacker, .. } => {
                        if let Some(m) = c.minion_mut(me.eid) {
                            let flags = if *attacker == me.eid {
                                m.counter | PAGLE_ATTACKING
                            } else {
                                m.counter & !PAGLE_ATTACKING
                            };
                            m.counter = flags;
                        }
                    }
                    Event::Killed { side, killer, .. } if *side == me.side && *killer == me.eid => {
                        let counter = c.minion(me.eid).map(|m| m.counter)
                            .or_else(|| c.dead_record(me.side, me.eid).map(|d| d.counter))
                            .unwrap_or(0);
                        if (counter & PAGLE_ATTACKING != 0 && counter & PAGLE_USED == 0) {
                            if let Some(m) = c.minion_mut(me.eid) { m.counter |= PAGLE_USED; }
                            for _ in 0..me.g() { give_triple_reward(c, me.side); }
                        }
                    }
                    _ => {}
                }
            }
        """, True, matches=True)
    return None


def cast_sites(text):
    import rule_import as engine

    masked = engine.TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    functions = engine.local_flows(text, masked)
    for site in engine.FLOW_SITE.finditer(masked):
        field = site["field"] or engine.FLOW_HELPERS[site["helper"]]
        if field not in ("spell", "hero_power", "on_event"):
            continue
        if site["named"]:
            definition = functions.get(site["named"])
            if field != "on_event" or not definition or definition[0] != [("me", "Me"), ("e", "&Event")]:
                continue
            source = definition[1]
            start, end = site.span("named")
            arg = "e"
        elif site["actor"] != "me" or not site["arg"]:
            continue
        elif site["brace"]:
            close = engine.close_at(masked, site.start("brace"))
            source = text[site.end():close]
            start, end, arg = site.start("signature"), close + 1, site["arg"]
        elif site["call"]:
            close = engine.close_at(masked, site.end() - 1)
            start, end, arg = site.start("signature"), close + 1, site["arg"]
            source = text[site.start("call"):end]
        else:
            continue
        if not re.match(r"\s*,?\s*\)", masked[end:]):
            continue
        body = " ".join(engine.TRIVIA.sub(
            lambda m: " " if m[0].startswith("//") else m[0], source
        ).split())
        lowered = event_outcome(body, engine) if field == "on_event" else (
            discover_outcome(body, text, engine)
            or numeric_outcome(body, engine)
            or fallback_discover_outcome(body, engine)
            or sample_outcome(body, engine)
        )
        if lowered:
            yield start, end, field, arg, *lowered
