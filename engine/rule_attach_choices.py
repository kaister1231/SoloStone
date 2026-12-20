"""Lower direct attachment grants, summon order and bounded discovery."""

import re


def attach_choice_program(body):
    from rule_import import FlowEmitter, LITERAL, NotProgram, TRIVIA

    plain = " ".join(TRIVIA.sub(lambda m: " " if m[0].startswith("//") else m[0], body).split())
    values = None
    if summon := re.fullmatch(
        r"let m = c\.new_minion\(me\.side, cid\((\w+)\)\); let pos = c\.boards\[me\.side\]\.len\(\); "
        r"c\.summon\(me\.side, pos, m\);", plain
    ):
        nodes = [("once", "", [
            ("read", f"m = c.new_minion(me.side, cid({summon[1]}))", [
                ("read", "pos = c.boards[me.side].len()", [
                    ("summon", "c.summon(me.side, pos, m)", []),
                ]),
            ]),
        ])]
    elif sample := re.fullmatch(
        r"let picks = c\.g\.rng\.sample_indices\((\w+)\.len\(\), ([1-9][0-9]?)\); "
        r"let options = picks \.into_iter\(\) \.map\(\|i\| "
        r"Item::Minion\(c\.new_minion\(me\.side, cid\(\1\[i\]\)\)\)\) \.collect\(\); "
        r"c\.offer_discover\(me\.side, me\.card, options\);", plain
    ):
        values = sample[2]
        nodes = [("read", f"picks = c.g.rng.sample_indices({sample[1]}.len(), __plan.value(0).into())", [
            ("read", "mut options = Vec::new()", [
                ("each", "i in picks", [
                    ("set", f"options.push(Item::Minion(c.new_minion(me.side, cid({sample[1]}[i]))))", []),
                ]),
                ("call", "c.offer_discover(me.side, me.card, options)", []),
            ]),
        ])]
    elif grant := re.fullmatch(
        rf"give_n\(c, me\.side, ({LITERAL}), 1\); "
        rf"let mut m = c\.new_minion\(me\.side, cid\(({LITERAL})\)\); "
        r"m\.set_base_stats\(([1-9][0-9]?), ([1-9][0-9]?)\); m\.give\((Kw::[A-Z_]+)\); "
        r"c\.add_to_hand\(me\.side, Item::Minion\(m\)\);", plain
    ):
        values = f"{grant[3]}_{grant[4]}"
        nodes = [
            ("once", "", [("give", f"c.give_card(me.side, cid({grant[1]}))", [])]),
            ("read", f"mut m = c.new_minion(me.side, cid({grant[2]}))", [
                ("set", "m.set_base_stats(__plan.value(0).into(), __plan.value(1).into())", []),
                ("set", f"m.give({grant[5]})", []),
                ("give", "c.add_to_hand(me.side, Item::Minion(m))", []),
            ]),
        ]
    elif discover := re.fullmatch(
        r"let tier = c\.tier\(me\.side\); c\.discover_minion\(me\.side, me\.card, ([1-9][0-9]?), "
        r"\|d\| \{ d\.tier <= tier && d\.mech\.has\((Mech::[A-Z_]+)\) \}\);", plain
    ):
        values = discover[1]
        nodes = [("read", "tier = c.tier(me.side)", [
            ("call", "c.discover_minion(me.side, me.card, __plan.value(0).into(), "
             f"|d| d.tier <= tier && d.mech.has({discover[2]}))", []),
        ])]
    elif prize := re.fullmatch(
        r"super::darkmoon::discover_prize\(c, me\.side, me\.card, ([1-9][0-9]?)\)\s*;?",
        plain,
    ):
        values = prize[1] + "_3"
        nodes = [("read", "cands: Vec<CardId> = db().iter().filter("
                  "|d| d.prize_tier == __plan.value(0) && d.normal.is_none()).map(|d| d.cid).collect()", [
            ("read", "picks = c.g.rng.sample_indices(cands.len(), __plan.value(1).into())", [
                ("read", "mut options = Vec::new()", [
                    ("each", "i in picks", [
                        ("read", "x = cands[i]", [
                            ("select", ("item", "db().get(x).is_minion()",
                                        "Item::Minion(c.new_minion(me.side, x))", "Item::spell(x)"), [
                                ("set", "options.push(item)", []),
                            ]),
                        ]),
                    ]),
                    ("call", "c.offer_discover(me.side, me.card, options)", []),
                ]),
            ]),
        ])]
    elif plain == "bait_type(c, me.side, me.card);" or (compass := re.fullmatch(
        r"free_refreshes\(c, me\.side, ([1-9][0-9]?)\); "
        r"super::trinkets_p2::compass_type\(c, me\.side, me\.card\);", plain
    )):
        nodes = []
        if plain != "bait_type(c, me.side, me.card);":
            values = compass[1]
            nodes.append(("with", "Some(p) = c.player(me.side)", [
                ("set", "p.free_refreshes += i32::from(__plan.value(0))", []),
            ]))
        nodes.append(("if", "c.card_data(me.side, me.card) == 0", [
            ("read", "lobby: Vec<Races> = c.g.lobby_races.iter().collect()", [
                ("read", "race = c.most_common_race_ex(me.side, true)"
                 ".or_else(|| c.g.rng.pick(&lobby).copied()).unwrap_or(Races::NONE)", [
                    ("set", "c.set_card_data(me.side, me.card, race.0 as i32)", []),
                ]),
            ]),
        ]))
    else:
        raise NotProgram
    emitter = FlowEmitter()
    ports = emitter.block(nodes, "__plan.start(__event_key)")
    if emitter.numbers:
        raise NotProgram
    recipe = "flow 0 " + "_".join(emitter.ops)
    return recipe + (" " + values if values else ""), ports


def attach_choice_sites(text):
    from rule_import import FLOW_SITE, NotProgram, TRIVIA, close_at

    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    for site in re.finditer(
        r"\bon_attach:\s*Some\(\s*(?P<entry>\|c, me\|\s*"
        r"(?P<body>super::darkmoon::discover_prize\(c, me\.side, me\.card, [1-9][0-9]?\)))\s*\)",
        masked,
    ):
        recipe, ports = attach_choice_program(text[site.start("body"):site.end("body")])
        yield site.start("entry"), site.end("entry"), "on_attach", None, recipe, ports
    for site in FLOW_SITE.finditer(masked):
        if site["field"] != "on_attach" or site["actor"] != "me" or site["arg"]:
            continue
        start = site.start("signature")
        if site["brace"]:
            finish = close_at(masked, site.start("brace")) + 1
            body = text[site.end():finish - 1]
        else:
            finish = close_at(masked, site.end() - 1) + 1
            body = text[site.start("call"):finish]
        if not re.match(r"\s*,?\s*\)", masked[finish:]):
            continue
        try:
            recipe, ports = attach_choice_program(body)
        except NotProgram:
            continue
        yield start, finish, "on_attach", None, recipe, ports
