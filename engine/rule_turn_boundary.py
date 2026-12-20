"""Lower turn boundaries in early-turn and random-cast callbacks."""

import re


def logged_cast_program(body, emitter):
    if not re.match(r"\s*if c\.g\.turn < \d+\s*\{\s*return;\s*\}", body):
        return None
    if "if spec != TargetSpec::None && targets.is_empty()" not in body:
        return None
    log = re.search(
        r'c\.g\.log\(\|\| \{\s*format!\("(?:(?:\\.)|[^"\\])*"\)\s*\}\);',
        body, re.S,
    )
    if log is None or "c.you_cast(me.side, s, 0, t, opt);" not in body[log.end():]:
        return None
    rewritten = body[:log.start()] + "announce_spell();" + body[log.end():]
    recipe, ports = emitter().emit(rewritten, False)
    return recipe, ports.replace("announce_spell();", log[0])


def starting_turn_sites(text, emitter, close_at, trivia):
    masked = trivia.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    for match in re.finditer(
        r"\bstart_of_turn:\s*Some\(\s*(?P<entry>\|c,\s*me\|\s*match c\.g\.turn\s*\{)",
        masked,
    ):
        end = close_at(masked, match.end() - 1)
        body = " ".join(text[match.end():end].split())
        opening = re.fullmatch(
            r"(?P<a>\d+) \| (?P<b>\d+) => \{ if let Some\(p\) = c\.player\(me\.side\) \{ "
            r"p\.gold = 0; p\.skipping = true; \} \} "
            r"(?P<go>\d+) => \{ "
            r"c\.discover_minion\(me\.side, me\.card, (?P<n>\d+), \|d\| d\.tier == (?P<t1>\d+)\); "
            r"c\.discover_minion\(me\.side, me\.card, (?P=n), \|d\| d\.tier == (?P<t2>\d+)\); "
            r"\} _ => \{\}",
            body,
        )
        if opening is None:
            continue
        recipe, ports = emitter().emit(
            f"if c.g.turn == {opening['a']} || c.g.turn == {opening['b']} {{ "
            "if let Some(p) = c.player(me.side) { p.gold = 0; p.skipping = true; } } "
            f"else {{ if c.g.turn == {opening['go']} {{ "
            f"c.discover_minion(me.side, me.card, {opening['n']}, |d| d.tier == {opening['t1']}); "
            f"c.discover_minion(me.side, me.card, {opening['n']}, |d| d.tier == {opening['t2']}); }} }}",
            False,
        )
        yield match.start("entry"), end + 1, "start_of_turn", None, recipe, ports
