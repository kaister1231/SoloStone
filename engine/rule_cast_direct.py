"""Lower direct casts into typed values, ordered effects and optional targets."""
import re


def program(engine, nodes, values):
    emitter = engine.FlowEmitter()
    emitter.numbers.extend(values)
    ports = emitter.block(nodes, "__plan.start(__event_key)")
    assert 2 <= len(emitter.ops) <= 15 and emitter.effects
    return f"flow 0 {'_'.join(emitter.ops)} " + "_".join(emitter.numbers), ports


def direct_body(body, engine):
    if keyword := re.fullmatch(r"c\.(give_kw|give_kw_temp)\(t, Kw::(DIVINE_SHIELD|REBORN)\);?", body):
        amount = {"DIVINE_SHIELD": 2, "REBORN": 8}[keyword[2]]
        return program(engine, [("read", "keyword = Kw(u32::from(__plan.value(0)))", [
            ("buff", f"c.{keyword[1]}(t, keyword)", []),
        ])], [str(amount)])

    if body in (
        "c.refresh_shop_with(me.side, Races::NONE, true)",
        "let r = races_of(c, t); c.refresh_shop_with(me.side, r, false);",
    ):
        arg = "races_of(c, t)" if body.startswith("let") else "Races::NONE"
        value = "0" if body.startswith("let") else "1"
        return program(engine, [("read", f"races = {arg}", [
            ("read", "spells = __plan.value(0) != 0", [
                ("call", "c.refresh_shop_with(me.side, races, spells)", []),
            ]),
        ])], [value])

    if body == "c.ask_followup(me.side, me.card, t, 0, TargetSpec::FriendlyOrTavern)":
        return program(engine, [("read", "data = i32::from(__plan.value(0))", [
            ("call", "c.ask_followup(me.side, me.card, t, data, TargetSpec::FriendlyOrTavern)", []),
        ])], ["0"])

    if body == "give_random_bonus_keyword(c, t)":
        return engine.FlowEmitter().emit("""
            let have = c.find_any(t).map(|m| m.kw).unwrap_or(Kw::NONE);
            let missing: Vec<Kw> = BONUS_KWS.iter().copied().filter(|k| !have.has(*k)).collect();
            let pool = if missing.is_empty() { BONUS_KWS.to_vec() } else { missing };
            if let Some(&k) = c.g.rng.pick(&pool) {
                c.give_kw(t, k);
            }
        """, False)

    if body == (
        "schedule( c, me.side, Scheduled { turns_left: 1, script: me.card, "
        "target: 0, a: 0, b: 0, if_won: false, }, );"
    ):
        return program(engine, [("read", "turns = __plan.value(0).into()", [
            ("call", "schedule(c, me.side, Scheduled { turns_left: turns, script: me.card, "
             "target: 0, a: 0, b: 0, if_won: false })", []),
        ])], ["1"])

    if data := re.fullmatch(
        r"let wb = cid\(([A-Z][A-Z_0-9]+)\); let n = c\.card_data\(me\.side, wb\); "
        r"c\.set_card_data\(me\.side, wb, n \+ 2\);", body
    ):
        return program(engine, [("read", f"wb = cid({data[1]})", [
            ("read", "n = c.card_data(me.side, wb)", [
                ("set", "c.set_card_data(me.side, wb, n + i32::from(__plan.value(0)))", []),
            ]),
        ])], ["2"])

    if body == "c.add_player_effect(me.side, me.card, 1); new_recruit(c, me.side);":
        return engine.FlowEmitter().emit(body, False)

    if body == (
        "let (ea, eh) = c.spell_extra(me.side); "
        "buff_deity(c, me.side, me.eid, Some(me.card), ea.saturating_add(7), eh.saturating_add(7))"
    ):
        return program(engine, [("read", "(ea, eh) = c.spell_extra(me.side)", [
            ("read", "amount = i32::from(__plan.value(0))", [
                ("buff", "buff_deity(c, me.side, me.eid, Some(me.card), "
                 "ea.saturating_add(amount), eh.saturating_add(amount))", []),
            ]),
        ])], ["7"])

    roll = re.fullmatch(
        r"let roll = 1 \+ c\.g\.rng\.below\(6\) as i32; c\.gain_gold\(me\.side, roll\); "
        r"let who = c\.who\(me\.side\); c\.g\.log\(\|\| format!\((\"[^\n]+\")\)\); "
        r"if let Some\(h\) = c\.power_mut\(me\.side, me\.card\) \{ h\.cooldown = roll as u8; \}",
        body,
    )
    if roll:
        return program(engine, [("read", "roll = i32::from(__plan.value(0)) "
                                  "+ c.g.rng.below(usize::from(__plan.value(1))) as i32", [
            ("give", "c.gain_gold(me.side, roll)", []),
            ("read", "who = c.who(me.side)", [
                ("call", f"c.g.log(|| format!({roll[1]}))", []),
                ("with", "Some(h) = c.power_mut(me.side, me.card)", [
                    ("set", "h.cooldown = roll as u8", []),
                ]),
            ]),
        ])], ["1", "6"])

    if body == "discover_timewarp(c, me, 5, 1, false)":
        return program(engine, engine.statements("""
            let cands = super::timewarp::discover_cards(c, me.side, __plan.value(0) == 5,
                i32::from(__plan.value(1)), usize::from(__plan.value(2)), __plan.value(3) != 0);
            let mut options = Vec::new();
            for card in cands {
                if db().get(card).is_minion() {
                    options.push(Item::Minion(c.new_minion(me.side, card)));
                } else {
                    options.push(Item::spell(card));
                }
            }
            c.offer_discover(me.side, me.card, options);
        """), ["5", "1", "3", "0"])

    if body == (
        "darkmoon::discover_prize(c, me.side, me.card, 3); schedule( c, me.side, Scheduled { "
        "turns_left: BIG_WINNER_TURNS, script: me.card, target: 0, a: 0, b: 0, if_won: false, }, );"
    ):
        return program(engine, [
            ("call", "darkmoon::discover_prize(c, me.side, me.card, __plan.value(0).into())", []),
            ("call", "schedule(c, me.side, Scheduled { turns_left: BIG_WINNER_TURNS, "
             "script: me.card, target: 0, a: 0, b: 0, if_won: false })", []),
        ], ["3"])
    return None


