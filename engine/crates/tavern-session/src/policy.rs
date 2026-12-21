use tavern_core::placement::{self, Playout};
use taverngym::{
    Action, Game, bot,
    cards::db,
    state::{Item, Minion, Pending},
    types::{Kw, Mech},
};

include!("intervene.rs");

#[path = "strategy.rs"]
mod strategy;
pub(crate) use strategy::Plan;

pub(crate) fn ai(g: &mut Game, p: usize, plan: &mut Plan) -> Action {
    // Keep seat zero (including the policy command) on the original policy.
    // Frozen comparisons also need the original decisions in placement playouts.
    if p == 0 || cfg!(feature = "classic-replay") {
        return legacy(g, p);
    }
    let experimental = cfg!(feature = "experimental-bots");
    plan.choose(g, p, experimental, experimental).0
}

fn opening_curve(g: &Game, p: usize, base: Action) -> Action {
    // With a body in play, invest the second turn in a better next shop.
    // Don't preempt card plays, choices or a hero-specific action.
    if g.turn != 2 || !matches!(base, Action::Buy(_) | Action::Refresh | Action::EndTurn) {
        return base;
    }
    let pl = &g.players[p];
    if pl.tier == 1
        && pl.pending.is_empty()
        && !pl.board.is_empty()
        && pl.actions_this_turn < 40
        && g.legal_mask(p)[Action::Upgrade.encode()]
    {
        return Action::Upgrade;
    }
    base
}

// Maximise the sum of attack priorities weighted by decreasing chances of
// getting a swing. For this additive objective a descending order is optimal.
// The bonuses are heuristics, independent of hidden opponents and future rolls.
fn priority(m: &Minion) -> i64 {
    let mech = db().get(m.card).mech;
    let mut hits = i64::from(m.atk.max(0));
    if m.has(Kw::WINDFURY) {
        hits *= 2;
    }
    if m.has(Kw::CLEAVE) {
        hits *= 3;
    }
    if m.has(Kw::DIVINE_SHIELD) {
        hits += hits / 2;
    }
    hits + 25 * i64::from(mech.has(Mech::RALLY)) + 10 * i64::from(mech.has(Mech::DEATHRATTLE))
        - 30 * i64::from(mech.has(Mech::AVENGE))
}

// Each legal insertion fixes at least one position. Equal scores never force a move.
fn next_move(scores: &[i64]) -> Option<Action> {
    for (to, &current) in scores.iter().enumerate() {
        let from = (to..scores.len()).max_by_key(|&i| scores[i])?;
        if scores[from] > current {
            return Some(Action::Move { from, to });
        }
    }
    None
}

fn formation(g: &Game, p: usize, base: Action) -> Action {
    let pl = &g.players[p];
    if !matches!(base, Action::EndTurn)
        || g.turn < 2
        || pl.actions_this_turn >= 36
        || !pl.pending.is_empty()
        || pl.board.len() < 2
    {
        return base;
    }
    let scores: Vec<_> = pl.board.iter().map(priority).collect();
    match next_move(&scores) {
        Some(a) if g.legal_mask(p)[a.encode()] => a,
        _ => base,
    }
}

#[cfg(test)]
#[path = "bot_checks.rs"]
mod bot_checks;

pub(crate) fn legacy(g: &mut Game, p: usize) -> Action {
    let base = bot::choose_action(g, p);
    intervene(g, p, base, 47)
}

pub fn placements(g: &Game) -> Vec<u8> {
    placement::project::<FinalTable>(g)
}

struct FinalTable(Game, Plan);

impl Playout for FinalTable {
    type State = Game;
    const SEATS: usize = <crate::position::Position as tavern_core::Rules>::SEATS;

    fn unrecorded(mut game: Game) -> Self {
        game.cfg.record_log = false;
        Self(game, Plan::default())
    }

    fn is_over(&self) -> bool {
        self.0.is_over()
    }

    fn stopped(&self) -> bool {
        self.0.stopped_reason.is_some()
    }

    fn ready(&self, seat: usize) -> bool {
        self.0.needs_action(seat)
    }

    fn automatic(&mut self, seat: usize) -> bool {
        self.0.auto_claim_buddy(seat)
    }

    fn play_bot(&mut self, seat: usize) -> Option<()> {
        let action = ai(&mut self.0, seat, &mut self.1);
        self.0.apply(seat, action).ok()?;
        Some(())
    }

    fn standings(&self) -> impl Iterator<Item = (bool, u8)> {
        self.0.players.iter().map(|p| (p.alive, p.placement))
    }
}
