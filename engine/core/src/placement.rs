//! Project the remaining rankings without advancing the live table. This
//! continues after the home seat is out, unlike the interactive driver.

const LIMIT: usize = 24_000;

/// The adapter disables recording on the supplied private state. A stopped
/// simulation can still supply partial rankings, including unknowns (zero).
pub trait Playout: Sized {
    type State: Clone;
    const SEATS: usize;

    fn unrecorded(state: Self::State) -> Self;
    fn is_over(&self) -> bool;
    fn stopped(&self) -> bool;
    fn ready(&self, seat: usize) -> bool;
    fn automatic(&mut self, seat: usize) -> bool;
    fn play_bot(&mut self, seat: usize) -> Option<()>;
    /// (alive, assigned rank) in the original seat order.
    fn standings(&self) -> impl Iterator<Item = (bool, u8)>;
}

pub fn project<P: Playout>(live: &P::State) -> Vec<u8> {
    let mut sim = P::unrecorded(live.clone());
    for _ in 0..LIMIT {
        if sim.is_over() || sim.stopped() {
            break;
        }
        let Some(seat) = (1..P::SEATS).find(|&s| sim.ready(s)) else {
            break;
        };
        if !sim.automatic(seat) && sim.play_bot(seat).is_none() {
            break;
        }
    }
    let finished = sim.is_over();
    sim.standings()
        .map(|(alive, rank)| {
            if finished && alive && rank == 0 {
                1
            } else {
                rank
            }
        })
        .collect()
}

#[cfg(test)]
#[path = "placement_tests.rs"]
mod tests;
