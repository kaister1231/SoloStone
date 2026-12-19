"""Compile historical text heuristics once, before the private database is published.

Only the checked M0 input goes through this adapter. Move whole predicates out
of the private source instead of keeping another list of localized game data.
"""
from pathlib import Path
import re
from textwrap import dedent, indent

from legacy import stage


def isolate(files, crate):
    prefix = f"{crate}/src/"
    code = {k[len(prefix):-3]: v.decode("utf-8") for k, v in files.items()
            if k.startswith(prefix) and k.endswith(".rs")}
    template = stage.read(Path(__file__).with_name("catalog_facts.rs")).decode("utf-8")

    def change(file, anchor, replacement):
        if code[file].count(anchor) != 1:
            raise ValueError(f"Unexpected catalog boundary in {file}: {anchor[:45]!r}")
        code[file] = code[file].replace(anchor, replacement)

    def take(file, first, last, replacement):
        start = code[file].index(first)
        end = code[file].index(last, start) + len(last)
        old = code[file][start:end]
        change(file, old, replacement)
        return old

    def splice(name, value, spaces=8):
        nonlocal template
        marker = " " * spaces + f"/*{name}*/"
        if template.count(marker) != 1:
            raise ValueError(f"Missing catalog predicate: {name}")
        template = template.replace(marker, indent(dedent(value), " " * spaces))

    change("script", "widen_targets(mut s: Script, text: &str)",
           "widen_targets(mut s: Script, friendly: bool)")
    change("script", 'if text.to_lowercase().contains("friendly") {', "if friendly {")
    change("script", "widen_targets(s, &d.get(c).text)", "widen_targets(s, d.get(c).facts.friendly)")
    splice("KEYWORD_ONLY", take("script", "    let text = d.text.trim();",
                                "    stripped.is_empty()", "    d.facts.keyword_only"))

    content = "content/mod"
    early = take(content, "                let text = &db().get(db().normal_of(c.cid)).text;",
                 "u8::from(cast) | (u8::from(play) << 1)",
                 "                db().get(db().normal_of(c.cid)).facts.early")
    splice("EARLY", early.split("\n", 1)[1])
    splice("NUMBER", take(content, "        let num_after = |text:", "\n        };", ""))
    fields = ("tier", "turn", "once", "start_only", "on_turn")
    splice("LIMITS", take(content, "                    tier: num_after(&c.text,",
                          'on_turn: num_after(&c.text, "On Turn").unwrap_or(0),',
                          "\n".join(f"                    {k}: c.facts.{k}," for k in fields)), 12)

    # Only name matching is eager. Resolving the first implemented power here
    # would recurse into the database while the script registry is initializing.
    take(content, '/// The Hero Power named ', '    let first = named.next()?;',
         """/// Prefer an implemented candidate, preserving catalog order as the fallback.
pub fn hero_power_for(card: CardId) -> Option<CardId> {
    let mut named = db().get(card).facts.powers.iter().map(|&id| db().get(id));
    let first = named.next()?;""")
    take("content/hero_powers", "            let text = &db().get(me.card).text;",
         "if let Some(hp) = hero_power_named(name)", "            if let Some(hp) = hero_power_for(me.card)")
    take("content/timewarp", "            let name = d.text.split(", ".unwrap_or_default();\n", "")
    change("content/timewarp", "hero_power_named(name)", "hero_power_for(d.cid)")

    change("recruit", '.name.ends_with("Baller")', ".facts.baller")
    change("content/buddies_a", 'm.name().contains("Whelp")',
           "crate::cards::db().get(m.card).facts.whelp")
    offers = "content/trinket_offers"
    change(offers, '.text.contains("rewind it")', ".facts.rewinds")
    normal = "db().get(db().normal_of(m.card))"
    tiger = take(offers, f"matches!(\n                {normal}.name.as_str(),",
                 "\n            )", normal + ".facts.tiger")
    template = template.replace("/*TIGER*/", tiger.replace(normal, "c"))

    # Only rendering and diagnostic call sites may still read these fields.
    # Leave minion.name() alone. Unexpected consumers should fail compilation.
    for file in ("debug", "state", "guard", "combat", "engine", "flow", "recruit",
                 content, "content/heroes", "content/trinkets_p6", "content/timewarp"):
        code[file] = re.sub(r"\.(name_zh|text_zh|text|name)\b(?!\s*\()", r".display().\1", code[file])

    for field in ("name", "name_zh", "text", "text_zh"):
        change("cards", f"    pub {field}: String,\n", "")
        change("cards", f"                    {field}: c.{field}.clone(),\n", "")
    change("cards", "pub struct CardDef {", "pub struct CardDef {\n    pub(crate) facts: RuleFacts,")
    change("cards", "pub struct CardDb {", "pub struct CardDb {\n    labels: Vec<CardLabels>,")
    change("cards", "        let cards = raw\n",
           "        let powers = power_index(&raw.cards);\n        let cards = raw\n")
    change("cards", "                    cid: CardId(i as u16),",
           "                    facts: RuleFacts::compile(c, &powers),\n                    cid: CardId(i as u16),")
    change("cards", "            client_version: raw.meta.client_version,",
           "            labels: raw.cards.into_iter().map(CardLabels::from).collect(),\n"
           "            client_version: raw.meta.client_version,")
    code["cards"] += "\n" + template
    for key, data in code.items():
        files[f"{prefix}{key}.rs"] = data.encode("utf-8")
