//! Read-only queries never dispatch a command. A v1 Read may advance a turn.
use crate::{Rules, Session};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Target {
    Board(usize),
    Shop(usize),
    Hand(usize),
}

pub trait TargetQuery: Rules {
    /// Only the top prompt can supply targets. Read the action mask once.
    fn target_prompt(&self) -> Option<(&[u32], Vec<bool>)>;
    fn choice_index(ordinal: usize) -> usize;
    fn board_ids(&self) -> impl Iterator<Item = u32>;
    fn shop_ids(&self) -> impl Iterator<Item = (u32, Option<u32>)>;
    fn hand_ids(&self) -> impl Iterator<Item = u32>;
}

fn locate(state: &impl TargetQuery, id: u32) -> Option<Target> {
    if let Some(index) = state.board_ids().position(|key| key == id) {
        return Some(Target::Board(index));
    }
    // Check both identities per slot so the first matching offer wins.
    if let Some(index) = state
        .shop_ids()
        .position(|(slot, unit)| slot == id || unit == Some(id))
    {
        return Some(Target::Shop(index));
    }
    state.hand_ids().position(|key| key == id).map(Target::Hand)
}

impl<P: TargetQuery, R> Session<P, R> {
    /// Apply just the requested action to a private copy. No automatic seats,
    /// capture, settling or publication. A legal action may have zero targets.
    pub fn preview_targets(&self, action: usize) -> Option<Vec<(usize, u32)>> {
        let mut trial = self.current()?.clone();
        if !trial.legal(0, action) {
            return None;
        }
        trial.play(action)?;
        let Some((ids, mask)) = trial.target_prompt() else {
            return Some(Vec::new());
        };
        Some(
            ids.iter()
                .copied()
                .enumerate()
                .filter(|(i, _)| mask.get(P::choice_index(*i)).copied().unwrap_or(false))
                .collect(),
        )
    }

    /// Resolve against the committed layout, before the trial inserted or
    /// removed anything. A partial target list is not usable by the v1 caller.
    pub fn target_slots(&self, action: usize) -> Option<Vec<(usize, Target)>> {
        let current = self.current()?;
        let ids = self.preview_targets(action)?;
        let mut slots = Vec::with_capacity(ids.len());
        for (choice, id) in ids {
            let Some(target) = locate(current, id) else {
                return Some(Vec::new());
            };
            slots.push((choice, target));
        }
        Some(slots)
    }
}
