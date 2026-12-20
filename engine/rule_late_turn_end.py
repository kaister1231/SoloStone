"""Lower the remaining reviewed end-turn grants and stat changes."""

import re


def end_turn_program(body, functions, live):
    from rule_import import FlowEmitter, LITERAL, NotProgram, TRIVIA, repeat_death_program

    plain = " ".join(TRIVIA.sub(lambda m: " " if m[0].startswith("//") else m[0], body).split())
    plain = re.sub(r"c \.(?=\w)", "c.", plain)
    values = None
    if grant := re.fullmatch(
        rf"const UPS: \[&str; 5\] = \[ (?:{LITERAL}, ){{5}}\]; for _ in 0\.\.me\.g\(\) \{{ "
        r"let i = c\.g\.rng\.below\(UPS\.len\(\)\); "
        r"super::heroes_special::improve_conviction\(c, me\.side, cid\(UPS\[i\]\)\); \}",
        plain,
    ):
        prelude, rest = grant[0].split("for _", 1)
        nodes = [("grade", "", [
            ("read", "i = c.g.rng.below(UPS.len())", [
                ("call", "super::heroes_special::improve_conviction(c, me.side, cid(UPS[i]))", []),
            ]),
        ])]
    elif tier := re.fullmatch(
        r"let tier = c\.tier\(me\.side\); random_minions\(c, me\.side, me\.g\(\), "
        r"\|d\| d\.tier == tier\);", plain
    ):
        from rule_combat_more import _helper

        if not _helper(live, "random_minions",
                       "for _ in 0..n { if let Some(m) = c.random_minion(&f) { c.give_card(side, m); } }"):
            raise NotProgram
        prelude = ""
        nodes = [("read", "tier = c.tier(me.side)", [
            ("grade", "", [("with", "Some(m) = c.random_minion(|d| d.tier == tier)", [
                ("give", "c.give_card(me.side, m)", []),
            ])]),
        ])]
    elif plain == "let t = c.tier(me.side) as i32; c.buff(me.eid, 0, t * me.g());":
        values, prelude = "1/2", ""
        nodes = [("read", "tier = c.tier(me.side) as i32", [
            ("buff", "c.buff(me.eid, 0, tier * i32::from(__plan.value(0)))", []),
        ])]
    elif plain == "c.counter_perm(me.side, me.eid, me.g());":
        values, prelude = "1/2", ""
        nodes = [("read", "grade = i32::from(__plan.value(0))", [
            ("set", "c.counter_perm(me.side, me.eid, grade)", []),
        ])]
    elif plain == (
        "let k = 1 + c.player_ref(me.side) .map_or(0, |p| p.stats.battlecries_triggered); "
        "c.buff(me.eid, 2 * me.g() * k, 2 * me.g() * k);"
    ):
        values, prelude = "2/4_1", ""
        nodes = [("read", "count = c.player_ref(me.side).map_or(0, |p| p.stats.battlecries_triggered)", [
            ("read", "amount = __plan.scale_value(0, 1, count)", [
                ("buff", "c.buff(me.eid, amount, amount)", []),
            ]),
        ])]
    elif missing := re.fullmatch(
        rf"let missing = c\.player_ref\(me\.side\)\.map_or\(0, \|p\| \{{ "
        rf"let patchwerk = p\.hero == Some\(crate::cardid!\(({LITERAL})\)\); "
        r"\(if patchwerk \{ 60 \} else \{ 30 \} - p\.health\)\.max\(0\) \}\); "
        r"let k = 1 \+ missing; let Some\(\(s, i\)\) = c\.locate\(me\.eid\) else \{ return; \}; "
        r"let mut targets = vec!\[\]; if i > 0 \{ targets\.push\(c\.boards\[s\]\[i - 1\]\.eid\); \} "
        r"if me\.golden && i \+ 1 < c\.boards\[s\]\.len\(\) \{ targets\.push\(c\.boards\[s\]\[i \+ 1\]\.eid\); \} "
        r"for t in targets \{ c\.buff\(t, 0, k\); \}", plain
    ):
        values, prelude = "1", ""
        nodes = [("read", "missing = c.player_ref(me.side).map_or(0, |p| { "
                  f"let patchwerk = p.hero == Some(crate::cardid!({missing[1]})); "
                  "(if patchwerk { 60 } else { 30 } - p.health).max(0) })", [
            ("read", "k = i32::from(__plan.value(0)) + missing", [
                ("require", "Some((s, i)) = c.locate(me.eid)", [
                    ("read", "mut targets = vec![]", [
                        ("if", "i > 0", [("set", "targets.push(c.boards[s][i - 1].eid)", [])]),
                        ("if", "__plan.golden() && i + 1 < c.boards[s].len()", [
                            ("set", "targets.push(c.boards[s][i + 1].eid)", []),
                        ]),
                        ("each", "target in targets", [("buff", "c.buff(target, 0, k)", [])]),
                    ]),
                ]),
            ]),
        ])]
    elif re.fullmatch(r"(?:give_random_of\(c, me\.side, &\w+, me\.g\(\)\)|"
                      r"\w+\(c, me\.side, me\.g\(\)\))\s*;?", plain):
        return repeat_death_program(body, functions)
    else:
        raise NotProgram

    class Emitter(FlowEmitter):
        def bind(self, source):
            return source

    emitter = Emitter()
    ports = emitter.block(nodes, "__plan.start(__event_key)")
    recipe = "flow 0 " + "_".join(emitter.ops)
    return recipe + (" " + values if values else ""), prelude + ports


def late_end_turn_sites(text):
    from rule_import import FLOW_SITE, NotProgram, TRIVIA, close_at, local_flows

    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    functions = local_flows(text, masked)
    for site in FLOW_SITE.finditer(masked):
        if site["field"] != "end_of_turn":
            continue
        if site["named"]:
            definition = functions.get(site["named"])
            if not definition or definition[0] != [("me", "Me")]:
                continue
            start, end = site.span("named")
            body = definition[1]
        elif site["actor"] == "me" and not site["arg"]:
            start = site.start("signature")
            if site["brace"]:
                end = close_at(masked, site.start("brace")) + 1
                body = text[site.end():end - 1]
            else:
                end = close_at(masked, site.end() - 1) + 1
                body = text[site.start("call"):end]
        else:
            continue
        if not re.match(r"\s*,?\s*\)", masked[end:]):
            continue
        try:
            recipe, ports = end_turn_program(body, functions, text)
        except NotProgram:
            continue
        yield start, end, "end_of_turn", None, recipe, ports
