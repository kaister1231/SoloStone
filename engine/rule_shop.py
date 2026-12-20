"""Lower shop routing, stock admission and dynamic refill termination."""

import re


def shop_program(body, live, functions, emitter, expand, reject):
    roll = re.fullmatch(
        r"let roll = c\.g\.rng\.below\((?P<bound>\d+)\); "
        r"if roll < (?P<first>\w+) \{ (?P<route>\w+)\(c, me\.side, false\); \} "
        r"else if roll < (?P=first) \+ (?P<second>\w+) \{ (?P=route)\(c, me\.side, true\); \}",
        " ".join(body.split()),
    )
    if roll is not None:
        thresholds = []
        for label in ("first", "second"):
            value = re.search(rf"^const {roll[label]}: usize = (\d+);$", live, re.M)
            if value is None or int(value[1]) > 255:
                raise reject
            thresholds.append(value[1])
        if int(roll["bound"]) > 255:
            raise reject
        recipe, ports = emitter().emit(
            "let roll = c.g.rng.below(ROLL_BOUND); "
            f"if roll < FIRST_LIMIT {{ {roll['route']}(c, me.side, false); }} "
            f"else {{ if roll < FIRST_LIMIT + SECOND_LIMIT {{ {roll['route']}(c, me.side, true); }} }}",
            False,
        )
        parts = recipe.split()
        values = parts[3].split("_") if len(parts) == 4 else []
        for placeholder, value in zip(
            ("ROLL_BOUND", "FIRST_LIMIT", "SECOND_LIMIT"), (roll["bound"], *thresholds)
        ):
            ports = ports.replace(placeholder, f"usize::from(__plan.value({len(values)}))")
            values.append(value)
        return " ".join([*parts[:3], "_".join(values)]), ports

    expanded = expand(functions, body, None)
    fill = re.fullmatch(
        r"let side: Side = me\.side; let max = c\.g\.cfg\.shop_max_cards; "
        r"let tier = c\.tier\(side\); "
        r"while c\.player_ref\(side\)\.is_some_and\(\|p\| p\.shop\.len\(\) < max\) \{ "
        r"if c\.add_shop_minion\(side, (?P<floor>\d+), tier, Races::NONE\)\.is_none\(\) \{ break; \} \}",
        " ".join(expanded.split()),
    )
    if fill is not None:
        if int(fill["floor"]) > 255:
            raise reject
        return (
            f"flow 0 read3_read2_whileok1_call {fill['floor']}",
            "let __limit_step = __plan.start(__event_key).next().expect(\"shop limit\"); "
            "assert_eq!(__limit_step.operation(), tavern_core::rule::Operation::Read); "
            "let limit = c.g.cfg.shop_max_cards; "
            "let __tier_step = __limit_step.body().next().expect(\"shop tier\"); "
            "assert_eq!(__tier_step.operation(), tavern_core::rule::Operation::Read); "
            "let tier = c.tier(me.side); "
            "let __loop = __tier_step.body().next().expect(\"shop refill\"); "
            "__loop.while_success(c, "
            "|c| c.player_ref(me.side).is_some_and(|p| p.shop.len() < limit), "
            "|c, __action| { assert_eq!(__action.port(), 3); "
            "c.add_shop_minion(me.side, __plan.value(0), tier, Races::NONE).is_some() });",
        )
    candidates = re.search(
        r"let cands =\s*c\.g\.universe\s*\.iter\(\)\s*\.copied\(\)\s*\.filter\(\|x\| \{"
        r"\s*let d = db\(\)\.get\(\*x\);\s*d\.tier >= floor\s*&& d\.tier <= tier\s*"
        r"&& d\.races\.intersects\(Races::MECH\)\s*&& d\.mech\.has\(Mech::MAGNETIC\)\s*"
        r"\}\)\s*\.map\(\|x\| \(x, c\.g\.pool\.get\(x\) as u64\)\)\s*\.collect\(\);",
        expanded,
    )
    if candidates is None:
        raise reject
    rewritten = (
        expanded[:candidates.start()] + "let cands = magnetic_pool(); "
        + expanded[candidates.end():]
    )
    recipe, ports = emitter().emit(rewritten, False)
    return recipe, ports.replace("let cands = magnetic_pool();", candidates[0])
