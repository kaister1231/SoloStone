"""Compile multi-event callbacks and activation tuples with nested targets."""
import re


EVENT_PATTERN = re.compile(r"\bon_event:\s*Some\(\s*(\|c,\s*me,\s*e\|)\s*(match e \{)")
ACTIVATE_PATTERN = re.compile(r"\bactivate:\s*Some\(\s*\(")


def multi_event_sites(text):
    import rule_import as engine

    masked = engine.TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    for site in EVENT_PATTERN.finditer(masked):
        end = engine.close_at(masked, site.end() - 1) + 1
        if not re.match(r"\s*,?\s*\)", masked[end:]):
            continue
        body = text[site.start(2):end]
        if len(set(re.findall(r"\bEvent::(\w+)", masked[site.start(2):end]))) < 2:
            continue
        # The attack can reach a dead source. Both read paths remain lazy.
        death = re.compile(
            r"let attacking = match c\.minion\(me\.eid\) \{\s*"
            r"Some\(m\) => m\.counter,\s*"
            r"None => c\.dead_record\(me\.side, me\.eid\)\.map_or\(0, \|d\| d\.counter\),\s*\};"
        )
        body = death.sub(
            "let attacking = c.minion(me.eid).map(|m| m.counter)"
            ".or_else(|| c.dead_record(me.side, me.eid).map(|d| d.counter)).unwrap_or(0);",
            body,
        )
        body = re.sub(r"\bme\s+\.g\(\)", "me.g()", body)
        try:
            recipe, ports = engine.FlowEmitter().emit(body, True, matches=True)
        except engine.NotProgram:
            continue
        yield site.start(1), end, "on_event", "e", recipe, ports


def nested_activate_sites(text):
    import rule_import as engine

    masked = engine.TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    for site in ACTIVATE_PATTERN.finditer(masked):
        if engine.FLOW_SITE.match(masked, site.start()):
            continue
        tuple_end = engine.close_at(masked, site.end() - 1)
        args = masked[site.end():tuple_end]
        first = engine.top(args, ",")
        rest = args[first + 1:]
        second = engine.top(rest, ",")
        target = rest[:second].strip()
        if not re.fullmatch(r"TargetSpec::(?:FriendlyHas\([^()]+\)|FriendlyRaceOther\(Races::\w+\))", target):
            continue
        relative = first + second + 2
        closure = re.match(r"\s*(\|c,\s*me,\s*t\|)\s*\{", args[relative:])
        if not closure:
            continue
        body_start = site.end() + relative + closure.end()
        body_end = engine.close_at(masked, body_start - 1)
        if not re.fullmatch(r"\s*,?\s*", masked[body_end + 1:tuple_end]):
            continue
        try:
            recipe, ports = engine.FlowEmitter().emit(text[body_start:body_end], False)
        except engine.NotProgram:
            continue
        yield site.end() + relative + closure.start(1), body_end + 1, "activate", "t", recipe, ports
