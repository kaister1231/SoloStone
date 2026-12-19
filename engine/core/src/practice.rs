//! Local practice settings. The provider owns the active pools, prices,
//! combat protection and any triggers fired by adding an item to the hand.
const SEVEN: u8 = 1;
const PROTECTION: u8 = 2;
const GRANT: u8 = 4;
const UNLIMITED: u8 = 8;

/// Validate before narrowing the ABI's u32. The legacy deal has no settings.
pub fn start_flags(four: bool, raw: u32) -> Option<u8> {
    let flags = u8::try_from(raw).ok()?;
    let unknown = flags & !(SEVEN | PROTECTION | GRANT | UNLIMITED);
    (unknown == 0 && (four || flags == 0)).then_some(flags)
}

pub fn tier_seven(flags: u8) -> bool {
    flags & SEVEN != 0
}

/// Only the settlement phase may replenish gold, after all actual costs.
pub fn refill(flags: u8, advanced: bool, hero_selected: bool) -> Option<i32> {
    (advanced && flags & UNLIMITED != 0 && hero_selected).then_some(99)
}

pub struct Recruit {
    pub needs_action: bool,
    pub hero_selected: bool,
    pub pending: bool,
}

impl Recruit {
    fn ready(&self) -> bool {
        self.needs_action && self.hero_selected && !self.pending
    }

    pub fn can_move(&self, alive: bool, over: bool) -> bool {
        self.ready() && alive && !over
    }

    pub fn can_grant(&self, flags: u8, id: u32, hand: usize, limit: usize) -> bool {
        self.ready() && flags & GRANT != 0 && id != 0 && hand < limit
    }
}

/// The visible catalog and the grant lookup share this exact sequence.
/// Use the seat's effective tier cap. Neither current tier nor stock filters it.
pub fn gallery<Id: Copy>(
    units: impl Iterator<Item = Id>,
    spells: impl Iterator<Item = Id>,
    seven: bool,
    describe: impl Fn(Id) -> (u32, u8),
) -> impl Iterator<Item = Id> {
    let max = if seven { 7 } else { 6 };
    units.chain(spells).filter(move |&id| {
        let (key, tier) = describe(id);
        key != 0 && (1..=max).contains(&tier)
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn settings_are_independent_and_validated_before_truncation() {
        for flags in 0u8..=255 {
            assert_eq!(
                start_flags(true, flags.into()),
                (flags < 16).then_some(flags)
            );
            assert_eq!(start_flags(false, flags.into()), (flags == 0).then_some(0));
        }
        for raw in [256, 257, 65536, u32::MAX] {
            assert_eq!(start_flags(true, raw), None);
        }
        let ready = Recruit {
            needs_action: true,
            hero_selected: true,
            pending: false,
        };
        for bits in 0..16 {
            assert_eq!(tier_seven(bits), bits & 1 != 0);
            assert_eq!(ready.can_grant(bits, 42, 0, 1), bits & 4 != 0);
            assert_eq!(refill(bits, true, true), (bits & 8 != 0).then_some(99));
            assert_eq!(refill(bits, false, true), None);
            assert_eq!(refill(bits, true, false), None);
        }
    }

    #[test]
    fn moves_and_grants_share_only_the_recruit_gate() {
        for needs_action in [true, false] {
            for hero_selected in [true, false] {
                for pending in [true, false] {
                    let seat = Recruit {
                        needs_action,
                        hero_selected,
                        pending,
                    };
                    let ready = needs_action && hero_selected && !pending;
                    assert_eq!(seat.can_move(true, false), ready);
                    assert!(!seat.can_move(false, false));
                    assert!(!seat.can_move(true, true));
                    assert_eq!(seat.can_grant(4, 42, 2, 3), ready);
                    assert!(!seat.can_grant(4, 0, 2, 3));
                    assert!(!seat.can_grant(4, 42, 3, 3));
                    assert!(!seat.can_grant(4, 42, 4, 3));
                }
            }
        }
    }

    #[test]
    fn gallery_keeps_slot_order_and_multiplicity_with_an_effective_cap() {
        let units = [(0, 4), (7, 1), (6, 7), (1, 6), (7, 1)];
        let spells = [(4, 8), (3, 7), (2, 0), (5, 2)];
        let visible = |seven| {
            gallery(units.into_iter(), spells.into_iter(), seven, |pair| pair)
                .map(|(id, _)| id)
                .collect::<Vec<_>>()
        };
        assert_eq!(visible(false), [7, 1, 7, 5]);
        assert_eq!(visible(true), [7, 6, 1, 7, 3, 5]);
    }
}
