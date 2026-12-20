"""Lower the shared creation offer across hero and trinket hooks."""
import re


def creation_support(text):
    """Retain private pool data and its filter inside their original module."""
    import rule_import as engine

    declaration = re.search(r"^pub fn craft\(c: &mut Ctx, side: Side\) \{", text, re.M)
    if not declaration:
        return None
    tail = engine.close_at(text, declaration.end() - 1)
    reads = re.search(
        r"let dragons = c\.g\.lobby_races\.intersects\(Races::DRAGON\);\s*"
        r"let cands: Vec<CardId> = POOL1\s*\.iter\(\)\s*"
        r"\.filter\(\|id\| dragons \|\| \*\*id != " + engine.LITERAL + r"\)\s*"
        r"\.map\(\|id\| cid\(id\)\)\s*\.collect\(\);\s*offer\(c, side, STEP1, cands\);",
        text[declaration.end():tail],
    )
    if not reads:
        return None
    pool = reads[0].rsplit("offer(", 1)[0].rstrip()
    return text + (
        "\npub(super) fn __creation_inputs(c: &Ctx) -> Vec<CardId> {\n"
        + pool + "\n    cands\n}\npub(super) fn __creation_source() -> CardId { cid(STEP1) }\n"
    )


def creation_sites(text):
    import rule_import as engine

    sites = re.compile(
        r"\b(hero_power|on_attach):\s*Some\(\s*"
        r"(\|c,\s*me(?P<target>,\s*_)?\|\s*"
        r"(?:super::heroes_special::)?putricide_craft\(c, me\.side\))(?=\s*\))"
    )
    for site in sites.finditer(text):
        hook = site[1]
        if (hook == "hero_power") != bool(site["target"]):
            continue
        program = engine.FlowEmitter()
        band = """cands.iter().copied().filter(|x| {
            let k = db().get(*x).tier;
            k <= tier && band.is_none_or(|n| k + n >= tier) && !out.contains(x)
        }).collect::<Vec<_>>()"""
        fallback = "cands.iter().copied().filter(|x| !out.contains(x)).collect::<Vec<_>>()"
        items = "out.into_iter().map(|x| Item::Minion(c.new_minion(me.side, x))).collect()"
        giver = "c.src.filter(|s| crate::engine::hand_protected(*s)).map_or(0, |s| i32::from(s.base().0) + 1)"
        steps = [
            ("set", "c.set_card_data(me.side, super::putricide::__creation_source(), " + giver + ")", []),
            ("read", "cands = super::putricide::__creation_inputs(c)", [
                ("read", "tier = c.tier(me.side).min(6)", [
                    ("read", "mut out = Vec::<CardId>::new()", [
                        ("each", "band in [Some(1u8), Some(2u8), None]", [
                            ("read", "ok = creation_band()", [
                                ("select", ("ok", "ok.is_empty()", fallback, "ok"), [
                                    ("with", "Some(&card) = c.g.rng.pick(&ok)", [
                                        ("call", "out.push(card)", []),
                                    ]),
                                ]),
                            ]),
                        ]),
                        ("read", "items = " + items, [
                            ("call", "c.offer_discover(me.side, super::putricide::__creation_source(), items)", []),
                        ]),
                    ]),
                ]),
            ]),
        ]
        ports = program.block(steps, "__plan.start(__event_key)")
        ports = ports.replace("creation_band()", " ".join(band.split()))
        recipe = "flow 0 " + "_".join(program.ops)
        yield *site.span(2), hook, "_" if hook == "hero_power" else "", recipe, ports
