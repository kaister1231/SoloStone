"""Compile a cast of one explicitly bound catalog spell."""

import re


def linked_cast_sites(text, trivia):
    masked = trivia.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    for macro in re.finditer(r"\bevery_turn!\(\s*(?P<entry>\|c, me\| c\.you_cast\([^()]+cid\([^()]+\)[^()]*\))\s*,?\s*\)", masked):
        start, end = macro.span("entry")
        source = text[start:end]
        cast = re.fullmatch(
            r'\|c, me\| c\.you_cast\(me\.side, cid\((?P<spell>"[A-Za-z0-9_]+")\), '
            r"(?P<data>\d+), 0, (?P<option>[0-2])\)",
            source,
        )
        if cast is None or int(cast["data"]) > 255:
            continue
        yield start, end, "every_turn!", None, (
            f"flow 0 cast {cast['data']}_0_{cast['option']}"
        ), (
            "let __step = __plan.start(__event_key).next().expect(\"linked spell\"); "
            f"let __cast = __step.cast_linked(cid({cast['spell']}), me.eid); "
            "c.you_cast(me.side, __cast.spell, __cast.data, __cast.target, __cast.option);"
        )
