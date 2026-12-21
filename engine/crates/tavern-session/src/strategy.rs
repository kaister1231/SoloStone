//! Per-table bot decisions. Keep only the pending end after a legal insertion.
//! A cloned transaction must also roll back that pending action.
use super::{formation, legacy, opening_curve};
use taverngym::{
    Action, Game, RulesConfig, bot,
    rng::Rng,
    state::{Minion, Player, Scouted},
};

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub(crate) struct Plan {
    moved: [Option<u32>; 8],
}

impl Plan {
    // The second value marks a search, for the offline benchmark.
    pub(super) fn choose(
        &mut self,
        g: &mut Game,
        p: usize,
        tempo: bool,
        scout: bool,
    ) -> (Action, bool) {
        if self.moved[p].take() == Some(g.turn)
            && g.players[p].pending.is_empty()
            && g.legal_mask(p)[Action::EndTurn.encode()]
        {
            return (Action::EndTurn, false);
        }
        let base = legacy(g, p);
        let buy = if tempo {
            recruit(g, p, base)
        } else {
            opening_curve(g, p, base)
        };
        let action = formation(g, p, buy);
        let pl = &g.players[p];
        if !scout
            || action != Action::EndTurn
            || g.turn < 6
            || pl.board.len() < 5
            || pl.actions_this_turn >= 36
            || !pl.pending.is_empty()
            || pl.skipping
        {
            return (action, false);
        }
        let history = recent(&pl.scouted, g.turn);
        if history.is_empty() {
            return (action, false);
        }
        let life = pl.health + pl.armor;
        let cap = g
            .cfg
            .damage_cap(g.turn, g.alive_count())
            .unwrap_or(i32::MAX);
        // Only pass visible observations into the simulator. The worker has
        // its own thread-local animation callbacks and profiling counters.
        let cfg = &g.cfg;
        let board = &pl.board;
        let tier = pl.tier;
        let turn = g.turn;
        let best = std::thread::scope(|scope| {
            std::thread::Builder::new()
                .stack_size(8 * 1024 * 1024)
                .spawn_scoped(scope, || {
                    search(cfg, turn, board, tier, life, cap, &history)
                })
                .expect("combat sampler")
                .join()
                .expect("combat sampler")
        });
        if let Some(mv) = best
            && g.legal_mask(p)[mv.encode()]
        {
            self.moved[p] = Some(g.turn);
            return (mv, true);
        }
        (action, true)
    }
}

// Regular lobby observations, (levels, opportunities). Bucket by the
// *previous* tier only. Laplace smoothing, abstain in the thin tail.
fn prior(turn: u32, tier: u8) -> Option<i32> {
    let (yes, total) = match (turn, tier) {
        (2, 1) => (19, 32),
        (3, 1) => (6, 13),
        (3, 2) => (1, 19),
        (4, 1) => (4, 6),
        (4, 2) => (9, 22),
        (5, 2) => (9, 17),
        (5, 3) => (2, 10),
        (6, 2) => (4, 10),
        (6, 3) => (7, 17),
        (7, 2) => (6, 6),
        (7, 3) => (10, 14),
        (7, 4) => (0, 9),
        (8, 3) => (3, 10),
        (8, 4) => (4, 19),
        (9, 3) => (3, 6),
        (9, 4) => (12, 18),
        (10, 4) => (2, 6),
        (10, 5) => (3, 12),
        (11, 5) => (2, 8),
        _ => return None,
    };
    Some(100 * (yes + 1) / (total + 2))
}

fn recruit(g: &Game, p: usize, base: Action) -> Action {
    let pl = &g.players[p];
    if !matches!(
        base,
        Action::Buy(_) | Action::Refresh | Action::EndTurn | Action::Upgrade
    ) || !pl.pending.is_empty()
        || pl.actions_this_turn >= 36
        || pl.skipping
    {
        return base;
    }
    let Some(mut score) = prior(g.turn, pl.tier) else {
        return base;
    };
    let legal = g.legal_mask(p);
    if !legal[Action::Upgrade.encode()] {
        return base;
    }
    let cost = g.upgrade_price(p);
    let spare = pl.gold - cost;
    if cost <= 1 || spare >= g.minion_price(p) && pl.board.len() >= 3 {
        return Action::Upgrade;
    }
    let life = pl.health + pl.armor;
    let pressure = life <= 15 || (life <= 22 && pl.stats.lost_last);
    let short = pl.board.len() < usize::min(g.turn.saturating_sub(1) as usize, 5);
    if pressure {
        score -= 35;
    }
    if short {
        score -= 20;
    }
    if !pl.stats.lost_last && !short {
        score += 10;
    }
    if pl.tier == 1 && g.turn >= 3 {
        score += 25;
    }
    if pl.tier >= 2 && g.turn > 2 * u32::from(pl.tier) {
        score += 20;
    }
    // A full price level competes with a real, affordable minion.
    let purchase = pl
        .shop
        .iter()
        .enumerate()
        .filter_map(|(i, slot)| {
            let m = slot.item.as_minion()?;
            legal[Action::Buy(i).encode()].then(|| (bot::minion_value(m), i))
        })
        .max();
    let room = pl.board.len()
        + pl.hand
            .iter()
            .filter(|x| x.item.as_minion().is_some())
            .count()
        < g.cfg.board_size;
    if g.turn == 2 && pl.tier == 1 && pl.stats.lost_last && purchase.is_some_and(|(v, _)| v >= 9) {
        score -= 15;
    }
    if !pl.board.is_empty() && score >= 52 && spare >= 0 {
        return Action::Upgrade;
    }
    if base == Action::Upgrade
        && (pressure || short || score < 35)
        && room
        && let Some((_, i)) = purchase
    {
        return Action::Buy(i);
    }
    base
}

