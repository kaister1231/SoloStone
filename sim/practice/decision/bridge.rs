use taverngym::{
    Action, Game, RulesConfig, bot,
    state::{Item, Pending},
};
// Score two single-decision interventions from identical initial conditions.
// No save, installed client, network, or external process access.
include!("policy.inc");

fn measure(seed: u64, route: u32) -> Option<[i32; 16]> {
    let mut g = Game::new(
        seed,
        RulesConfig::from_json(include_str!("preset.json")).ok()?,
    );
    let mut row = [0; 16];
    let mut acted = false;
    let mut steps = 0;
    while !g.is_over() && g.stopped_reason.is_none() {
        let mut progress = false;
        for p in 0..8 {
            let t = g.turn;
            while g.needs_action(p) && g.turn == t {
                steps += 1;
                if steps > 24000 {
                    return None;
                }
                progress = true;
                if g.auto_claim_buddy(p) {
                    continue;
                }
                let pl = &g.players[p];
                let pick = p == 0
                    && !acted
                    && t >= 3
                    && t <= 7
                    && pl.pending.is_empty()
                    && g.can_dark_gift(p)
                    && g.upgrade_price(p) > 0
                    && g.upgrade_price(p) + g.cfg.dark_gift_cost > pl.gold
                    && g.legal_mask(p)[Action::Upgrade.encode()]
                    && g.legal_mask(p)[Action::DarkGift.encode()];
                let a = if pick {
                    row[0] = t as i32;
                    row[1] = pl.tier as i32;
                    row[2] = pl.gold;
                    row[3] = g.upgrade_price(p);
                    row[4] = g.cfg.dark_gift_cost;
                    row[5] = pl.health + pl.armor;
                    row[6] = pl.board.len() as i32;
                    row[7] = pl.board.iter().map(|m| m.atk).sum();
                    row[8] = pl.board.iter().map(|m| m.hp).sum();
                    if route == 0 {
                        return Some(row);
                    }
                    acted = true;
                    if route == 1 {
                        Action::Upgrade
                    } else {
                        Action::DarkGift
                    }
                } else {
                    let base = bot::choose_action(&mut g, p);
                    intervene(&g, p, base, 47)
                };
                g.apply(p, a).ok()?;
                if pick {
                    row[9] = g.players[p].gold;
                    row[10] = g.players[p].tier as i32;
                }
                if g.players[p].ended_turn || !g.players[p].alive {
                    break;
                }
            }
        }
        if !progress || (!acted && g.turn > 7) {
            return None;
        }
        if acted && row[11] == 0 && g.turn as i32 > row[0] {
            row[11] = g.players[0].health + g.players[0].armor;
        }
    }
    if !acted
        || g.stopped_reason.is_some()
        || g.truncated_combats > 0
        || g.turn_limit_end
        || g.players[0].placement == 0
    {
        return None;
    }
    row[12] = g.players[0].placement as i32;
    row[13] = g.turn as i32;
    Some(row)
}

// The caller supplies a writable array of 16 signed 32-bit integers.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn lab_decision(seed: u64, route: u32, output: *mut i32) -> i32 {
    if route > 2 || output.is_null() {
        return -1;
    }
    match std::panic::catch_unwind(|| measure(seed, route)) {
        Ok(Some(data)) => {
            unsafe { std::ptr::copy_nonoverlapping(data.as_ptr(), output, 16) };
            1
        }
        Ok(None) => 0,
        Err(_) => -2,
    }
}
