"""Compile repeated turn offers and their completion guards."""

import re


def flight_program(body, emitter, close_at, trivia):
    entry = re.match(
        r"\s*let Some\(h\) = c\.power_mut\(me\.side, me\.card\) else \{\s*return;\s*\};\s*"
        r"let Some\(&path\) = h\.memory\.first\(\) else \{\s*return;\s*\};",
        body,
    )
    if entry is None or "Flight Trainer" not in body:
        return None
    times = re.search(
        r"let times = (?P<query>1 \+ c\.boards\[me\.side\].*?\.unwrap_or\(0\));",
        body, re.S,
    )
    if times is None or "h.counter -= 1;" not in body[entry.end():times.start()]:
        return None
    masked = trivia.sub(lambda m: re.sub("[^\n]", " ", m[0]), body)
    switch = re.search(r"match db\(\)\.get\(path\)\.id\.as_str\(\) \{", masked[times.end():])
    if switch is None:
        return None
    start = times.end() + switch.end()
    stop = close_at(masked, start - 1)
    branches = []
    cursor = start
    while masked[cursor:stop].strip():
        arm = re.match(r'\s*(?P<label>"[A-Za-z0-9_]+"|_) =>\s*', body[cursor:stop])
        if arm is None:
            return None
        head = cursor + arm.end()
        if masked[head] == "{":
            tail = close_at(masked, head)
            effect = body[head + 1:tail]
            cursor = tail + 1
        else:
            call = re.match(r"c\.gain_gold\(me\.side, \d+\),", masked[head:stop])
            if call is None:
                return None
            effect = body[head:head + call.end() - 1] + ";"
            cursor = head + call.end()
        branches.append((arm["label"], effect))
    if len(branches) != 3 or branches[-1][0] != "_":
        return None
    rewritten = (
        "let Some((path, h)) = c.power_mut(me.side, me.card)"
        ".and_then(|h| h.memory.first().copied().map(|path| (path, h))) else { return; };"
        + body[entry.end():times.start()]
        + "let times = flight_times();"
        + body[times.end():start]
        + " ".join(f"{key} => {{ flight_reward_{i}(); }}" for i, (key, _) in enumerate(branches))
        + body[stop:]
    )
    recipe, ports = emitter().emit(rewritten, False, matches=True)
    ports = ports.replace("flight_times()", times["query"])
    for i, (_, effect) in enumerate(branches):
        ports = ports.replace(f"flight_reward_{i}();", effect)
    return recipe, ports


def crew_offer_program(body, emitter):
    reads = re.search(
        r"let cands: Vec<\(CardId, u64\)> =\s*(?P<candidates>c\.g\.universe.+?"
        r"\.map\(\|x\| \(x, c\.g\.pool\.get\(x\) as u64\)\)\s*\.collect\(\));\s*"
        r"let options: Vec<Item> = c\s*\.weighted_distinct\(cands, (?P<count>\d+)\)"
        r"\s*\.into_iter\(\)\s*\.map\(\|card\| \{\s*"
        r"(?P<projection>let mut m = c\.new_minion\(me\.side, card\);\s*"
        r"m\.gift_data = crew_mark\(me\.eid\);\s*Item::Minion\(m\))\s*\}\)\s*\.collect\(\);",
        body, re.S,
    )
    if reads is None or int(reads["count"]) > 255 or "offered |= !options.is_empty();" not in body:
        return None
    rewritten = (
        body[:reads.start()] + "let cands = crew_candidates(); "
        "let choices = c.weighted_distinct(cands, PICK_COUNT); "
        "let mut options = Vec::new(); "
        "for card in choices { options.push(crew_option(card)); } "
        + body[reads.end():]
    )
    recipe, ports = emitter().emit(rewritten, False)
    ports = ports.replace("crew_candidates()", reads["candidates"])
    ports = ports.replace("crew_option(card)", "{ " + reads["projection"] + " }")
    parts = recipe.split()
    values = parts[3].split("_") if len(parts) == 4 else []
    ports = ports.replace("PICK_COUNT", f"__plan.value({len(values)}).into()")
    return " ".join([*parts[:3], "_".join([*values, reads["count"]])]), ports
