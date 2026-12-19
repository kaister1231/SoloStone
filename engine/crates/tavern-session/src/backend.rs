//! Bind the shared driver to the pinned simulator without exposing its types to the core.
use crate::{
    policy,
    position::{self, Position},
};
use tavern_core::{Mode, Rules, Status, Step, lobby, practice};
use taverngym::{Action, Game};

impl Rules for Position {
    type View = Game;
    type Action = Action;
    type Capture = Option<bool>;
    const SEATS: usize = 8;

    fn start(seed: u64, four: bool, flags: u8) -> Option<Self> {
        Position::start(seed, four, flags)
    }

    fn view(&self) -> &Game {
        &self.game
    }

    fn status(&self) -> Status {
        let g = &self.game;
        if g.stopped_reason.is_some() || g.truncated_combats > 0 || g.turn_limit_end {
            Status::Invalid
        } else if g.is_over() || !g.players[0].alive {
            Status::Finished
        } else {
            Status::Active
        }
    }

    fn ready(&self, seat: usize) -> bool {
        self.game.needs_action(seat)
    }

    fn automatic(&mut self, seat: usize) -> bool {
        self.game.auto_claim_buddy(seat)
    }

    fn choose(&mut self, seat: usize) -> Action {
        policy::ai(&mut self.game, seat)
    }

    fn index(action: Action) -> usize {
        action.encode()
    }

    fn legal(&mut self, seat: usize, index: usize) -> bool {
        self.game
            .legal_mask(seat)
            .get(index)
            .copied()
            .unwrap_or(false)
    }

    fn begin_buffs(&mut self) {
        self.game.observed_buffs.0 = Some(Vec::new());
    }

    fn finish_buffs(&mut self, emit: &mut dyn FnMut(tavern_core::RecruitBuff)) {
        use tavern_core::{BuffZone, RecruitBuff};
        use taverngym::observation::Zone;

        if let Some(entries) = self.game.observed_buffs.0.take() {
            for entry in entries {
                emit(RecruitBuff {
                    turn: entry.turn,
                    seat: entry.seat,
                    zone: match entry.zone {
                        Zone::Board => BuffZone::Board,
                        Zone::Hand => BuffZone::Hand,
                        Zone::Shop => BuffZone::Shop,
                    },
                    source: entry.source,
                    target: entry.target,
                    entity: entry.entity,
                    before: entry.before,
                    after: entry.after,
                });
            }
        }
    }

    fn play(&mut self, index: usize) -> Option<()> {
        self.game.apply_index(0, index).ok()?;
        Some(())
    }

    fn apply_bot(&mut self, seat: usize, action: Action) -> Option<()> {
        self.game.apply(seat, action).ok()?;
        Some(())
    }

    fn move_offer(&mut self, from: usize, to: usize) -> Option<()> {
        let g = &mut self.game;
        if !position::recruit(g).can_move(g.players[0].alive, g.is_over()) {
            return None;
        }
        lobby::move_offer(&mut g.players[0].shop, from, to)
    }

    fn grant(&mut self, id: u32) -> Option<()> {
        position::grant(&mut self.game, id)
    }

    fn reroll(&mut self, index: usize) -> Option<()> {
        Position::reroll(self, index)
    }

    fn end_index() -> usize {
        Action::EndTurn.encode()
    }

    fn prepare(&mut self, mode: Mode, record: bool) -> Self::Capture {
        let logging = self.game.cfg.record_log;
        if mode == Mode::Lobby {
            taverngym::COMBAT_NS.set(0);
            taverngym::FRAME_NS.set(0);
        }
        if record {
            self.game.cfg.record_log = true;
        }
        record.then_some(logging)
    }

    fn settle(&mut self, logging: &Self::Capture, advanced: bool, step: &mut Step) {
        let g = &mut self.game;
        // Refill only after real costs and their triggers have resolved.
        let p = &mut g.players[0];
        if let Some(gold) = practice::refill(p.practice_flags, advanced, p.hero.is_some()) {
            p.gold = gold;
        }
        step.combat_ns = taverngym::COMBAT_NS.get();
        step.frames_ns = taverngym::FRAME_NS.get();
        if let Some(previous) = logging {
            g.cfg.record_log = *previous;
        }
    }

    fn release_replay(&mut self, logging: Self::Capture) {
        if logging == Some(false) {
            for r in &mut self.game.last_combats {
                r.frames.clear();
            }
            self.game.log.clear();
        }
    }
}
