"""Lower reviewed combat grants, selection and grade-controlled repetitions."""

import re


def _helper(live, name, expected):
    found = re.search(rf"^fn {name}\([^\n]+\) \{{\n(.*?)^\}}", live, re.M | re.S)
    return found and " ".join(found[1].split()) == expected


def _combat_nodes(body, hook, live, functions):
    from rule_import import LITERAL, NotProgram, repeat_death_program

    plain = " ".join(body.split()).rstrip(";")
    if hook == "start_of_combat":
        fixed = re.compile(rf"soc_kw\(c, me\.side, ({LITERAL}), (Kw::[A-Z_]+)\)")
        grants = [fixed.fullmatch(effect.strip()) for effect in plain.split(";")]
        if all(grants) and _helper(live, "soc_kw",
                "for e in c.friendly_where(side, |m| m.is_card(card)) { c.give_kw(e, kw); }"):
            return [
                ("each", f"e in c.friendly_where(me.side, |m| m.is_card({grant[1]}))", [
                    ("buff", f"c.give_kw(e, {grant[2]})", []),
                ]) for grant in grants
            ], None
        random = re.fullmatch(
            r"kw_random\(c, me\.side, (Races::[A-Z_]+), ([1-9][0-9]?), (Kw::[A-Z_]+)\)", plain
        )
        if random and _helper(live, "kw_random",
                "let mut v = c.friendly_where(side, |m| m.is(r)); c.g.rng.shuffle(&mut v); "
                "for e in v.into_iter().take(n) { c.give_kw(e, kw); }"):
            return [("read", f"mut picks = c.friendly_where(me.side, |m| m.is({random[1]}))", [
                ("call", "c.g.rng.shuffle(&mut picks)", []),
                ("each", "e in picks.into_iter().take(usize::from(__plan.value(0)))", [
                    ("buff", f"c.give_kw(e, {random[3]})", []),
                ]),
            ])], random[2]
    if hook == "rally":
        if plain == "gems_on(c, me.side, me.eid, me.g())":
            return [("grade", "", [("buff", "c.play_gem(me.side, me.eid)", [])])], None
        if summon := re.fullmatch(
            r"let pos = c\.pos_right_of\(me\.eid\); c\.summon_card\(me\.side, pos, "
            r"cid\((\w+)\), me\.g\(\) as usize\)", plain
        ):
            return [("read", "pos = c.pos_right_of(me.eid)", [
                ("summon", f"c.summon_card(me.side, pos, cid({summon[1]}), usize::from(__plan.value(0)))", []),
            ])], "1/2"
        discover = re.fullmatch(
            r"let tier = c\.tier\(me\.side\); random_minions\(c, me\.side, me\.g\(\), "
            r"\|d\| \{ d\.races\.intersects\((Races::[A-Z_]+)\) && d\.tier <= tier \}\)", plain
        )
        if discover and _helper(live, "random_minions", "for _ in 0..n { "
                "if let Some(m) = c.random_minion(&f) { c.give_card(side, m); } }"):
            return [("read", "tier = c.tier(me.side)", [
                ("grade", "", [
                    ("with", f"Some(m) = c.random_minion(|d| d.races.intersects({discover[1]}) && d.tier <= tier)", [
                        ("give", "c.give_card(me.side, m)", []),
                    ]),
                ]),
            ])], None
    if hook == "avenge":
        if re.fullmatch(r"give_random_of\(c, me\.side, &\w+, me\.g\(\)\)", plain):
            return repeat_death_program(body, functions), None
        if selection := re.fullmatch(r"get_random\(c, me\.side, \|d\| d\.mech\.has\((Mech::[A-Z_]+)\)\)", plain):
            return [("read", "tier = c.tier(me.side)", [
                ("with", f"Some(m) = c.random_minion(|d| d.tier <= tier && d.mech.has({selection[1]}))", [
                    ("give", "c.give_card(me.side, m)", []),
                ]),
            ])], None
    raise NotProgram


def combat_more_sites(text):
    from rule_import import FLOW_SITE, FlowEmitter, NotProgram, TRIVIA, close_at, local_flows

    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    functions = local_flows(text, masked)
    for site in FLOW_SITE.finditer(masked):
        hook = site["field"]
        if hook not in ("start_of_combat", "rally", "avenge"):
            continue
        arg = site["arg"]
        if site["named"]:
            definition = functions.get(site["named"])
            if not definition:
                continue
            params, body = definition
            if [ty for _, ty in params] != (["Me", "EntityId"] if hook == "rally" else ["Me"]):
                continue
            if params[0][0] != "me":
                continue
            arg = params[1][0] if hook == "rally" else None
            start, end = site.span("named")
        elif site["actor"] == "me":
            start = site.start("signature")
            if site["brace"]:
                end = close_at(masked, site.start("brace")) + 1
                body = text[site.end():end - 1]
            else:
                end = close_at(masked, site.end() - 1) + 1
                body = text[site.start("call"):end]
        else:
            continue
        if (hook == "rally") != bool(arg) or not re.match(r"\s*,?\s*\)", masked[end:]):
            continue
        try:
            body = TRIVIA.sub(lambda m: " " if m[0].startswith("//") else m[0], body)
            nodes, values = _combat_nodes(body, hook, text, functions)
            if isinstance(nodes, tuple):
                recipe, ports = nodes
            else:
                emitter = FlowEmitter()
                ports = emitter.block(nodes, "__plan.start(__event_key)")
                if emitter.numbers or len(emitter.ops) > 15:
                    raise NotProgram
                recipe = "flow 0 " + "_".join(emitter.ops)
                if values:
                    recipe += " " + values
        except NotProgram:
            continue
        yield start, end, hook, arg, recipe, ports
