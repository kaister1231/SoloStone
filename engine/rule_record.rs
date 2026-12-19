// Private Rust tests only. Evaluate the old expression with its real Me and
// module constants. No parser, recipe expansion, or gameplay helpers here.
// One return value per expression keeps this limited to single-call hooks.
use super::{EntityId, Me};

pub struct Recorder {
    side: usize,
    source: EntityId,
    target: EntityId,
}

pub type Probe = fn(Recorder, Me, EntityId) -> Call;
pub type Call = (Option<&'static str>, String);

impl Recorder {
    pub fn gain_gold(self, side: usize, n: i32) -> Call {
        assert_eq!(side, self.side);
        (None, format!("now {n}"))
    }

    pub fn gold_next_turn(self, side: usize, n: i32) -> Call {
        assert_eq!(side, self.side);
        (None, format!("next {n}"))
    }

    pub fn add_max_gold(self, side: usize, n: i32) -> Call {
        assert_eq!(side, self.side);
        (None, format!("capacity {n}"))
    }

    pub fn buff(self, eid: EntityId, attack: i32, health: i32) -> Call {
        assert_eq!(eid, self.source);
        (None, format!("source {attack} {health}"))
    }
}

pub fn give_n(c: Recorder, side: usize, key: &'static str, count: usize) -> Call {
    assert_eq!(side, c.side);
    (Some(key), format!("hand {count}"))
}

pub fn summon_n(c: Recorder, me: Me, key: &'static str, count: usize, golden: bool) -> Call {
    assert_eq!((me.side, me.eid), (c.side, c.source));
    (Some(key), format!("board {count} {}", u8::from(golden)))
}

pub fn spell_buff(c: Recorder, me: Me, target: EntityId, attack: i32, health: i32) -> Call {
    assert_eq!((me.side, me.eid, target), (c.side, c.source, c.target));
    (None, format!("chosen {attack} {health}"))
}

pub fn gem_bonus(c: Recorder, side: usize, attack: i32, health: i32) -> Call {
    assert_eq!(side, c.side);
    (None, format!("gems {attack} {health}"))
}

// Only anonymous numeric aliases may leave this function. The binding is
// checked before replacing it, so a wrong real item cannot be hidden by a
// lucky alias assignment. Slot order follows the pinned module traversal.
pub fn capture(mut me: Me, target: EntityId) -> String {
    let probes: &[&[Probe]] = &[
        /*RECORDINGS*/
    ];
    assert_ne!(me.eid, target);
    assert_eq!(super::GROUPS.len(), probes.len());
    let mut aliases = std::collections::HashMap::new();
    let mut output = String::new();
    for (rows, group) in super::GROUPS.iter().zip(probes) {
        assert_eq!(rows.len(), group.len());
        for (&(input, item), probe) in rows.iter().zip(group.iter()) {
            let [normal, golden] = [false, true].map(|grade| {
                me.golden = grade;
                let c = Recorder {
                    side: me.side,
                    source: me.eid,
                    target,
                };
                let (old_item, recorded) = probe(c, me, target);
                assert!(old_item == item, "wrong private item binding");
                recorded
            });
            let alias = item.map_or(0, |key| {
                let next = aliases.len() + 1;
                *aliases.entry(key).or_insert(next)
            });
            output.push_str(&format!("{alias}|{input}|{normal}|{golden}\n"));
        }
    }
    output
}
