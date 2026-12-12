use std::collections::BTreeSet;
use std::env;
use taverngym::{
    Action, Game, RulesConfig, bot,
    state::{Item, Pending},
    types::Races,
};

// Experimental interventions at a single seat. No opponent private state or future RNG.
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

fn trial(seed: u64, cfg: RulesConfig, mode: u8) -> String {
    let seat = seed as usize % 8;
    let mut g = Game::new(seed, cfg);
    let mut pressed = 0;
    let mut attempts = 0;
    let mut offered = 0;
    let mut first = 0;
    let mut seen = BTreeSet::new();
    let (mut changed, mut fallback, mut buddy, mut first_gold) = (0, 0, false, -1);
    let mut guard = 0;
    while !g.is_over() && g.stopped_reason.is_none() {
        guard += 1;
        assert!(guard < 10000);
        for p in 0..8 {
            let mut steps = 0;
            let t = g.turn;
            while g.needs_action(p) && g.turn == t {
                steps += 1;
                assert!(steps <= 200);
                let pl = &g.players[p];
                if t == 1 && p == seat && first_gold < 0 {
                    first_gold = pl.gold
                }
                buddy |= pl.buddy_button.is_some();
                match pl.pending.last() {
                    Some(Pending::Timewarp { .. }) => {
                        seen.insert((0, t, p));
                    }
                    Some(Pending::Quest { .. }) => {
                        seen.insert((1, t, p));
                    }
                    Some(Pending::Trinket { .. }) => {
                        seen.insert((2, t, p));
                    }
                    _ => (),
                }
                if g.auto_claim_buddy(p) {
                    continue;
                }
                if g.can_dark_gift(p) && g.legal_mask(p)[Action::DarkGift.encode()] {
                    offered += 1;
                }
                let base = bot::choose_action(&mut g, p);
                // 201..205 test a new policy at one seat vs seven policy-47 opponents.
                let profile = match mode {
                    201..=205 => {
                        if p == seat {
                            mode
                        } else {
                            47
                        }
                    }
                    0..=63 => {
                        if p == seat {
                            mode
                        } else {
                            0
                        }
                    }
                    64..=127 => mode & 63,
                    128..=191 => {
                        if p == seat {
                            0
                        } else {
                            mode & 63
                        }
                    }
                    _ => panic!("bad mode"),
                };
                let action = intervene(&g, p, base, profile);
                if action == Action::DarkGift {
                    attempts += 1;
                    if p == seat {
                        pressed += 1;
                    }
                    if first == 0 {
                        first = t;
                    }
                }
                if action != base {
                    changed += 1
                }
                if g.apply(p, action).is_err() {
                    assert_eq!(action, base);
                    fallback += 1;
                    let alt = if g.players[p].pending.is_empty() {
                        Action::EndTurn
                    } else {
                        Action::Choose(0)
                    };
                    g.apply(p, alt).unwrap();
                }
                if g.players[p].ended_turn || !g.players[p].alive {
                    break;
                }
            }
        }
    }
    assert!(g.is_over() && g.stopped_reason.is_none());
    let pl = &g.players[seat];
    let n = |kind: u8, t: u32| {
        seen.iter()
            .filter(|(k, r, _)| *k == kind && *r == t)
            .count()
    };
    let n5 = seen.iter().filter(|(k, r, _)| *k == 2 && *r == 5).count();
    let n8 = seen.iter().filter(|(k, r, _)| *k == 2 && *r == 8).count();
    let any_trinkets = seen.iter().filter(|(k, _, _)| *k == 2).count();
    let any_warp = seen.iter().filter(|(k, _, _)| *k == 0).count();
    let total_uses: u32 = g.players.iter().map(|x| x.dark_gift_uses).sum();
    assert_eq!(total_uses, attempts);
    let ab = g.lobby_races.intersects(Races::ABERRATION);
    format!(
        "{seed},{seat},{mode},{},{},{changed},{fallback},{},{},{},{},{},{},{buddy},{ab},{first_gold},{},{},{pressed},{attempts},{offered},{first},{any_trinkets},{any_warp},{n5},{n8}",
        pl.placement,
        g.turn,
        n(0, 6),
        n(0, 9),
        n(1, 4),
        n(2, 6),
        n(2, 9),
        pl.tier,
        g.truncated_combats,
        g.turn_limit_end
    )
}
fn main() {
    let args: Vec<_> = env::args().collect();
    let cfg = RulesConfig::from_json(&std::fs::read_to_string(&args[1]).unwrap()).unwrap();
    let start = args[2].parse::<u64>().unwrap();
    let count = args[3].parse::<u64>().unwrap();
    let modes = args[4]
        .split(',')
        .map(|s| s.parse::<u8>().unwrap())
        .collect::<Vec<_>>();
    println!(
        "seed,seat,mode,place,turn,changed,fallback,warp6,warp9,quest4,trinket6,trinket9,tier,buddy,aberration,first_gold,truncated,limit,seat_gifts,all_gifts,gift_legal_steps,first_gift_turn,trinket_events,warp_events,trinket5,trinket8"
    );
    let results: Vec<_> = std::thread::scope(|scope| {
        let mut threads = vec![];
        for lane in 0..6 {
            let modes = &modes;
            let cfg = &cfg;
            threads.push(scope.spawn(move || {
                let mut rows = vec![];
                for seed in (start + lane..start + count).step_by(6) {
                    for &mode in modes {
                        rows.push((seed, mode, trial(seed, cfg.clone(), mode)));
                    }
                }
                rows
            }));
        }
        threads
            .into_iter()
            .flat_map(|h| h.join().unwrap())
            .collect()
    });
    let mut results = results;
    results.sort();
    for (_, _, line) in results {
        println!("{line}");
    }
}
