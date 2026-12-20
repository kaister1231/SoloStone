"""Lower ordered discovery, reward selection and tier advancement."""

import re


def quest_turn_program(body, emitter, close_at, trivia, sample_options):
    plain = " ".join(body.split())
    if "let Some(o) = c.g.last_fought(p) else" in plain and "m.eid = c.g.alloc_eid();" in plain:
        result = sample_options(body, emitter, close_at, trivia)
        if result is not None:
            return result

    weighted = re.search(
        r"let options = c\s*\.weighted_distinct\(pool, (?P<count>\d+)\)\s*"
        r"\.into_iter\(\)\s*\.map\(\|card\| Item::Spell \{\s*card,\s*"
        r"data: draw_quest_types\(c, card\) as i32,\s*\}\)\s*\.collect\(\);",
        body,
    )
    if weighted and int(weighted["count"]) <= 255:
        rewritten = body[:weighted.start()] + (
            "let choices = c.weighted_distinct(pool, DISCOVER_COUNT); "
            "let mut options = Vec::new(); for card in choices { "
            "options.push(Item::Spell { card, data: draw_quest_types(c, card) as i32 }); } "
        ) + body[weighted.end():]
        recipe, ports = emitter().emit(rewritten, False)
        return append_amount(recipe, ports, "DISCOVER_COUNT", weighted["count"])

    upgrade = re.search(
        r"p\.upgrade_cost = if tier < max \+ u8::from\(p\.tier7\) \{\s*"
        r"costs\[\(tier as usize - 1\)\.min\(5\)\]\s*\} else \{\s*0\s*\};",
        body,
    )
    if upgrade and "let (max, costs)" in body and "p.tier += 1;" in body:
        rhs = upgrade[0].removeprefix("p.upgrade_cost = ")
        rewritten = body[:upgrade.start()] + f"let cost = {rhs} p.upgrade_cost = cost;" + body[upgrade.end():]
        return emitter().emit(rewritten, False)

    class ValueEmitter(emitter):
        def value_decision(self):
            return True

    component = re.fullmatch(
        r'let parts = \[ (?P<parts>(?:"[A-Za-z0-9_]+",\s*)+)\]; '
        r"let i = c\.g\.rng\.below\(parts\.len\(\)\); give_n\(c, me\.side, parts\[i\], (?P<count>\d+)\);",
        plain,
    )
    if component and int(component["count"]) <= 255:
        amount = len(re.findall(r'"[^"]+"', component["parts"]))
        if not 1 <= amount <= 255:
            return None
        recipe, ports = ValueEmitter().emit(
            f"let parts = [{component['parts']}]; let reward = select_part(); "
            f"give_n(c, me.side, reward, {component['count']});",
            False,
        )
        return append_amount(recipe, ports.replace(
            "select_part()", "__plan.uniform_value(PART_COUNT, &parts, |n| c.g.rng.below(n))"
        ), "PART_COUNT", str(amount), index=True)

    paired = re.fullmatch(
        r'give_n\(c, me\.side, (?P<key>"[A-Za-z0-9_]+"), (?P<give>\d+)\); '
        r"let tier = c\.tier\(me\.side\); "
        r"c\.discover_spell\(me\.side, me\.card, (?P<discover>\d+), \|d\| d\.tier <= tier\);",
        plain,
    )
    if paired and max(int(paired["give"]), int(paired["discover"])) <= 255:
        recipe, ports = ValueEmitter().emit(
            f"give_n(c, me.side, {paired['key']}, {paired['give']}); "
            "let tier = c.tier(me.side); "
            "c.discover_spell(me.side, me.card, DISCOVER_COUNT, |d| d.tier <= tier);",
            False,
        )
        return append_amount(recipe, ports, "DISCOVER_COUNT", paired["discover"])
    return None


def append_amount(recipe, ports, placeholder, amount, *, index=False):
    parts = recipe.split()
    values = parts[3].split("_") if len(parts) == 4 else []
    if len(values) >= 8:
        return None
    operand = str(len(values)) if index else f"__plan.value({len(values)}).into()"
    return " ".join([*parts[:3], "_".join([*values, amount])]), ports.replace(placeholder, operand)
