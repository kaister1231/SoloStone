"""Route the last direct board count and triple loop through core decisions."""

import re


def final_board_sites(text):
    from rule_import import FlowEmitter, TRIVIA

    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    count = re.compile(
        r"\bstart_of_turn:\s*Some\(\s*(\|c, me\|\s*\{\s*"
        r"let n = distinct_type_count\(c, me\.side\);\s*c\.gain_gold\(me\.side, n\);\s*\})\s*\)"
    )
    triple = re.compile(
        r"\bon_attach:\s*Some\(\s*(\|c, me\| c\.check_triples\(me\.side\))\s*\)"
    )
    for site in count.finditer(masked):
        nodes = [("read", "mut count = 0i32", [
            ("each", "_ in crate::content::one_minion_per_type(c, me.side, |_| true)", [
                ("set", "count += 1", []),
            ]),
            ("give", "c.gain_gold(me.side, count)", []),
        ])]
        emitter = FlowEmitter()
        ports = emitter.block(nodes, "__plan.start(__event_key)")
        yield *site.span(1), "start_of_turn", None, "flow 0 " + "_".join(emitter.ops), ports
    for site in triple.finditer(masked):
        nodes = [
            ("call", "c.flow_triple_guard(me.side)", []),
            ("require", "Some(p) = c.owner[me.side]", [
                ("if", "!(c.combat || c.no_triples || c.g.ending_turn || c.g.players[p].ended_turn)", [
                    ("choice", "c.g.players[p].pending.iter().any(|x| matches!(x, "
                     "crate::state::Pending::Target { .. } | crate::state::Pending::ChooseOne { .. }))", (
                        [("set", "c.g.players[p].triples_held = true", [])],
                        [("if", "!c.g.players[p].pending.iter().any(|x| "
                         "matches!(x, crate::state::Pending::Discover { .. }))", [
                            ("while", "true", [
                                ("requirebreak", "Some((card, surprise, gsurprise)) = c.flow_triple_input(me.side, p)", [
                                    ("call", "c.flow_triple_apply(me.side, p, card, surprise, gsurprise)", []),
                                ]),
                            ]),
                        ])],
                    )),
                ]),
            ]),
        ]
        emitter = FlowEmitter()
        ports = emitter.block(nodes, "__plan.start(__event_key)")
        yield *site.span(1), "on_attach", None, "flow 0 " + "_".join(emitter.ops), ports


def triple_support(source):
    from rule_import import TRIVIA, close_at

    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), source)
    origin = re.search(r"^    pub fn check_triples\(&mut self, side: Side\) \{", masked, re.M)
    if not origin:
        raise ValueError("Triple provider is missing")
    end = close_at(masked, origin.end() - 1)
    loop = re.search(r"^        loop \{", masked[origin.end():end], re.M)
    if not loop:
        raise ValueError("Triple provider loop is missing")
    start = origin.end() + loop.end()
    finish = close_at(masked, start - 1)
    body = source[start:finish]
    parts = re.fullmatch(
        r"(?P<pick>\s*let surprise = crate::cardid!\([^\n]+\);\s*"
        r"let gsurprise = db\(\)\.golden_of\(surprise\);\s*"
        r"let \(pick, _, _\) = self\.triple_match\(side, p, None\);)\s*"
        r"let Some\(card\) = pick else \{\s*return;\s*\};"
        r"(?P<effect>\s*let need = self\.triple_need\(side, card\);.+?)\s*",
        body,
        re.S,
    )
    if not parts or masked[finish + 1:end].strip():
        raise ValueError("Triple provider iteration changed")
    original = """
            let Some((card, surprise, gsurprise)) = self.flow_triple_input(side, p) else {
                return;
            };
            self.flow_triple_apply(side, p, card, surprise, gsurprise);
        """
    helpers = (
        "\n\n    pub(crate) fn flow_triple_guard(&mut self, side: Side) {\n"
        "        self.guard(crate::guard::Site::Triples, side as u32);\n    }"
        "\n\n    pub(crate) fn flow_triple_input(&mut self, side: Side, p: usize)"
        " -> Option<(CardId, CardId, CardId)> {"
        + parts["pick"] + "\n        pick.map(|card| (card, surprise, gsurprise))\n    }"
        "\n\n    pub(crate) fn flow_triple_apply(&mut self, side: Side, p: usize, card: CardId,"
        " surprise: CardId, gsurprise: CardId) {"
        + parts["effect"] + "\n    }"
    )
    return source[:start] + original + source[finish:end + 1] + helpers + source[end + 1:]
