//! Deterministic parts of the lobby. The provider deals the rows and owns
//! the offers. Neither operation needs a catalog, a random draw or an action.
use crate::SHOP_STRIDE;

pub const DEALT: usize = 6;
pub const SHOWN: usize = 4;

/// One replacement per slot. Cloned with the position during a transaction.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Reserves<Id>([Option<Id>; SHOWN]);

impl<Id: Copy + Eq> Reserves<Id> {
    pub fn empty() -> Self {
        Self([None; SHOWN])
    }

    /// Keep the first four visible in every row. A tail from an earlier
    /// seat can collide with a visible choice at a later seat.
    pub fn deal(rows: &mut [&mut Vec<Id>]) -> Option<Self> {
        if rows.iter().any(|row| row.len() != DEALT) {
            return None;
        }
        let mut seen: Vec<_> = rows.iter().flat_map(|row| &row[..SHOWN]).copied().collect();
        let mut tails = rows.iter().flat_map(|row| &row[SHOWN..]).copied();
        let mut reserves = Self::empty();
        for slot in &mut reserves.0 {
            let next = tails.find(|id| !seen.contains(id))?;
            seen.push(next);
            *slot = Some(next);
        }
        // Do not expose a partial deal if any replacement was missing.
        for row in rows {
            row.truncate(SHOWN);
        }
        Some(reserves)
    }

    /// Rivals that already picked have no visible row. Recheck all remaining
    /// rows before consuming the replacement assigned to this slot.
    pub fn reroll<'a>(
        &mut self,
        index: usize,
        home: &mut [Id],
        mut rivals: impl Iterator<Item = &'a [Id]>,
    ) -> Option<()>
    where
        Id: 'a,
    {
        let slot = self.0.get_mut(index)?;
        let next = (*slot)?;
        if home.contains(&next) || rivals.any(|row| row.contains(&next)) {
            return None;
        }
        *home.get_mut(index)? = next;
        *slot = None;
        Some(())
    }
}

/// Stable remove/insert on complete offers, including any attached state.
/// The v1 command encodes a destination in one SHOP_STRIDE-wide row.
pub fn move_offer<T>(offers: &mut [T], from: usize, to: usize) -> Option<()> {
    if offers.len() > SHOP_STRIDE || from >= offers.len() || to >= offers.len() {
        return None;
    }
    if from < to {
        offers[from..=to].rotate_left(1);
    } else if from > to {
        offers[to..=from].rotate_right(1);
    }
    Some(())
}

#[cfg(test)]
#[path = "lobby_tests.rs"]
mod tests;
