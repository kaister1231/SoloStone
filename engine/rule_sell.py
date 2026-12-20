"""Keep sale selection, repetition and effect order in the core program."""

import re


def with_amount(recipe, ports, placeholder, amount):
    parts = recipe.split()
    values = parts[3].split("_") if len(parts) == 4 else []
    amount = str(amount)
    value = f"__plan.value({len(values)})"
    ports = ports.replace(placeholder, f"i32::from({value})" if placeholder == "DRAW_COUNT" else f"{value}.into()")
    values.append(amount)
    if len(values) > 8:
        return None
    return " ".join([*parts[:3], "_".join(values)]), ports


def sell_sample_program(body, emitter, close_at, trivia):
    masked = trivia.sub(lambda m: re.sub("[^\n]", " ", m[0]), body)
    sample = re.search(
        r"let picks = c\.g\.rng\.sample_indices\((?P<stock>\w+)\.len\(\), "
        r"(?P<count>\d+)\);\s*let options(?:: Vec<Item>)? = picks\s*\.into_iter\(\)\s*"
        r"\.map\(\s*\|i\|\s*",
        masked,
    )
    if not sample or int(sample["count"]) > 255:
        return None
    map_end = close_at(masked, masked.rfind("(", sample.start(), sample.end()))
    closure = body[sample.end():map_end].strip()
    tail = re.match(r"\s*\.collect\(\);", masked[map_end + 1:])
    if not tail or not re.search(r"\bItem::(?:Minion|spell)\(", closure):
        return None
    if re.search(r"\b(?:return|break|continue|unsafe|for|while|loop)\b", closure):
        return None
    prefix = body[:sample.start()]
    counts = re.search(
        r"let mut counts: Vec<\(CardId, u32\)> = vec!\[\];.*?"
        r"let singles: Vec<CardId> = counts\s*\.into_iter\(\)\s*"
        r"\.filter\(\|x\| x\.1 == 1 && x\.0 != me_card\)\s*\.map\(\|x\| x\.0\)\s*\.collect\(\);",
        prefix, re.S,
    )
    if counts:
        prefix = prefix[:counts.start()] + "let singles = collected_singles();" + prefix[counts.end():]
    rewritten = (
        prefix
        + f"let picks = c.g.rng.sample_indices({sample['stock']}.len(), SAMPLE_COUNT); "
        + "let mut options = Vec::new(); "
        + "for i in picks { options.push(project_choice(i)); } "
        + body[map_end + 1 + tail.end():]
    )
    recipe, ports = emitter().emit(rewritten, False)
    ports = ports.replace("project_choice(i)", closure)
    if counts:
        ports = ports.replace("collected_singles()", "{ " + counts[0] + " singles }")
    return with_amount(recipe, ports, "SAMPLE_COUNT", sample["count"])


def linked_sale_program(expanded, emitter):
    plain = " ".join(expanded.split())
    linked = re.fullmatch(
        r"let aberrations: bool = (?P<aberrations>true|false); let tier = c\.tier\(me\.side\); "
        r"let pick = \|c: &mut Ctx\| \{ if aberrations \{ "
        r"c\.random_minion\(\|d\| d\.races\.intersects\(Races::ABERRATION\) && d\.tier <= tier\) \} "
        r"else \{ c\.random_spell\(\|d\| d\.tier <= tier\) \} \}; "
        r"if me\.g\(\) == 1 \{ if let \(Some\(a\), Some\(b\)\) = \(pick\(c\), pick\(c\)\) \{ "
        r"crate::recruit::give_linked_pair\(c, me\.side, a, b\); \} \} "
        r"else \{ let cards: Vec<CardId> = \(0\.\.(?P<count>\d+)\)\.filter_map\(\|_\| pick\(c\)\)\.collect\(\); "
        r"crate::recruit::give_linked_group\(c, me\.side, &cards, (?P<size>\d+)\); \}",
        plain,
    )
    if linked is None or int(linked["count"]) > 255:
        return None
    recipe, ports = emitter().emit(
        "let tier = c.tier(me.side); "
        "if me.g() == 1 { if let (Some(a), Some(b)) = (draw(), draw()) { "
        "crate::recruit::give_linked_pair(c, me.side, a, b); } } "
        "else { let mut cards = Vec::new(); for _ in 0..DRAW_COUNT { "
        "if let Some(card) = draw() { cards.push(card); } } "
        f"crate::recruit::give_linked_group(c, me.side, &cards, {linked['size']}); }}",
        False,
    )
    pick = ("c.random_minion(|d| d.races.intersects(Races::ABERRATION) && d.tier <= tier)"
            if linked["aberrations"] == "true" else "c.random_spell(|d| d.tier <= tier)")
    return with_amount(recipe, ports.replace("draw()", pick), "DRAW_COUNT", linked["count"])
