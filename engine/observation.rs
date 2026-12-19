// Included only in the pinned, private QA provider. No serialization or global state.
use crate::engine::Ctx;

#[derive(Clone, Copy, Debug)]
pub enum Zone {
    Board,
    Hand,
    Shop,
}

#[derive(Debug)]
pub struct Write {
    pub turn: u32,
    pub seat: usize,
    pub zone: Zone,
    pub source: Option<u16>,
    pub target: u32,
    pub entity: u32,
    pub before: [i32; 3],
    pub after: [i32; 3],
}

#[derive(Default, Debug)]
pub struct Journal(pub Option<Vec<Write>>);

// The simulator also clones games to evaluate possible actions. These branches
// must neither see pending entries nor start collecting effects of their own.
impl Clone for Journal {
    fn clone(&self) -> Self {
        Self::default()
    }
}

impl Ctx<'_> {
    fn observed_zone(&self, id: u32) -> Option<(usize, Zone)> {
        if let Some((side, _)) = self.locate(id) {
            return Some((self.owner[side]?, Zone::Board));
        }
        for seat in self.owner.iter().copied().flatten() {
            let player = &self.g.players[seat];
            if player.hand.iter().any(|h| h.hid == id) {
                return Some((seat, Zone::Hand));
            }
            if player.shop.iter().any(|s| s.sid == id) {
                return Some((seat, Zone::Shop));
            }
        }
        None
    }

    pub(crate) fn observe_buff(&self, target: u32) -> Option<Write> {
        if self.combat || self.g.observed_buffs.0.is_none() {
            return None;
        }
        let (seat, zone) = self.observed_zone(target)?;
        let m = self.find_any(target)?;
        let before = [m.atk, m.hp, m.max_hp];
        Some(Write {
            turn: self.g.turn,
            seat,
            zone,
            source: self.src.map(|c| c.0),
            target,
            entity: m.eid,
            before,
            after: before,
        })
    }

    pub(crate) fn finish_buff(&mut self, mut entry: Write) {
        // Read back effective values after caps, before any listener runs.
        if let Some(m) = self.find_any(entry.target) {
            entry.after = [m.atk, m.hp, m.max_hp];
            if entry.before != entry.after
                && let Some(log) = &mut self.g.observed_buffs.0
            {
                log.push(entry);
            }
        }
    }
}
