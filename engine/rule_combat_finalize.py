"""Model the outstanding direct combat-cast and fixed summon callbacks."""

import re


def finish_program(body, hook):
    from rule_import import FlowEmitter, LITERAL, NotProgram, TRIVIA

    text = " ".join(TRIVIA.sub(lambda m: " " if m[0].startswith("//") else m[0], body).split())
    values = None
    if hook == "start_of_combat" and (match := re.fullmatch(
        r"let k = c\.power_mut\(me\.side, me\.card\)\.map_or\(0, \|h\| h\.counter\); "
        r"if \(1\.\.=4\)\.contains\(&k\) \{ "
        r"c\.cast_spell\(me\.side, cid\((\w+)\[k as usize - 1\]\), 0, 0, 0\); "
        rf"let raptor = cid\(({LITERAL})\); let bit = 1 << \(k - 1\); "
        r"let mark = \|m: &mut Minion\| \{ if db\(\)\.normal_of\(m\.card\) == raptor \{ "
        r"m\.counter \|= bit; \} \}; c\.boards\[me\.side\]\.iter_mut\(\)\.for_each\(mark\); "
        r"if let Some\(p\) = c\.owner\[me\.side\] \{ c\.g\.players\[p\]\.board\.iter_mut\(\)\.for_each\(mark\); \} "
        r"if let Some\(h\) = c\.power_mut\(me\.side, me\.card\) \{ h\.counter = 0; \} \}", text
    )):
        values = "1_4"
        nodes = [("read", "k = c.power_mut(me.side, me.card).map_or(0, |h| h.counter)", [
            ("if", "(i32::from(__plan.value(0))..=i32::from(__plan.value(1))).contains(&k)", [
                ("call", f"c.cast_spell(me.side, cid({match[1]}[k as usize - 1]), 0, 0, 0)", []),
                ("read", f"raptor = cid({match[2]})", [
                    ("read", "bit = 1 << (k - 1)", [
                        ("read", "mark = |m: &mut Minion| { if db().normal_of(m.card) == raptor { m.counter |= bit; } }", [
                            ("each", "m in c.boards[me.side].iter_mut()", [("set", "mark(m)", [])]),
                            ("with", "Some(p) = c.owner[me.side]", [
                                ("each", "m in c.g.players[p].board.iter_mut()", [("set", "mark(m)", [])]),
                            ]),
                            ("with", "Some(h) = c.power_mut(me.side, me.card)", [
                                ("set", "h.counter = 0", []),
                            ]),
                        ]),
                    ]),
                ]),
            ]),
        ])]
    elif hook == "deathrattle" and (summon := re.fullmatch(
        r"let m = c\.new_minion\(me\.side, cid\((\w+)\)\); c\.summon\(me\.side, me\.pos, m\);", text
    )):
        nodes = [("once", "", [
            ("read", f"m = c.new_minion(me.side, cid({summon[1]}))", [
                ("summon", "c.summon(me.side, me.pos, m)", []),
            ]),
        ])]
    else:
        raise NotProgram

    class Emitter(FlowEmitter):
        def bind(self, expression):
            return expression

    emitter = Emitter()
    ports = emitter.block(nodes, "__plan.start(__event_key)")
    if len(emitter.ops) > 15:
        raise NotProgram
    recipe = "flow 0 " + "_".join(emitter.ops)
    return recipe + (" " + values if values else ""), ports


def finish_combat_sites(text):
    from rule_import import FLOW_SITE, NotProgram, TRIVIA, close_at

    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    for site in FLOW_SITE.finditer(masked):
        field = site["field"]
        if field not in ("start_of_combat", "deathrattle") or not site["brace"] or site["actor"] != "me" or site["arg"]:
            continue
        start = site.start("signature")
        finish = close_at(masked, site.start("brace")) + 1
        if not re.match(r"\s*,?\s*\)", masked[finish:]):
            continue
        try:
            recipe, ports = finish_program(text[site.end():finish - 1], field)
        except NotProgram:
            continue
        yield start, finish, field, None, recipe, ports
