"""Lower scheduled callbacks with explicitly modeled payload reads."""

import re


def scheduled_sites(text, emitter, close_at, trivia, local_functions, expand, reject):
    masked = trivia.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    functions = local_functions(text, masked)
    for site in re.finditer(r"\bscheduled:\s*Some\(\s*", masked):
        start = site.end()
        end = close_at(masked, masked.index("(", site.start()))
        end = start + len(masked[start:end].rstrip())
        original = text[start:end]
        closure = re.fullmatch(r"\|c,\s*me,\s*(\w+)\|\s*(.*)", original.strip(), re.S)
        uses_payload = False
        if closure:
            original_body = closure[2].strip()
            if original_body.startswith("{") and original_body.endswith("}"):
                original_body = original_body[1:-1]
            uses_payload = closure[1] != "_" and bool(re.search(rf"\b{closure[1]}\b", original_body))
        elif re.fullmatch(r"\w+", original):
            definition = re.search(
                rf"^fn {original}\(c: &mut Ctx, me: Me, (?P<unused>_\w+): &Scheduled\) "
                r"\{\n(?P<body>.*?)^\}",
                text,
                re.M | re.S,
            )
            if definition is None or re.search(rf"\b{definition['unused']}\b", definition["body"]):
                continue
            original_body = definition["body"]
        else:
            continue

        try:
            if uses_payload:
                recipe, ports = emit_payload(original_body, closure[1], emitter, reject)
            else:
                recipe, ports = emit_scheduled(original_body, text, functions, emitter, expand, reject)
        except reject:
            continue
        yield start, end, "scheduled", None, recipe, ports


def emit_payload(body, argument, emitter, reject):
    plain = " ".join(body.strip().rstrip(";").split())
    if plain == f"c.gain_gold(me.side, {argument}.a)":
        rewritten = "let amount = payload_a(); c.gain_gold(me.side, amount);"
        quantities = "0"
    elif plain == (
        "let (ea, eh) = c.spell_extra(me.side); "
        f"c.buff(me.eid, {argument}.a.saturating_add(ea), {argument}.b.saturating_add(eh))"
    ):
        rewritten = (
            "let (ea, eh) = c.spell_extra(me.side); "
            "let a = payload_a(); let h = payload_b(); c.buff(me.eid, a, h);"
        )
        quantities = "0_1"
    else:
        raise reject

    class PayloadEmitter(emitter):
        def value_decision(self):
            return True

    recipe, ports = PayloadEmitter().emit(rewritten, False)
    payload = "[__scheduled.a, __scheduled.b]"
    if quantities == "0":
        ports = ports.replace("payload_a()", f"__plan.payload_value(0, {payload})")
    else:
        ports = ports.replace("payload_a()", f"__plan.add_payload_value(0, {payload}, ea)")
        ports = ports.replace("payload_b()", f"__plan.add_payload_value(1, {payload}, eh)")
    return f"{recipe} {quantities}", ports


def emit_scheduled(body, live, functions, emitter, expand, reject):
    expanded = ""
    try:
        return emitter().emit(body, False)
    except reject:
        pass
    try:
        expanded = expand(functions, body, None)
        return emitter().emit(expanded, False)
    except reject:
        pass
    payout = re.fullmatch(
        r"let Some\(p\) = c\.player_ref\(me\.side\) else \{ return; \}; "
        r"let n = if p\.stats\.won_last \{ (?P<won>\d+) \} "
        r"else if p\.stats\.tied_last \{ (?P<tied>\d+) \} else \{ (?P<lost>\d+) \}; "
        r"c\.gain_gold\(me\.side, n\);",
        " ".join(body.split()),
    )
    if payout is not None:
        return emitter().emit(
            "let Some(p) = c.player_ref(me.side) else { return; }; "
            f"if p.stats.won_last {{ c.gain_gold(me.side, {payout['won']}); }} "
            f"else {{ if p.stats.tied_last {{ c.gain_gold(me.side, {payout['tied']}); }} "
            f"else {{ c.gain_gold(me.side, {payout['lost']}); }} }}",
            False,
        )
    repeat = re.fullmatch(
        r"darkmoon::discover_prize\(c, me\.side, me\.card, (?P<tier>\d+)\); "
        r"schedule\( c, me\.side, Scheduled \{ turns_left: (?P<interval>\w+), "
        r"script: me\.card, target: 0, a: 0, b: 0, if_won: false, \}, \);",
        " ".join(expanded.split()),
    )
    if repeat is None:
        raise reject
    interval = re.search(rf"^const {repeat['interval']}: u32 = ([1-9][0-9]*);$", live, re.M)
    if interval is None or max(int(interval[1]), int(repeat["tier"])) > 255:
        raise reject
    return (
        f"flow 0 call_set {repeat['tier']}_{interval[1]}",
        "for __op in __plan.sequence(__event_key) { "
        "match (__op.port(), __op.operation()) { "
        "(0, tavern_core::rule::Operation::Effect) => { "
        "darkmoon::discover_prize(c, me.side, me.card, __plan.value(0).into()); }, "
        "(1, tavern_core::rule::Operation::State) => { schedule(c, me.side, Scheduled { "
        "turns_left: __plan.value(1).into(), script: me.card, target: 0, a: 0, b: 0, if_won: false }); }, "
        "_ => unreachable!(\"unexpected scheduled repeat action\"), } }",
    )
