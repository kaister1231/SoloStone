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

// Play out the remaining bot seats on a copy after our placement is known.
// This must never overwrite the final visible combat or continue the live session.
pub fn placements(g: &Game) -> Vec<u8> {
    let mut sim = g.clone();
    sim.cfg.record_log = false;
    for _ in 0..24000 {
        if sim.is_over() || sim.stopped_reason.is_some() {
            break;
        }
        let Some(p) = (1..8).find(|&p| sim.needs_action(p)) else {
            break;
        };
        if !sim.auto_claim_buddy(p) {
            let a = ai(&mut sim, p);
            if sim.apply(p, a).is_err() {
                break;
            }
        }
    }
    sim.players
        .iter()
        .map(|p| {
            if sim.is_over() && p.alive && p.placement == 0 {
                1
            } else {
                p.placement
            }
        })
        .collect()
}
