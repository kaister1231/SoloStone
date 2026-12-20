"""Compile the additional callbacks assigned by the catalog upgrade factory."""

import re


_FACTORY = re.compile(r"^fn upgrade_script\(family: Option<char>\) -> Script \{", re.M)
_BRANCH = re.compile(r"Some\('([a-z])'\)\s*=>\s*\{\s*s\.(\w+)\s*=\s*Some\(")
_FIELDS = {"c": "start_of_combat", "d": "rally", "e": "deathrattle", "h": "end_of_turn"}


def _with_family_literals(text):
    from rule_import import TRIVIA

    return TRIVIA.sub(
        lambda match: match[0] if re.fullmatch(r"'[a-z]'", match[0])
        else re.sub("[^\n]", " ", match[0]),
        text,
    )


def _assignments(masked):
    from rule_import import NotProgram, close_at

    factory = _FACTORY.search(masked)
    if not factory:
        return
    finish = close_at(masked, factory.end() - 1)
    matches = list(_BRANCH.finditer(masked, factory.end(), finish))
    if {m[1]: m[2] for m in matches} != _FIELDS or len(matches) != len(_FIELDS):
        raise NotProgram
    for match in matches:
        yield match, close_at(masked, match.end() - 1)


def upgrade_assignment_sites(text):
    from rule_import import FlowEmitter, NotProgram

    masked = _with_family_literals(text)
    for match, end in _assignments(masked):
        hook = match[2]
        start = match.end()
        closure = re.match(r"\|c, me(?P<target>, _)?\|\s*\{", text[start:end])
        if not closure or not text[start:end].endswith("}"):
            continue
        arg = "_" if closure["target"] else None
        body = text[start + closure.end():end - 1]
        if hook == "start_of_combat":
            before = "for _ in 0..if twice { 2 } else { 1 } {"
            after = "let count = if twice { 2 } else { 1 }; for _ in 0..count {"
            if body.count(before) != 1:
                raise NotProgram
            body = body.replace(before, after)
        recipe, ports = FlowEmitter().emit(body, False)
        yield start, end, hook, arg, recipe, ports


def catalog_upgrade_slots(masked, live):
    """Associate each assignment's slot with its independently checked family."""
    from rule_shared import catalog_spell_factory

    assigned = []
    for match, end in _assignments(_with_family_literals(live)):
        if flow := re.fullmatch(r"__flow_(\d+)", live[match.end():end]):
            assigned.append((int(flow[1]), match[2], match[1]))
    if not assigned:
        return {}
    prefix, = catalog_spell_factory(masked, live).values()
    return {slot: (hook, prefix, family) for slot, hook, family in assigned}


def catalog_upgrade_expectations(slots, catalog):
    """Count expected bindings from the frozen catalog, independently of Rust."""
    import json

    expected = {}
    for slot, (hook, literal, family) in slots.items():
        prefix = json.loads(literal)
        if not prefix or _FIELDS.get(family) != hook:
            raise ValueError("Invalid catalog upgrade slot")
        family_key = re.compile(rf"^(?:{re.escape(prefix)})+{family}")
        keys = [
            card["id"] for card in catalog
            if family_key.match(card["id"]) and card["kind"] == "tavern_spell"
        ]
        if len(keys) != len(set(keys)) or len(keys) < 2:
            raise ValueError("Invalid catalog upgrade family population")
        expected[slot] = (hook, len(keys))
    return expected


def catalog_upgrade_checks(slots, fields):
    """Check the exact registry membership, without exposing catalog keys."""
    from rule_import import LITERAL

    checks = []
    for slot, (hook, prefix, family) in slots.items():
        if not re.fullmatch(LITERAL, prefix) or _FIELDS.get(family) != hook:
            raise ValueError("Invalid catalog upgrade slot")
        checks.append(
            f"assert_eq!(calls.contains(&({list(fields).index(hook)}, {slot + 1})), "
            f"key.starts_with({prefix}) && key.trim_start_matches({prefix}).starts_with('{family}') "
            "&& crate::cards::db().get(crate::cards::cid(key)).kind "
            "== crate::cards::CardKind::TavernSpell);"
        )
    return checks
