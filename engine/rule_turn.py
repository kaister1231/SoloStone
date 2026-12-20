"""Narrow lowering rules for delegated turn callbacks."""

import re


TURN_HOOKS = {"on_attach", "start_of_turn", "end_of_turn", "every_turn!"}


def random_grant(body, live, close_at, trivia):
    """Expose the optional result and grant of a local filtered draw."""
    helper = re.search(
        r"^fn (?P<name>\w+)\(c: &mut Ctx, side: Side, f: impl Fn\(&CardDef\) -> bool\) \{"
        r"\s*let tier = c\.tier\(side\);"
        r"\s*if let Some\(x\) = c\.random_minion\(\|d\| d\.tier <= tier && f\(d\)\) \{"
        r"\s*c\.give_card\(side, x\);\s*\}\s*\}", live, re.M,
    )
    if helper is None:
        return None
    masked = trivia.sub(lambda m: re.sub("[^\n]", " ", m[0]), body)
    matches = list(re.finditer(rf"\b{helper['name']}\(c,\s*me\.side,\s*\|d\|\s*", masked))
    if len(matches) != 1:
        return None
    at = matches[0]
    end = close_at(masked, masked.index("(", at.start()))
    predicate = body[at.end():end].strip()
    if predicate.startswith("{") and predicate.endswith("}"):
        predicate = predicate[1:-1].strip()
    if not re.fullmatch(
        r"d\.(?:races\.intersects\((?:r|Races::[A-Z_]+)\)|mech\.has\(Mech::[A-Z_]+\))"
        r"(?:\s*&&\s*d\.mech\.has\(Mech::[A-Z_]+\))?", predicate
    ):
        return None
    expanded = (
        "let tier = c.tier(me.side); "
        f"if let Some(x) = c.random_minion(|d| d.tier <= tier && ({predicate})) {{ "
        "c.give_card(me.side, x); }"
    )
    return body[:at.start()] + expanded + body[end + 1:]


def delegated_turn(body, functions, call_body, emit):
    """Expand local side-only helpers whose provider reads have restricted syntax."""
    name = re.match(r"(\w+)\(", body.strip())
    if name is None or name[1] not in functions:
        return None
    expanded = call_body(functions, body, None)
    tier = re.search(
        r"let tier = \|s: &crate::state::ShopSlot\| match &s\.item \{\s*"
        r"Item::Minion\(m\) => m\.tier,\s*"
        r"Item::Spell \{ card, \.\. \} => db\(\)\.get\(\*card\)\.tier,\s*\};",
        expanded,
    )
    if tier is not None:
        # Only this exhaustive projection remains a provider read. The
        # generated program handles absent owners, empty shops and failed draws.
        recipe, ports = emit(expanded[:tier.start()] + "let tier = slot_tier();"
                             + expanded[tier.end():], False)
        return recipe, ports.replace("let tier = slot_tier();", tier[0])
    if ("if total >= goal {" in expanded and "else if total != progress" in expanded
            and re.search(r"\}\s*$", expanded)):
        expanded = expanded.replace("else if total != progress", "else { if total != progress", 1)
        return emit(expanded + "}", False)
    return None


def named_turn(body, emit):
    text = " ".join(body.split())
    modifier = re.fullmatch(
        r"let g = me\.g\(\); let \(a, h\) = match "
        r"db\(\)\.get\(db\(\)\.normal_of\(me\.card\)\)\.id\.as_str\(\) \{ "
        r'(?P<attack>"[A-Za-z0-9_]+") => \(3 \* g, 0\), '
        r'(?P<health>"[A-Za-z0-9_]+") => \(0, 3 \* g\), _ => \(g, g\), \}; '
        r"(?P<write>c\.bump_player_stat\(me\.side, \|s\| \{ "
        r"s\.[a-z_]+ = s\.[a-z_]+\.saturating_add\(a\); "
        r"s\.[a-z_]+ = s\.[a-z_]+\.saturating_add\(h\); \}\));",
        text,
    )
    if modifier is not None:
        writes = modifier["write"]
        for amount in ("a", "h"):
            if not re.search(rf"s\.(\w+) = s\.\1\.saturating_add\({amount}\)", writes):
                return None
        recipe, ports = emit(
            "let g = me.g(); let key = db().get(db().normal_of(me.card)).id.as_str(); "
            "let base = if key == ATTACK_KEY { (3 * g, 0) } else { (g, g) }; "
            "let (a, h) = if key == HEALTH_KEY { (0, 3 * g) } else { base }; "
            "write_upgrade();",
            False,
        )
        ports = ports.replace("ATTACK_KEY", modifier["attack"]).replace("HEALTH_KEY", modifier["health"])
        return recipe, ports.replace("write_upgrade()", writes)

    # Keep read-only catalog construction and identity projection as ports.
    # The core iterates the two candidate loops and controls the effect order.
    pairs = (
        (r"let level = zerg_level\(c, me\.side\)\.max\(1\);\s*"
         r"let zergs: Vec<\(EntityId, bool\)> = .*?\.collect\(\);",
         "let (level, zergs) = unit_inputs();", "(level, zergs)"),
        (r"let unlocked: Vec<&\(&str, u8\)> = .*?\.collect\(\);\s*"
         r"let current: Vec<&\(&str, u8\)> = .*?\.collect\(\);",
         "let (unlocked, current) = unlocked_inputs();", "(unlocked, current)"),
        (r"let options: Vec<Item> = picks\s*\.into_iter\(\)\s*"
         r"\.map\(\|z\| \{.*?\}\)\s*\.collect\(\);",
         "let options = projected_items();", "options"),
    )
    replacements = {}
    for pattern, binding, result in pairs:
        match = re.search(pattern, body, re.S)
        if match is None:
            return None
        placeholder = binding.split(" = ")[1].removesuffix(";")
        replacements[placeholder] = "{ " + match[0] + " " + result + " }"
        body = body[:match.start()] + binding + body[match.end():]
    recipe, ports = emit(body, False)
    for placeholder, expression in replacements.items():
        ports = ports.replace(placeholder, expression)
    return recipe, ports
