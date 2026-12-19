fn intervene(g: &Game, p: usize, base: Action, mode: u8) -> Action {
    let pl = &g.players[p];
    if mode >= 200 {
        if let Some(Pending::Trinket {
            options,
            free: false,
            ..
        }) = pl.pending.last()
        {
            if mode == 202 || mode == 203 {
                let mask = g.legal_mask(p);
                return options
                    .iter()
                    .enumerate()
                    .filter(|(i, _)| mask[Action::Choose(*i).encode()])
                    .min_by_key(|(_, t)| g.trinket_price(p, **t) * if mode == 202 { 1 } else { -1 })
                    .map(|(i, _)| Action::Choose(i))
                    .unwrap_or(base);
            }
        }
        if mode == 204 {
            if let Some(Pending::Timewarp { options, .. }) = pl.pending.last() {
                let mask = g.legal_mask(p);
                return options
                    .iter()
                    .enumerate()
                    .filter(|(i, _)| mask[Action::Choose(*i).encode()])
                    .max_by_key(|(_, (item, cost))| {
                        item.as_minion().map(bot::minion_value).unwrap_or(8) - 3 * cost
                    })
                    .map(|(i, _)| Action::Choose(i))
                    .unwrap_or(base);
            }
        }
    }
    let save_until = if mode == 205 { 5 } else { 7 };
    let mode = match mode {
        201 | 205 => 31,
        202..=204 => 47,
        _ => mode,
    };
    if mode == 0 || !pl.pending.is_empty() || pl.actions_this_turn >= 40 {
        return base;
    }
    let legal = g.legal_mask(p);
    let ok = |a: Action| legal[a.encode()];
    // Compare saving all button charges until turn 7 vs spending them whenever affordable.
    if mode & 48 != 0
        && ok(Action::DarkGift)
        && !matches!(base, Action::Play { .. } | Action::Magnetize { .. })
    {
        if mode & 32 != 0 || g.turn >= save_until {
            return Action::DarkGift;
        }
        if base == Action::DarkGift {
            return if ok(Action::Refresh) && pl.gold > g.minion_price(p) {
                Action::Refresh
            } else {
                Action::EndTurn
            };
        }
    }
    // Spend spare gold on usable shop spells instead of refreshing or passing.
    if mode & 1 != 0 && matches!(base, Action::Refresh | Action::EndTurn) {
        for (i, s) in pl.shop.iter().enumerate() {
            if matches!(s.item, Item::Spell { .. })
                && ok(Action::Buy(i))
                && matches!(g.slot_price(p, i), Some((_, false, _)))
            {
                return Action::Buy(i);
            }
        }
    }
    // Make room for a stronger minion sitting in hand on a full board.
    if mode & 2 != 0
        && pl.board.len() == g.cfg.board_size
        && matches!(base, Action::EndTurn | Action::Refresh | Action::Buy(_))
    {
        let best = pl
            .hand
            .iter()
            .filter(|h| h.locked == 0)
            .filter_map(|h| h.item.as_minion())
            .map(bot::minion_value)
            .max();
        if let (Some(b), Some((i, m))) = (
            best,
            pl.board
                .iter()
                .enumerate()
                .min_by_key(|(_, m)| bot::minion_value(m)),
        ) {
            if b > bot::minion_value(m) + 3 && ok(Action::Sell(i)) {
                return Action::Sell(i);
            }
        }
    }
    // Test a faster upgrade curve only when there is gold left after the upgrade.
    if mode & 4 != 0
        && matches!(
            base,
            Action::Buy(_) | Action::Refresh | Action::EndTurn | Action::Sell(_)
        )
        && ok(Action::Upgrade)
        && pl.gold - g.upgrade_price(p) >= g.minion_price(p)
        && pl.board.len() >= 3
    {
        return Action::Upgrade;
    }
    // Avoid spending on speculative pairs when the board is full and there is no triple.
    if mode & 8 != 0 && pl.board.len() == g.cfg.board_size {
        if let Action::Buy(i) = base {
            if let Item::Minion(m) = &pl.shop[i].item {
                let copies = pl
                    .board
                    .iter()
                    .filter(|x| !x.golden && x.card == m.card)
                    .count()
                    + pl.hand
                        .iter()
                        .filter_map(|h| h.item.as_minion())
                        .filter(|x| !x.golden && x.card == m.card)
                        .count();
                if copies == 1 && ok(Action::Refresh) && pl.gold > g.minion_price(p) {
                    return Action::Refresh;
                }
            }
        }
    }
    base
}
