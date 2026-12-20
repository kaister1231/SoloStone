"""Recompute existing bonuses in the core's order of zone traversal."""

import re


def resync_sites(text, engine, emitter, close_at, trivia):
    masked = trivia.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    aliases = [
        alias[1]
        for alias in re.finditer(
            r"^fn (\w+)\(c: &mut Ctx, side: Side\) \{\s*"
            r"c\.bump_player_stat\(side,\s*\|_\|\s*\{\}\);\s*\}",
            masked,
            re.M,
        )
    ]
    direct = r"c\.bump_player_stat\(me\.side,\s*\|_\|\s*\{\}\)"
    calls = [direct, *(rf"{alias}\(c,\s*me\.side\)" for alias in aliases)]
    call = "(?:" + "|".join(calls) + ")"
    pattern = re.compile(
        r"\bon_attach:\s*Some\(\s*(?P<entry>\|c,\s*me\|\s*"
        r"(?:" + call + r"|\{\s*" + call + r";?\s*\}))\s*\)"
    )
    candidates = list(pattern.finditer(masked))
    if not candidates:
        return
    engine = trivia.sub(lambda m: re.sub("[^\n]", " ", m[0]), engine)
    provider = re.search(
        r"pub fn bump_player_stat\(&mut self, side: Side, f: impl FnOnce\(&mut crate::state::PlayerStats\)\) \{",
        engine,
    )
    if provider is None:
        return
    provider_body = engine[provider.end():close_at(engine, provider.end() - 1)]
    expected = """
        let Some(p) = self.owner[side] else { return };
        let marked = crate::content::makeshift_marked(self, side);
        let combat = self.combat;
        let grow = self.g.cfg.volumizer_attached_grow;
        let observed = self.observe_batch(side, false);
        let Player {
            stats, trinkets, powers, board, hand, shop, health, ..
        } = &mut self.g.players[p];
        f(stats);
        for m in self.boards[side].iter_mut() {
            apply_bonuses_to(grow, stats, trinkets, powers, *health, false, m);
        }
        if combat {
            for m in board.iter_mut() {
                apply_bonuses_to(grow, stats, trinkets, powers, *health, false, m);
            }
        }
        for h in hand.iter_mut() {
            if let Item::Minion(m) = &mut h.item {
                apply_bonuses_to(grow, stats, trinkets, powers, *health, false, m);
            }
        }
        for slot in shop.iter_mut() {
            if let Item::Minion(m) = &mut slot.item {
                apply_bonuses_to(grow, stats, trinkets, powers, *health, true, m);
            }
        }
        self.finish_batch(side, observed, ObservedOp::Aura);
        if !marked.is_empty() {
            crate::content::makeshift_resynced(self, side, &marked);
        }
        self.mishmash_sync(side);
        crate::content::check_total_attack(self, side);
    """
    if provider_body.split() != expected.split():
        return
    recipe, ports = emitter().emit("""
        let Some(p) = c.owner[me.side] else { return; };
        let (marked, combat, grow, observed) = (
            crate::content::makeshift_marked(c, me.side), c.combat,
            c.g.cfg.volumizer_attached_grow, c.observe_batch(me.side, false)
        );
        let crate::state::Player {
            stats, trinkets, powers, board, hand, shop, health, ..
        } = &mut c.g.players[p];
        for m in c.boards[me.side].iter_mut() {
            crate::engine::apply_bonuses_to(grow, stats, trinkets, powers, *health, false, m);
        }
        if combat {
            for m in board.iter_mut() {
                crate::engine::apply_bonuses_to(grow, stats, trinkets, powers, *health, false, m);
            }
        }
        for m in hand.iter_mut().filter_map(|h| h.item.as_minion_mut()) {
            crate::engine::apply_bonuses_to(grow, stats, trinkets, powers, *health, false, m);
        }
        for m in shop.iter_mut().filter_map(|slot| slot.item.as_minion_mut()) {
            crate::engine::apply_bonuses_to(grow, stats, trinkets, powers, *health, true, m);
        }
        finish_resync();
    """, False)
    ports = ports.replace("finish_resync();", (
        "c.finish_batch(me.side, observed, tavern_core::effect::MinionOp::Aura); "
        "if !marked.is_empty() { crate::content::makeshift_resynced(c, me.side, &marked); } "
        "c.mishmash_sync(me.side); crate::content::check_total_attack(c, me.side);"
    ))
    for candidate in candidates:
        begin, end = candidate.span("entry")
        yield begin, end, "on_attach", None, recipe, ports
