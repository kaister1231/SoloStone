"""Move simple, complete callbacks in the pinned QA copy into v1 rows.

The public core never sees source code. This importer runs only after the
source digest check. Reject changes to the recognized set even when the
remaining callbacks would still compile and the ABI suite happens to pass.
"""
from collections import Counter
from pathlib import Path
import re

from legacy import stage


# Only closed one-expression hooks. Never rewrite a subexpression, a macro
# variable, a multiline body, a target computation or a scheduled effect.
CALL = re.compile(
    r"(?P<signature>\|c, me(?P<arg>, (?:_|_e|t))?\| )"
    r"(?P<body>(?P<op>c\.gain_gold|c\.gold_next_turn|c\.add_max_gold|"
    r"give_n|summon_n|c\.buff|spell_buff|gem_bonus)"
    r"\((?P<args>(?:[^(){}\n]|me\.g\(\))*)\))"
    r"(?=\)+,?[ \t]*(?://[^\n]*)?$)", re.MULTILINE)
HOOK = re.compile(
    r"\b(?P<field>battlecry|deathrattle|rally|on_sell|on_attach|spell|hero_power|"
    r"start_of_turn|end_of_turn|on_event|avenge): Some\((?:\(\d+, \d+, )?$"
    r"|(?<!\w)(?P<helper>sp|tsp|plain|target_spell|active|each_turn|every_turn!)\([^()]*$")
KEY = re.compile(r'"[a-zA-Z0-9_]+"|(?:[a-z_]+::)?[A-Z][A-Z_0-9]*')
ECONOMY = {"c.gain_gold": "gold", "c.gold_next_turn": "next_gold", "c.add_max_gold": "max_gold"}
EXPECTED = {"gold": 15, "next_gold": 5, "max_gold": 6, "give": 68,
            "summon": 12, "self": 8, "target": 5, "gem": 7}
PREVIEW = re.compile(
    r'^(?P<start> +(?P<key>"[A-Za-z0-9_]+"),[^\n]*\n +Script \{\n(?: +//[^\n]*\n)*'
    r' +shown: Some\(\|c, sh\| )(?P<old>[^\n]+)'
    r'(?P<end>\),\n +\.\.(?:tsp|target_spell)\(ANY, \|c, me, t\| '
    r'crate::content::compiled::fire\(c, me, t, (?P<slot>\d+)\)\))$', re.MULTILINE)


def amount(expr, count=False):
    if expr.isascii() and expr.isdigit():
        return expr
    suffix = " as usize" if count else ""
    matched = re.fullmatch(r"(?:(\d+) \* )?me\.g\(\)" + suffix, expr)
    if not matched:
        return None
    base = int(matched[1] or 1)
    return f"{base}/{2 * base}"


def convert(op, args):
    """Return the numeric recipe and optional provider key, preserving its scope."""
    fields = args.split(", ")
    if op in ECONOMY and len(fields) == 2 and fields[0] == "me.side":
        if n := amount(fields[1]):
            return f"{ECONOMY[op]} {n}", None
    if op == "give_n" and len(fields) == 4 and fields[:2] == ["c", "me.side"]:
        if KEY.fullmatch(fields[2]) and (n := amount(fields[3], True)):
            return f"give {n}", fields[2]
    if op == "summon_n" and len(fields) == 5 and fields[:2] == ["c", "me"]:
        mode = {"false": "normal", "me.golden": "match"}.get(fields[4])
        if mode and KEY.fullmatch(fields[2]) and (n := amount(fields[3], True)):
            return f"summon {n} {mode}", fields[2]
    destination = {
        ("c.buff", "me.eid"): "self",
        ("spell_buff", "c, me, t"): "target",
        ("gem_bonus", "c, me.side"): "gem",
    }.get((op, ", ".join(fields[:-2])))
    if destination and (atk := amount(fields[-2])) and (hp := amount(fields[-1])):
        return f"{destination} {atk} {hp}", None
    return None


