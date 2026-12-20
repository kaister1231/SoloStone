"""Compile attachment callbacks that synchronize held tavern auras."""

import re


def aura_program(provider, emit):
    definition = re.search(
        r"^pub fn sync_held_trinket_auras\(c: &mut Ctx, side: Side\) \{\n(?P<body>.*?)^\}",
        provider,
        re.M | re.S,
    )
    if definition is None:
        return None
    body = " ".join(definition["body"].split())
    snapshot = re.fullmatch(
        r"let Some\(p\) = c\.player_ref\(side\) else \{ return \}; "
        r"let bonus = held_tavern_bonus\(p\); let changed = bonus != p\.stats\.tavern_trinket_bonus; "
        r'let portrait = p\.has_trinket_id\(crate::cardid!\((?P<portrait>"[A-Za-z0-9_]+")\)\); '
        r"let sync_races = \|m: &mut Minion\| \{ "
        r'if !m\.is_card_id\(crate::cardid!\((?P<unit>"[A-Za-z0-9_]+")\)\) '
        r"\|\| m\.races == Races::ALL \{ return; \} "
        r"let extra = Races::MURLOC\.0 \| Races::DRAGON\.0; "
        r"m\.races = if portrait \{ Races\(m\.races\.0 \| extra\) \} "
        r"else \{ Races\(m\.races\.0 & !extra\) \}; \}; "
        r"if let Some\(p\) = c\.player\(side\) \{ p\.stats\.tavern_trinket_bonus = bonus; "
        r"for m in p \.board \.iter_mut\(\) \.chain\(p\.hand\.iter_mut\(\)"
        r"\.filter_map\(\|h\| h\.item\.as_minion_mut\(\)\)\) \{ sync_races\(m\); \} \} "
        r"for m in &mut c\.boards\[side\] \{ sync_races\(m\); \} "
        r"if changed && let Some\(p\) = c\.player\(side\) \{ "
        r"if bonus > 0 \{ p\.stats\.tavern_buffed = true; \} "
        r"for slot in &mut p\.shop \{ if let Some\(m\) = slot\.item\.as_minion_mut\(\) "
        r"\{ m\.sync_tavern_held\(bonus\); \} \} \}",
        body,
    )
    if snapshot is None:
        return None
    recipe, ports = emit("""
        let Some(p) = c.player_ref(me.side) else { return; };
        let (bonus, changed, portrait) = aura_snapshot(p);
        if let Some(p) = c.player(me.side) {
            p.stats.tavern_trinket_bonus = bonus;
            for m in p.board.iter_mut().chain(p.hand.iter_mut().filter_map(|h| h.item.as_minion_mut())) {
                sync_races(m);
            }
        }
        for m in &mut c.boards[me.side] {
            sync_races(m);
        }
        if changed && let Some(p) = c.player(me.side) {
            if bonus > 0 {
                p.stats.tavern_buffed = true;
            }
            for slot in &mut p.shop {
                if let Some(m) = slot.item.as_minion_mut() {
                    m.sync_tavern_held(bonus);
                }
            }
        }
    """, False)
    facts = (
        "{ let bonus = super::trinkets_p6::held_tavern_bonus(p); "
        "(bonus, bonus != p.stats.tavern_trinket_bonus, "
        f"p.has_trinket_id(crate::cardid!({snapshot['portrait']}))) }}"
    )
    races = (
        f"if m.is_card_id(crate::cardid!({snapshot['unit']})) && m.races != Races::ALL {{ "
        "let extra = Races::MURLOC.0 | Races::DRAGON.0; "
        "m.races = if portrait { Races(m.races.0 | extra) } "
        "else { Races(m.races.0 & !extra) }; }"
    )
    return recipe, ports.replace("aura_snapshot(p)", facts).replace("sync_races(m);", races)


def aura_sites(text, provider, emit, trivia):
    route = "super::trinkets_p6::sync_held_trinket_auras"
    routes = [route]
    for alias in re.finditer(
        rf"^fn (\w+)\(c: &mut Ctx, side: Side\) \{{\s*{re.escape(route)}\(c, side\);\s*\}}",
        text,
        re.M,
    ):
        routes.append(alias[1])
    route = "(?:" + "|".join(map(re.escape, routes)) + r")\(c,\s*me\.side\)"
    callback = re.compile(
        r"\bon_attach:\s*Some\(\s*(?P<entry>\|c,\s*me\|\s*(?:"
        + route + r"|\{\s*" + route + r";?\s*\}))\s*\)"
    )
    masked = trivia.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    matches = list(callback.finditer(masked))
    if not matches:
        return
    program = aura_program(provider, emit)
    if program is None:
        return
    recipe, ports = program
    for match in matches:
        start, end = match.span("entry")
        yield start, end, "on_attach", None, recipe, ports