def direct_cast_sites(text):
    from rule_remaining_cast import normalized
    from rule_cast import numeric_outcome
    import rule_import as engine

    masked = engine.TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    functions = engine.local_flows(text, masked)
    for site in engine.FLOW_SITE.finditer(masked):
        field = site["field"] or engine.FLOW_HELPERS[site["helper"]]
        if field not in ("spell", "hero_power"):
            continue
        if site["named"]:
            definition = functions.get(site["named"])
            if not definition or definition[0] != [("me", "Me"), ("t", "EntityId")]:
                continue
            start, end = site.span("named")
            arg, source = "t", definition[1]
        elif not site["arg"]:
            continue
        elif site["brace"]:
            close = engine.close_at(masked, site.start("brace"))
            start, end, arg = site.start("signature"), close + 1, site["arg"]
            source = text[site.end():close]
        elif site["call"]:
            close = engine.close_at(masked, site.end() - 1)
            start, end, arg = site.start("signature"), close + 1, site["arg"]
            source = text[site.start("call"):end]
        else:
            continue
        if not re.match(r"\s*,?\s*\)", masked[end:]):
            continue
        if site["actor"] in ("_me", "_") and re.search(r"\bme\b", source):
            continue
        body = normalized(source, engine)
        try:
            result = direct_body(body, engine)
            if result is None and site["named"]:
                result = numeric_outcome(body, engine)
        except engine.NotProgram:
            continue
        if result:
            yield start, end, field, arg, *result
