"""Compile the weighted wheel without copying its outcomes into the engine."""

import re


def wheel_program(provider, close_at, trivia, grade):
    masked = trivia.sub(lambda m: re.sub("[^\n]", " ", m[0]), provider)
    table = re.search(
        r"const WHEEL: \[\(Outcome, u32\); (?P<count>\d+)\] = \[(?P<weights>[^\]]+)\];",
        masked,
    )
    if table is None:
        return None
    weights = re.findall(r"\(Outcome::(\w+),\s*(\d+)\),", table["weights"])
    if len(weights) != int(table["count"]) or not 1 <= len(weights) <= 6:
        return None
    if any(not 1 <= int(n) <= 255 for _, n in weights) or len(dict(weights)) != len(weights):
        return None
    if re.sub(r"\(Outcome::\w+,\s*\d+\),", "", table["weights"]).strip():
        return None
    prelude = re.search(
        r"pub fn wheel_of_yogg\(c: &mut Ctx, side: Side, doubled: bool\) \{\s*"
        r"let total: u32 = WHEEL\.iter\(\)\.map\(\|x\| x\.1\)\.sum\(\);\s*"
        r"let mut r = c\.g\.rng\.below\(total as usize\) as u32;\s*"
        r"let mut outcome = WHEEL\[0\]\.0;\s*"
        r"for \(o, w\) in WHEEL \{\s*if r < w \{\s*outcome = o;\s*break;\s*\}\s*r -= w;\s*\}\s*"
        r"let k = if doubled \{ 2 \} else \{ 1 \};\s*match outcome \{",
        masked,
    )
    if prelude is None:
        return None
    end = close_at(masked, prelude.end() - 1)
    cursor = prelude.end()
    bodies = {}
    while masked[cursor:end].strip():
        arm = re.match(r"\s*Outcome::(\w+)\s*=>\s*\{", masked[cursor:end])
        if arm is None or arm[1] in bodies:
            return None
        start = cursor + arm.end()
        stop = close_at(masked, start - 1)
        bodies[arm[1]] = provider[start:stop]
        cursor = stop + 1
    if set(bodies) != set(dict(weights)) or not re.match(r"\s*\}", masked[end + 1:]):
        return None
    count = len(weights)
    values = "_".join([*(n for _, n in weights), str(int(grade))])
    recipe = f"flow 0 read{2 * count + 1}_switch{2 * count}" + "_case1_call" * count + f" {values}"
    ports = (
        "let __read = __plan.start(__event_key).next().expect(\"wheel roll\"); "
        "assert_eq!(__read.operation(), tavern_core::rule::Operation::Read); "
        f"let __roll = c.g.rng.below(__plan.weight_total({count})); "
        f"let __bucket = __plan.weight_bucket({count}, __roll); "
        f"let k = __plan.configured_grade({count}); "
        "let side = me.side; let __switch = __read.body().next().expect(\"wheel outcome\"); "
        "match __bucket { "
    )
    for n, (name, _) in enumerate(weights):
        body = re.sub(r"(?<![:\w])cast_random_spell\(", "super::yogg::cast_random_spell(", bodies[name])
        ports += (
            f"{n} => {{ let __step = __switch.match_arm({n}).next().expect(\"wheel effect\"); "
            "assert_eq!(__step.operation(), tavern_core::rule::Operation::Effect); "
            + body + " }, "
        )
    return recipe, ports + '_ => unreachable!("wheel outcome outside its table"), }'


def wheel_sites(text, provider, buddy_module, root_module, close_at, trivia):
    masked = trivia.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    direct = r"super::yogg::wheel_of_yogg\(c, me\.side, (?P<grade>me\.golden|false)\)"
    alias = (
        r"pub fn yogg_spin\(c: &mut Ctx, side: Side\) \{\s*"
        r"super::yogg::wheel_of_yogg\(c, side, false\);\s*\}"
    )
    entries = [direct]
    imported = re.search(r"^use super::yogg::wheel_of_yogg;", masked, re.M)
    reexported = (
        re.search(r"^use super::\*;", masked, re.M)
        and re.search(r"^pub use yogg::wheel_of_yogg;", root_module, re.M)
        and not re.search(r"\bfn wheel_of_yogg\(", masked)
    )
    if imported or reexported:
        entries.append(r"wheel_of_yogg\(c, me\.side, (?P<local_grade>me\.golden|false)\)")
    if re.search(alias, buddy_module):
        entries.append(r"super::buddies_b::yogg_spin\(c, me\.side\)")
    pattern = re.compile(
        r"(?:(?P<hook>start_of_turn|on_attach):\s*Some\(|(?P<dual>every_turn!)\()"
        r"\s*(?P<entry>\|c, me\|\s*(?:" + "|".join(entries) + r"))\s*,?\s*\)"
    )
    for match in pattern.finditer(masked):
        grade = match["grade"] or match.groupdict().get("local_grade")
        result = wheel_program(provider, close_at, trivia, grade == "me.golden")
        if result is not None:
            start, end = match.span("entry")
            yield start, end, match["hook"] or match["dual"], None, *result
