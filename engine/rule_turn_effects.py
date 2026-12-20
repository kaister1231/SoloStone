"""Expose the iteration and dynamic amounts of reviewed turn helpers."""

import re


def adjacent_program(body, live, emit):
    amount = r"(?:[0-9]+ \* me\.g\(\)|[a-zA-Z_]\w*\.saturating_mul\([0-9]+\)|[0-9]+)"
    tail = re.search(
        rf"\b(?P<helper>\w+)\(\s*c,\s*me,\s*"
        rf"(?P<predicate>\|_\| true|\|m\| m\.is\(Races::[A-Z_]+\)),\s*"
        rf"(?P<attack>{amount}),\s*(?P<health>{amount}),?\s*\);?\s*$",
        body,
    )
    if not tail or body[:tail.start()].rstrip()[-1:] not in (";", ""):
        return None
    helper = re.search(
        rf"^fn {tail['helper']}\(c: &mut Ctx, me: Me, f: impl Fn\(&Minion\) -> bool, a: i32, h: i32\) \{{"
        r"\s*for n in c\.neighbors\(me\.eid\) \{"
        r"\s*if c\.minion\(n\)\.is_some_and\(\|m\| m\.alive\(\) && f\(m\)\) \{"
        r"\s*c\.buff\(n, a, h\);\s*\}\s*\}\s*\}",
        live,
        re.M,
    )
    if not helper:
        return None
    condition = tail["predicate"].split("|", 2)[2].strip()
    return emit(
        body[:tail.start()] + (
            f"let attack = {tail['attack']}; let health = {tail['health']}; "
            "for neighbor in c.neighbors(me.eid) { "
            f"if c.minion(neighbor).is_some_and(|m| m.alive() && {condition}) {{ "
            "c.buff(neighbor, attack, health); } }"
        ),
        False,
    )


def scaled_grant_program(expanded, emitter):
    multiplier = re.fullmatch(
        r"let base: i32 = (?P<base>[1-9][0-9]{0,2});\s*"
        r"let k = 1 \+ c\s*\.player_ref\(me\.side\)\s*"
        r"\.map_or\(0, \|p\| p\.stats\.(?P<stat>[a-z_]+)\);\s*"
        r"(?P<grant>\w+)\(c, me\.side, base \* k, base \* k\);",
        expanded.strip(),
    )
    if multiplier is None or int(multiplier["base"]) > 255:
        return None

    class ScaledGrantEmitter(emitter):
        def value_decision(self):
            return True

    recipe, ports = ScaledGrantEmitter().emit(
        f"let count = c.player_ref(me.side).map_or(0, |p| p.stats.{multiplier['stat']}); "
        "let amount = scale_value(count); "
        f"{multiplier['grant']}(c, me.side, amount, amount);",
        False,
    )
    ports = ports.replace("scale_value(count)", "__plan.scale_value(0, 1, count)")
    return f"{recipe} {multiplier['base']}_1", ports