fn recent(memory: &[Scouted], turn: u32) -> Vec<&Scouted> {
    let mut seen: Vec<_> = memory
        .iter()
        .filter(|s| s.turn > 0 && s.turn < turn && turn - s.turn <= 3 && s.board.len() >= 4)
        .collect();
    seen.sort_by_key(|s| std::cmp::Reverse(s.turn));
    seen.truncate(3);
    seen
}

// Rebuild the observed unit from visible characteristics. Do not bring
// along the other player's private counters, pool copies or pending plays.
fn observed(m: &Minion, i: usize) -> Minion {
    let mut seen = Minion::new(500_000 + i as u32, m.card);
    seen.atk = m.atk;
    seen.hp = m.hp;
    seen.max_hp = m.max_hp;
    seen.tier = m.tier;
    seen.races = m.races;
    seen.golden = m.golden;
    seen.kw = m.kw;
    seen.bonus_kw = m.bonus_kw;
    seen.shield_hits = m.shield_hits;
    seen.shield_max = m.shield_max;
    seen.attached.clone_from(&m.attached);
    seen.attachment_data.resize(seen.attached.len(), 0);
    seen
}

fn candidates(n: usize) -> Vec<Option<Action>> {
    let mut moves = vec![None];
    for from in 0..n {
        for to in [0, n - 1] {
            if from != to {
                moves.push(Some(Action::Move { from, to }));
            }
        }
    }
    moves
}

fn utility(winner: i32, damage: i32, life: i32, cap: i32) -> i32 {
    let loss = damage.min(cap).max(0);
    match winner {
        0 => 100,
        1 => -2 * loss.min(50) - if loss >= life { 150 } else { 0 },
        _ => 50,
    }
}

// One legal insertion per candidate. Paired random streams for ranking,
// then fresh rolls for the two finalists and the no-change control.
fn search(
    cfg: &RulesConfig,
    turn: u32,
    board: &[Minion],
    tier: u8,
    life: i32,
    cap: i32,
    history: &[&Scouted],
) -> Option<Action> {
    let mut cfg = cfg.clone();
    cfg.record_log = false;
    let mut scratch = Game::new(76543, cfg);
    scratch.next_eid = 1_000_000;
    scratch.ghost_player = None;
    scratch.turn = turn;
    for (seat, player) in scratch.players.iter_mut().enumerate() {
        *player = Player::new(seat);
    }
    scratch.players[0].tier = tier;
    scratch.players[1].tier = tier; // approximation, never query today's actual rival
    let mut schedule = Vec::new();
    let samples: Vec<Vec<_>> = history
        .iter()
        .enumerate()
        .map(|(i, s)| {
            schedule.extend(std::iter::repeat_n(i, (4 - (turn - s.turn)) as usize));
            s.board
                .iter()
                .enumerate()
                .map(|(j, m)| observed(m, j))
                .collect()
        })
        .collect();
    let options = candidates(board.len());
    let score = |index: usize, offset: usize, trials: usize| -> Option<i32> {
        let mut units = board.to_vec();
        if let Some(Action::Move { from, to }) = options[index] {
            let m = units.remove(from);
            units.insert(to, m);
        }
        let mut sum = 0;
        for i in 0..trials {
            let mut sim = scratch.clone();
            sim.players[0].board.clone_from(&units);
            sim.players[1]
                .board
                .clone_from(&samples[schedule[i % schedule.len()]]);
            sim.rng = Rng::new(812_000 + u64::from(turn) * 1000 + (i + offset) as u64);
            let out = sim.simulate_combat(0, Some(1), None);
            if out.truncated {
                return None;
            }
            sum += utility(out.winner as i32, out.damage, life, cap);
        }
        Some(sum)
    };
    let base = score(0, 0, 12)?;
    let mut ranked = Vec::new();
    for i in 1..options.len() {
        let points = score(i, 0, 12)?;
        if points > base {
            ranked.push((points, i));
        }
    }
    if ranked.is_empty() {
        return None;
    }
    ranked.sort_by_key(|r| std::cmp::Reverse(r.0));
    let mut best = score(0, 100, 24)? + 48;
    let mut pick = None;
    for &(_, index) in ranked.iter().take(2) {
        let points = score(index, 100, 24)?;
        if points > best {
            best = points;
            pick = options[index];
        }
    }
    pick
}
