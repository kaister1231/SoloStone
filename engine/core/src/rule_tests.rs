use super::{Action, Gold, Rule};

// The legacy recorder never uses this projection. Keep timing, destination,
// item identity, number of copies and copy grade observable separately.
fn observed(action: Action<u16>) -> (Option<u16>, String) {
    match action {
        Action::Gold(Gold::Now, n) => (None, format!("now {n}")),
        Action::Gold(Gold::NextTurn, n) => (None, format!("next {n}")),
        Action::Gold(Gold::Capacity, n) => (None, format!("capacity {n}")),
        Action::Give { item, count } => (Some(item), format!("hand {count}")),
        Action::Summon {
            item,
            count,
            golden,
        } => (Some(item), format!("board {count} {}", u8::from(golden))),
        Action::BuffSelf { attack, health } => (None, format!("source {attack} {health}")),
        Action::BuffTarget { attack, health } => (None, format!("chosen {attack} {health}")),
        Action::GemBonus { attack, health } => (None, format!("gems {attack} {health}")),
    }
}

#[test]
fn frozen_0626_primitives() {
    let cases = include_str!("../tests/reference.rules");
    assert_eq!(cases.lines().count(), 126);
    for (slot, row) in cases.lines().enumerate() {
        let mut fields = row.split('|');
        let alias = fields.next().unwrap().parse::<u16>().unwrap();
        let key = (alias != 0).then_some(alias);
        let input = fields.next().unwrap();
        let rule = Rule::parse_v1(input, key).unwrap();
        for golden in [false, true] {
            let expected = fields.next().unwrap();
            let (item, actual) = observed(rule.resolve(golden));
            assert_eq!(item, key, "item at slot {slot}, golden {golden}");
            assert_eq!(actual, expected, "slot {slot}, golden {golden}, {input}");
        }
        assert!(fields.next().is_none(), "trailing fields at slot {slot}");
    }
}
