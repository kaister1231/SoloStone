// Compiled into the private provider only. Keep the provider's own hooks,
// item bindings, caps, position logic, downstream triggers and observation.
use super::{Ctx, EntityId, Me, db, gem_bonus, give_n, spell_buff, summon_n};
use std::sync::OnceLock;
use tavern_core::rule::{Action, Gold, Rule};

pub(super) type Row = (&'static str, Option<&'static str>);
type Bound = Rule<&'static str>;

pub(super) fn table() -> &'static [Bound] {
    static TABLE: OnceLock<Vec<Bound>> = OnceLock::new();
    TABLE.get_or_init(|| {
        let groups: &[&[Row]] = &[
            /*ROWS*/
        ];
        groups
            .iter()
            .flat_map(|group| group.iter().copied())
            .enumerate()
            .map(|(slot, (row, key))| {
                if let Some(key) = key {
                    assert!(db().find(key).is_some(), "missing item for rule {slot}");
                }
                Rule::parse_v1(row, key).unwrap_or_else(|e| panic!("invalid rule {slot}: {e:?}"))
            })
            .collect()
    })
}

pub(super) fn fire(c: &mut Ctx, me: Me, target: EntityId, slot: usize) {
    match table()[slot].resolve(me.golden) {
        Action::Gold(Gold::Now, n) => c.gain_gold(me.side, n.into()),
        Action::Gold(Gold::NextTurn, n) => c.gold_next_turn(me.side, n.into()),
        Action::Gold(Gold::Capacity, n) => c.add_max_gold(me.side, n.into()),
        Action::Give { item, count } => give_n(c, me.side, item, count.into()),
        Action::Summon {
            item,
            count,
            golden,
        } => summon_n(c, me, item, count.into(), golden),
        Action::BuffSelf { attack, health } => c.buff(me.eid, attack.into(), health.into()),
        Action::BuffTarget { attack, health } => {
            spell_buff(c, me, target, attack.into(), health.into())
        }
        Action::GemBonus { attack, health } => gem_bonus(c, me.side, attack.into(), health.into()),
    }
}

pub(super) fn shown(
    c: &Ctx,
    sh: &crate::script::Shown,
    slot: usize,
    attack_only: bool,
) -> Vec<i32> {
    let Action::BuffTarget { attack, health } = table()[slot].resolve(sh.golden) else {
        unreachable!("preview linked to a non-target rule");
    };
    if attack_only {
        vec![c.spell_extra(sh.side).0.saturating_add(attack.into())]
    } else {
        super::shown_spell_stats(c, sh, attack.into(), health.into())
    }
}

#[cfg(feature = "rule-checks")]
pub fn previews() -> Vec<(&'static str, crate::script::FxShown)> {
    use super::shown_spell_stats;
    vec![
        /*PREVIEWS*/
    ]
}

// Only the Rust test build retains the old expressions. The probe invokes the
// same replacement at the same slot, without calling the text converter again.
#[cfg(feature = "rule-checks")]
pub fn probes() -> Vec<(crate::script::FxT, crate::script::FxT)> {
    let groups: &[&[(crate::script::FxT, crate::script::FxT)]] = &[
        /*PROBES*/
    ];
    let result: Vec<_> = groups
        .iter()
        .flat_map(|group| group.iter().copied())
        .collect();
    assert_eq!(table().len(), result.len());
    result
}
