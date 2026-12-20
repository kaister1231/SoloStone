"""Lower a catalog-backed spell factory while keeping the catalog private."""

import re


def _match(template, source, **parts):
    pattern = re.escape(" ".join(template.split()))
    for name, pattern_part in parts.items():
        pattern = pattern.replace(re.escape("@" + name + "@"), pattern_part)
    return re.fullmatch(pattern, " ".join(source.split()))


def spell_parts(original, live):
    cast = _match("""
        |c, me, _| {
            let Some(bc) = @lookup@(c, me.side) else { return; };
            let id = db().get(me.card).id.clone();
            let v = @amount@(&id);
            match id.trim_start_matches(@prefix@).chars().next() {
                Some('a') => c.buff(bc, v, 0),
                Some('b') => c.buff(bc, 0, v),
                Some('j') => {
                    c.give_kw(bc, Kw::REBORN);
                    if let Some(m) = c.find_any_mut(bc) { m.attached.push(me.card); }
                }
                _ => { if let Some(m) = c.find_any_mut(bc) { m.attached.push(me.card); } }
            }
        }
        """, original, lookup=r"(?P<lookup>\w+)", amount=r"(?P<amount>\w+)",
        prefix=r'(?P<prefix>"[A-Za-z0-9_]+")')
    if cast is None:
        return None
    lookup = re.search(rf"^fn {cast['lookup']}\([^\n]*\n(?P<body>.*?)^\}}", live, re.M | re.S)
    if lookup is None:
        return None
    host = _match("""
        let bc = cid(@host@);
        if let Some(m) = c.boards[side].iter().find(|m| db().normal_of(m.card) == bc) {
            return Some(m.eid);
        }
        c.player_ref(side)? .hand .iter() .find(|h| {
            h.item .as_minion() .is_some_and(|m| db().normal_of(m.card) == bc)
        }) .map(|h| h.hid)
        """, lookup["body"], host=r"(?P<host>[A-Z][A-Z_0-9]*)")
    if host is None:
        return None
    return dict(host=host["host"], prefix=cast["prefix"], amount=cast["amount"])


def spell_program(parts, emitter):
    recipe, ports = emitter.emit("""
        let chosen = if on_board.is_some() { on_board } else { in_hand() };
        let Some(target) = chosen else { return; };
        let (family, amount) = inputs();
        if family == attack_family {
            c.buff(target, amount, 0);
        } else {
            if family == health_family {
                c.buff(target, 0, amount);
            } else {
                if family == keyword_family {
                    c.give_kw(target, Kw::REBORN);
                }
                if let Some(m) = c.find_any_mut(target) {
                    m.attached.push(me.card);
                }
            }
        }
    """, False)
    lookup = (
        f"let host = cid({parts['host']}); "
        "let on_board = c.boards[me.side].iter()"
        ".find(|m| db().normal_of(m.card) == host).map(|m| m.eid); "
    )
    hand = (
        "c.player_ref(me.side).and_then(|p| p.hand.iter().find(|h| { "
        "h.item.as_minion().is_some_and(|m| db().normal_of(m.card) == host) "
        "}).map(|h| h.hid))"
    )
    inputs = (
        "{ let id = db().get(me.card).id.clone(); "
        f"let amount = {parts['amount']}(&id); "
        f"(id.trim_start_matches({parts['prefix']}).chars().next(), amount) }}"
    )
    ports = ports.replace("in_hand()", hand).replace("inputs()", inputs)
    for variable, family in (("attack_family", "a"), ("health_family", "b"), ("keyword_family", "j")):
        ports = ports.replace(variable, f"Some('{family}')")
    return recipe, lookup + ports


def catalog_spell_factory(masked, live):
    """Verify the factory registration loop against its source, before probing."""
    slots = {}
    factory = re.compile(
        r"^fn (?P<name>\w+)\(\w+: Option<char>\) -> Script \{\n(?:[ ]*\n)*"
        r"    let mut \w+ = Script \{\n        spell: Some\(__flow_(?P<slot>\d+)\),$",
        re.M,
    )
    for match in factory.finditer(masked):
        name = match["name"]
        uses = list(re.finditer(rf"\b{name}\(", masked))
        if len(uses) != 2:
            raise ValueError("Catalog spell factory has unsupported reuse")
        loop = re.search(r"^    for d in db\(\).iter\(\) \{\n(?P<body>.*?)^    \}", live, re.M | re.S)
        if loop is None:
            raise ValueError("Catalog spell registration loop is absent")
        registration = _match("""
            if d.id.starts_with(@prefix@) && d.kind == crate::cards::CardKind::TavernSpell {
                v.push(( leak(&d.id), @name@(d.id.trim_start_matches(@same@).chars().next()), ));
            }
            """, loop["body"], name=re.escape(name),
            prefix=r'(?P<prefix>"[A-Za-z0-9_]+")', same=r"(?P=prefix)")
        if registration is None or not loop.start() <= uses[1].start() < loop.end():
            raise ValueError("Catalog spell registration moved")
        slots[int(match["slot"])] = registration["prefix"]
    return slots
