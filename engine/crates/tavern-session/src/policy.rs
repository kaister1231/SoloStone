use tavern_core::placement::{self, Playout};
use taverngym::{
    Action, Game, bot,
    state::{Item, Pending},
};

include!("intervene.rs");

// Use the frozen strategy on every seat, including the legacy policy command.
pub(crate) fn ai(g: &mut Game, p: usize) -> Action {
    let base = bot::choose_action(g, p);
    intervene(g, p, base, 47)
}

pub fn placements(g: &Game) -> Vec<u8> {
    placement::project::<FinalTable>(g)
}

struct FinalTable(Game);

impl Playout for FinalTable {
    type State = Game;
    const SEATS: usize = <crate::position::Position as tavern_core::Rules>::SEATS;

    fn unrecorded(mut game: Game) -> Self {
        game.cfg.record_log = false;
        Self(game)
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
        let action = ai(&mut self.0, seat);
        self.0.apply(seat, action).ok()?;
        Some(())
    }

    fn standings(&self) -> impl Iterator<Item = (bool, u8)> {
        self.0.players.iter().map(|p| (p.alive, p.placement))
    }
}
