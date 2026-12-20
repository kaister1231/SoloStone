"""Expand reviewed discovery helpers into core selection and provider queries."""

import re


def gifted_program(body, live, emit):
    # Accept only a tail call. The provider must collect the same candidates
    # before checking the source and selecting its eligibility filter.
    tail = re.search(
        r"\b(?P<helper>\w+)\(c,\s*me\.side,\s*me\.card,\s*(?P<candidates>\w+),"
        r"\s*(?P<golden>true|false)\);?\s*$",
        body,
    )
    if not tail or body[:tail.start()].rstrip()[-1:] not in (";", ""):
        return None
    helper = re.search(
        rf"^fn {tail['helper']}\(c: &mut Ctx, side: Side, source: CardId, "
        r"cands: Vec<CardId>, golden: bool\) \{\n(?P<body>.*?)^\}",
        live,
        re.M | re.S,
    )
    if not helper:
        return None
    expression = re.fullmatch(
        r"let turn = c\.g\.turn; let dagger = db\(\)\.get\(source\)\.id == "
        r'(?P<key>"[a-zA-Z0-9_]+"); '
        r"let cands: Vec<CardId> = cands \.into_iter\(\) \.filter\(\|x\| \{ "
        r"let def = db\(\)\.get\(\*x\); if dagger \{ "
        r"crate::recruit::gift_compatible\(def, turn\) \} else \{ "
        r"crate::recruit::gift_discoverable\(def, turn\) \} \}\) \.collect\(\); "
        r"let gifts = window_gifts\(c\); "
        r"let options = gifted_options\(c, side, &cands, 3, &gifts, Races::NONE, golden\); "
        r"c\.offer_discover\(side, source, options\);",
        " ".join(helper["body"].split()),
    )
    if expression is None:
        return None
    candidates = tail["candidates"]
    expanded = body[:tail.start()] + (
        "let turn = c.g.turn; "
        f"let permissive = db().get(me.card).id == {expression['key']}; "
        f"let eligible: Vec<CardId> = if permissive {{ {candidates}.iter().copied()"
        ".filter(|x| crate::recruit::gift_compatible(db().get(*x), turn)).collect() } "
        f"else {{ {candidates}.iter().copied()"
        ".filter(|x| crate::recruit::gift_discoverable(db().get(*x), turn)).collect() }; "
        "let gifts = window_gifts(c); "
        f"let options = gifted_options(c, me.side, &eligible, 3, &gifts, Races::NONE, {tail['golden']}); "
        "c.offer_discover(me.side, me.card, options);"
    )
    return emit(expanded, False)


def bounded_gift_program(expanded, emit):
    if "let turn = if trastath" not in expanded or "c.gift_start = trastath;" not in expanded:
        return None
    query = re.search(
        r"let cands: Vec<CardId> =\s*c\.g\.universe\s*\.iter\(\)\s*"
        r"\.copied\(\)\s*\.filter\(\|x\| \{\s*let def = d\.get\(\*x\);\s*"
        r"def\.tier >= min\s*&& def\.tier <= max\s*&& c\.g\.pool\.get\(\*x\) > 0\s*"
        r"&& crate::recruit::gift_discoverable\(def, turn\)\s*\}\)\s*\.collect\(\);",
        expanded,
    )
    if query is None:
        return None
    simplified = (
        expanded[:query.start()] + "let cands = eligible_pool(); " + expanded[query.end():]
    )
    recipe, ports = emit(simplified, False)
    return recipe, ports.replace("eligible_pool()", "{ " + query[0] + " cands }")


def sampled_discovery_program(expanded, emit):
    """Keep the original sample and allocate its choices in core visit order."""
    sampled = re.search(
        r"let picks = c\.g\.rng\.sample_indices\((?P<stock>[A-Za-z_]\w*)\.len\(\), "
        r"(?P<count>\d+)\);\s*"
        r"let options = picks\s*\.into_iter\(\)\s*"
        r"\.map\(\|i\| Item::Minion\(c\.new_minion\(side, (?P=stock)\[i\]\)\)\)"
        r"\s*\.collect\(\);\s*c\.offer_discover\(side, source, options\);\s*$",
        expanded,
    )
    if sampled is None or int(sampled["count"]) > 255:
        return None
    stock = sampled["stock"]
    rewritten = expanded[:sampled.start()] + (
        f"let picks = sample({stock}.len(), SAMPLE_COUNT); "
        "let mut options = Vec::new(); "
        f"for i in picks {{ options.push(Item::Minion(c.new_minion(side, {stock}[i]))); }} "
        "c.offer_discover(side, source, options);"
    )
    recipe, ports = emit(rewritten, False)
    parts = recipe.split(" ")
    amounts = parts[3].split("_") if len(parts) == 4 else []
    ports = ports.replace("SAMPLE_COUNT", f"__plan.value({len(amounts)}).into()")
    ports = ports.replace("let picks = sample(", "let picks = c.g.rng.sample_indices(")
    amounts.append(sampled["count"])
    return " ".join([*parts[:3], "_".join(amounts)]), ports


def optional_cast_program(body, live, emit):
    tail = re.search(r"\b(?P<helper>\w+)\(c, me\.side, (?P<target>\w+)\);?\s*$", body)
    if tail is None or body[:tail.start()].rstrip()[-1:] != ";":
        return None
    helper = re.search(
        rf"^fn {tail['helper']}\(c: &mut Ctx, side: Side, target: Option<EntityId>\) \{{"
        r"\s*if let Some\(t\) = target \{"
        r"\s*c\.you_cast\(side, cid\((?P<card>[A-Z][A-Z0-9_]*)\), "
        r"(?P<data>\d+), t, (?P<option>\d+)\);\s*\}\s*\}",
        live,
        re.M,
    )
    if not helper:
        return None
    return emit(
        body[:tail.start()] + (
            f"if let Some(t) = {tail['target']} {{ "
            f"c.you_cast(me.side, cid({helper['card']}), {helper['data']}, t, {helper['option']}); }}"
        ),
        False,
    )
