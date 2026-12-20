"""Move snapshot defaults and grade amounts into the core combat plan."""

import re


def _select(parts, binding, has, result, fallback, effects):
    return [("read", f"observed = {parts}", [
        ("select", (binding, has, result, fallback), effects),
    ])]


def snapshot_program(body, hook):
    from rule_import import FlowEmitter, LITERAL, NotProgram, TRIVIA

    plain = " ".join(TRIVIA.sub(lambda m: " " if m[0].startswith("//") else m[0], body).split())
    plain = re.sub(r"c \.(?=\w)", "c.", plain)
    values = None
    read = "observed.is_some()", "observed.unwrap()"
    if hook == "start_of_combat" and plain == (
        "let (a, h) = c.minion(me.eid).map(|m| (m.atk, m.hp)).unwrap_or((0, 0)); "
        "c.buff(me.eid, a.saturating_mul(2), h.saturating_mul(2));"
    ):
        values = "2"
        nodes = _select("c.minion(me.eid).map(|m| (m.atk, m.hp))", "(a, h)", *read, "(0, 0)", [
            ("read", "factor = i32::from(__plan.value(0))", [
                ("buff", "c.buff(me.eid, a.saturating_mul(factor), h.saturating_mul(factor))", []),
            ]),
        ])
    elif hook == "start_of_combat" and plain == (
        "let (a, h) = c.player_ref(me.side) .and_then(|p| p.deity.as_ref()) "
        ".map(|d| (d.atk, d.hp)) .unwrap_or((0, 0)); c.buff(me.eid, a, h);"
    ):
        nodes = _select("c.player_ref(me.side).and_then(|p| p.deity.as_ref()).map(|d| (d.atk, d.hp))",
                        "(a, h)", *read, "(0, 0)", [("buff", "c.buff(me.eid, a, h)", [])])
    elif hook == "start_of_combat" and (pending := re.fullmatch(
        rf"let k = c\.power_mut\(me\.side, me\.card\) \.map\(\|h\| h\.counter\) \.unwrap_or\(0\); "
        rf"let mut m = c\.new_minion\(me\.side, cid\(({LITERAL})\)\); m\.add_stats\(k, k\); "
        r"c\.when_space\(me\.side, crate::engine::SpaceReq::Minion\(m\)\);", plain
    )):
        nodes = _select("c.power_mut(me.side, me.card).map(|h| h.counter)", "k", *read, "0", [
            ("read", f"mut m = c.new_minion(me.side, cid({pending[1]}))", [
                ("buff", "m.add_stats(k, k)", []),
                ("summon", "c.when_space(me.side, crate::engine::SpaceReq::Minion(m))", []),
            ]),
        ])
    elif hook == "deathrattle" and (death := re.fullmatch(
        r"let \(a, h\) = c\.deathrattle_stats\(me\.side, me\.eid\)\.unwrap_or\(\(1, 1\)\); "
        r"let mut m = c\.new_minion\(me\.side, cid\((\w+)\)\); m\.set_stats\(a, h\.max\(1\)\); "
        r"c\.summon\(me\.side, me\.pos, m\);", plain
    )):
        nodes = _select("c.deathrattle_stats(me.side, me.eid)", "(a, h)", *read, "(1, 1)", [
            ("read", f"mut m = c.new_minion(me.side, cid({death[1]}))", [
                ("buff", "m.set_stats(a, h.max(1))", []),
                ("summon", "c.summon(me.side, me.pos, m)", []),
            ]),
        ])
    elif hook == "start_of_combat" and plain == (
        "let best = c.hand_minions(me.side) .into_iter() .map(|(_, a, _)| a) .max() .unwrap_or(0); "
        "c.buff(me.eid, best.saturating_mul(me.g()), 0);"
    ):
        values = "1/2"
        nodes = _select("c.hand_minions(me.side).into_iter().map(|(_, a, _)| a).max()",
                        "best", *read, "0", [
            ("buff", "c.buff(me.eid, best.saturating_mul(i32::from(__plan.value(0))), 0)", []),
        ])
    elif hook == "rally" and plain == (
        "let t = c.tier(me.side) as i32; c.buff_perm(me.side, me.eid, t * me.g(), 0);"
    ):
        values = "1/2"
        nodes = [("read", "tier = c.tier(me.side) as i32", [
            ("buff", "c.buff_perm(me.side, me.eid, tier * i32::from(__plan.value(0)), 0)", []),
        ])]
    elif hook == "avenge" and (source := re.fullmatch(
        rf"let k = 7i32\.saturating_mul\( me\.g\(\) "
        rf"\.saturating_add\(c\.minion\(me\.eid\)\.map_or\(0, \|m\| m\.counter\)\), \); "
        rf"let mut m = c\.new_minion\(me\.side, cid\(({LITERAL})\)\); "
        r"m\.set_stats\(k, k\); let pos = c\.pos_right_of\(me\.eid\); c\.summon\(me\.side, pos, m\); "
        r"c\.counter_perm\(me\.side, me\.eid, me\.g\(\)\);", plain
    )):
        values = "7_1/2"
        nodes = [("read", "grade = i32::from(__plan.value(1))", [
            ("read", "k = i32::from(__plan.value(0)).saturating_mul("
             "grade.saturating_add(c.minion(me.eid).map_or(0, |m| m.counter)))", [
                ("read", f"mut m = c.new_minion(me.side, cid({source[1]}))", [
                    ("buff", "m.set_stats(k, k)", []),
                    ("read", "pos = c.pos_right_of(me.eid)", [
                        ("summon", "c.summon(me.side, pos, m)", []),
                        ("set", "c.counter_perm(me.side, me.eid, grade)", []),
                    ]),
                ]),
            ]),
        ])]
    elif hook == "battlecry" and plain == (
        "let eligible = |m: &Minion| { m.eid != me.eid && !m.golden && db().get(m.card).golden.is_some() "
        "&& crate::script::minion_has(m, crate::script::Hook::Deathrattle) }; "
        "let picks = if me.golden { c.friendly_where(me.side, eligible) } "
        "else if c.minion(t).is_some_and(eligible) { vec![t] } else { vec![] }; "
        "for t in picks { if let Some(m) = c.minion_mut(t) { make_golden(m); } }"
    ):
        nodes = [("read", "eligible = |m: &Minion| m.eid != me.eid && !m.golden "
                  "&& db().get(m.card).golden.is_some() "
                  "&& crate::script::minion_has(m, crate::script::Hook::Deathrattle)", [
            ("select", ("picks", "__plan.golden()", "c.friendly_where(me.side, eligible)",
                        "if c.minion(t).is_some_and(eligible) { vec![t] } else { vec![] }"), [
                ("each", "t in picks", [
                    ("with", "Some(m) = c.minion_mut(t)", [("set", "make_golden(m)", [])]),
                ]),
            ]),
        ])]
    elif hook == "start_of_combat" and (adjacent := re.fullmatch(
        r"let \(a, h\) = hand_stats\(c, me\.side\) \.into_iter\(\) "
        r"\.fold\(\(0, 0\), \|\(a, h\), x\| \(a \+ x\.1, h \+ x\.2\)\); "
        r"buff_adjacent\( c, me, \|m\| m\.is\((Races::[A-Z_]+)\), "
        r"a\.saturating_mul\(me\.g\(\)\), h\.saturating_mul\(me\.g\(\)\), \);", plain
    )):
        values = "1/2"
        nodes = [("read", "(a, h) = hand_stats(c, me.side).into_iter()"
                  ".fold((0, 0), |(a, h), x| (a + x.1, h + x.2))", [
            ("read", "grade = i32::from(__plan.value(0))", [
                ("read", "(a, h) = (a.saturating_mul(grade), h.saturating_mul(grade))", [
                    ("each", "target in c.neighbors(me.eid)", [
                        ("if", f"c.minion(target).is_some_and(|m| m.alive() && m.is({adjacent[1]}))", [
                            ("buff", "c.buff(target, a, h)", []),
                        ]),
                    ]),
                ]),
            ]),
        ])]
    else:
        raise NotProgram
    # Leave exact constants on typed provider methods unless this recipe
    # explicitly owns the value. Avoid incidental reclassification in bind().
    class SnapshotEmitter(FlowEmitter):
        def bind(self, expr):
            return expr

    emitter = SnapshotEmitter()
    ports = emitter.block(nodes, "__plan.start(__event_key)")
    rule = "flow 0 " + "_".join(emitter.ops)
    if values:
        rule += " " + values
    return rule, ports


def snapshot_sites(text):
    from rule_import import FLOW_SITE, NotProgram, TRIVIA, close_at, local_flows

    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    functions = local_flows(text, masked)
    for site in FLOW_SITE.finditer(masked):
        field = site["field"] or ({"soc": "start_of_combat"}.get(site["helper"]))
        if field not in ("start_of_combat", "deathrattle", "rally", "avenge", "battlecry"):
            continue
        if site["named"]:
            fn = functions.get(site["named"])
            if not fn or fn[0] != [("me", "Me")]:
                continue
            start, finish = site.span("named")
            arg, body = None, fn[1]
        elif site["brace"] and site["actor"] == "me":
            arg = site["arg"]
            start = site.start("signature")
            finish = close_at(masked, site.start("brace")) + 1
            body = text[site.end():finish - 1]
        else:
            continue
        if (field in ("rally", "battlecry")) != bool(arg) or not re.match(r"\s*,?\s*\)", masked[finish:]):
            continue
        try:
            recipe, ports = snapshot_program(body, field)
        except NotProgram:
            continue
        yield start, finish, field, arg, recipe, ports