def lower(source, first=0):
    rows, probes, recordings, sites = [], [], [], []

    def replace(match):
        prefix = source[source.rfind("\n", 0, match.start()) + 1:match.start()]
        hook = HOOK.search(prefix)
        if not hook or "//" in prefix:
            return match[0]
        result = convert(match["op"], match["args"])
        if not result:
            return match[0]
        recipe, key = result
        targeted = match["arg"] == ", t"
        if targeted != (match["op"] == "spell_buff"):
            raise ValueError("Unexpected target binding")
        slot = first + len(rows)
        binding = f"Some({key})" if key else "None"
        rows.append(f'    ("{recipe}", {binding}),')
        target = "t" if targeted else "0"
        replacement = f"crate::content::compiled::fire(c, me, {target}, {slot})"
        # Normalize only the probe's calling convention. Keep the original
        # expression verbatim and in scope for constants local to this module.
        sig = "|c, me, t|" if targeted else "|c, me, _|"
        probes.append(f"    ({sig} {match['body']}, {sig} {replacement}),")
        # Compile the unconverted expression a second time against a recorder.
        # Its return value is the old primitive, independent of the v1 parser.
        recordings.append(f"    {sig} {match['body']},")
        sites.append((hook["field"] or hook["helper"], recipe))
        return match["signature"] + replacement

    rewritten = CALL.sub(replace, source)
    if rows:
        rewritten += "\npub(super) const RULE_ROWS: &[crate::content::compiled::Row] = &[\n"
        rewritten += "\n".join(rows) + "\n];\n"
        rewritten += '\n#[cfg(feature = "rule-checks")]\n'
        rewritten += "pub(super) const RULE_PROBES: &[(crate::script::FxT, crate::script::FxT)] = &[\n"
        rewritten += "\n".join(probes) + "\n];\n"
        rewritten += '\n#[cfg(feature = "rule-checks")]\n'
        rewritten += "pub(super) const RULE_RECORDINGS: &[crate::content::compiled::record::Probe] = {\n"
        rewritten += "    #[allow(unused_imports)] use crate::content::compiled::record::*;\n    &[\n"
        rewritten += "\n".join(recordings) + "\n    ]\n};\n"
    return rewritten, sites


def link_previews(source, sites, previews):
    """Only couple adjacent displays whose old values agree with the effect."""
    def replace(m):
        slot = int(m["slot"])
        op, atk, hp = sites[slot][1].split()
        both = f"shown_spell_stats(c, sh, {atk}, {hp})"
        attack = f"vec![c.spell_extra(sh.side).0.saturating_add({atk})]"
        if op != "target" or not (m["old"] == both or (hp == "0" and m["old"] == attack)):
            raise ValueError(f"Unexpected spell preview for rule {slot}")
        previews.append(f'({m["key"]}, |c, sh| {m["old"]}),')
        flag = "true" if m["old"] == attack else "false"
        return f'{m["start"]}crate::content::compiled::shown(c, sh, {slot}, {flag}){m["end"]}'

    return PREVIEW.sub(replace, source)


def migrate(files, crate):
    prefix = f"{crate}/src/content/"
    modules, sites, previews, bindings = [], [], [], []
    for key in sorted(files):
        if not key.startswith(prefix) or not key.endswith(".rs") or key == prefix + "mod.rs":
            continue
        rewritten, entries = lower(files[key].decode(), len(sites))
        if entries:
            for slot, (hook, recipe) in enumerate(entries, len(sites)):
                bindings.append(dict(slot=slot, module=Path(key).stem,
                                     hook=hook, action=recipe.split()[0]))
            sites.extend(entries)
            files[key] = link_previews(rewritten, sites, previews).encode()
            modules.append(Path(key).stem)
    counts = Counter(recipe.split()[0] for _, recipe in sites)
    if counts != EXPECTED or len(modules) != 34 or len(previews) != 3:
        raise ValueError(f"Review changed coverage: {counts}, modules={len(modules)}, previews={len(previews)}")
    bridge = stage.read(Path(__file__).with_name("rule_bridge.rs")).decode()
    recording = stage.read(Path(__file__).with_name("rule_record.rs")).decode()
    bridge += '\n#[cfg(feature = "rule-checks")]\npub mod record {\n' + recording + "\n}\n"
    bridge = bridge.replace("/*PREVIEWS*/", "\n".join(previews))
    for kind in ("ROWS", "PROBES", "RECORDINGS"):
        group = "\n".join(f"crate::content::{module}::RULE_{kind}," for module in modules)
        bridge = bridge.replace(f"/*{kind}*/", group)
    body = files[prefix + "mod.rs"].decode()
    marker = "    let mut v = minions::scripts();"
    if body.count(marker) != 1:
        raise ValueError("Unexpected script registration boundary")
    body = body.replace(marker, "    compiled::table();\n" + marker)
    files[prefix + "mod.rs"] = (body + "\npub mod compiled {\n" + bridge + "\n}\n").encode()
    files[f"{crate}/Cargo.toml"] += b'\n[features]\nrule-checks = []\n'
    return dict(version=1, actions=dict(counts), bindings=bindings,
                modules=len(modules), previews=len(previews), total=len(sites))
