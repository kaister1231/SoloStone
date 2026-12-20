"""Lower turn rewards that depend on observed counts and stored stages."""

import re


def rewards_program(body, live, emitter):
    class ValueEmitter(emitter):
        def value_decision(self):
            return True

    plain = " ".join(body.split())
    golden = (
        "let n = c.friendly_where(me.side, |m| m.golden).len() as i32; "
        "c.gain_gold(me.side, n);"
    )
    if plain == golden:
        return emitter().emit(
            "let mut count: usize = 0; "
            "for minion in &c.boards[me.side] { if minion.alive() && minion.golden { count += 1; } } "
            "c.gain_gold(me.side, count as i32);",
            False,
        )
    growth = re.fullmatch(
        r"let stage = me\.data; let \(a, h\) = (?P<stages>[A-Z][A-Z_0-9]*)"
        r"\[stage\.clamp\(0, (?P<last>\d+)\) as usize\]; c\.buff\(me\.eid, a, h\);",
        plain,
    )
    if growth is not None:
        table = re.search(
            rf"^(?:pub )?const {growth['stages']}: \[\(i32, i32\); (\d+)\] = \[([^\]]+)\];$",
            live, re.M,
        )
        if table and re.fullmatch(r"\(\d+,\s*\d+\)(?:,\s*\(\d+,\s*\d+\)){0,3},?", table[2]):
            amounts = re.findall(r"\d+", table[2])
            if len(amounts) == 2 * int(table[1]) == 2 * (int(growth["last"]) + 1) and max(map(int, amounts)) <= 255:
                recipe, ports = ValueEmitter().emit(
                    "let (a, h) = saved_growth(); c.buff(me.eid, a, h);", False
                )
                return f"{recipe} {'_'.join(amounts)}", ports.replace("saved_growth()", "__plan.staged_pair(me.data)")
    incremental = re.fullmatch(
        r"let k = c\.card_data\(me\.side, me\.card\) \+ (?P<step>\d+); "
        r"c\.set_card_data\(me\.side, me\.card, k\); c\.gain_gold\(me\.side, k\);",
        plain,
    )
    if incremental is not None and int(incremental["step"]) <= 255:
        recipe, ports = ValueEmitter().emit(
            "let previous = c.card_data(me.side, me.card); let next = advance(previous); "
            "c.set_card_data(me.side, me.card, next); c.gain_gold(me.side, next);",
            False,
        )
        return f"{recipe} 1_{incremental['step']}", ports.replace("advance(previous)", "__plan.scale_value(0, 1, previous)")
    prize = re.fullmatch(
        r"let kw = (?P<offset>\d+) \+ c\.g\.rng\.below\((?P<bound>\d+)\) as i32; "
        r"c\.add_to_hand\( me\.side, Item::Spell \{ card: cid\((?P<item>[A-Z][A-Z_0-9]*)\), data: kw, \}, \);",
        plain,
    )
    if prize is not None and 0 < int(prize["bound"]) <= 255 and int(prize["offset"]) <= 255:
        recipe, ports = ValueEmitter().emit(
            "let roll = c.g.rng.below(CHOICE_COUNT) as i32; let reward = prize_data(roll); "
            f"c.add_to_hand(me.side, Item::Spell {{ card: cid({prize['item']}), data: reward }});",
            False,
        )
        ports = ports.replace("CHOICE_COUNT", "usize::from(__plan.value(0))")
        ports = ports.replace("prize_data(roll)", "__plan.scale_value(1, 2, roll)")
        return f"{recipe} {prize['bound']}_1_{prize['offset']}", ports
    attached = re.search(
        r"let targets: Vec<\(EntityId, i32\)> = c\.boards\[me\.side\]\s*\.iter\(\)\s*"
        r"\.map\(\|m\| \{\s*let n = m\s*\.attached\s*\.iter\(\)\s*"
        r"\.filter\(\|a\| db\(\)\.get\(\*\*a\)\.kind == crate::cards::CardKind::Minion\)\s*"
        r"\.count\(\) as i32;\s*\(m\.eid, n\)\s*\}\)\s*\.collect\(\);",
        body,
    )
    if attached is not None:
        normalized = body[:attached.start()] + "let targets = tracked_attachments();" + body[attached.end():]
        recipe, ports = emitter().emit(normalized, False)
        return recipe, ports.replace("let targets = tracked_attachments();", attached[0])
    return None
