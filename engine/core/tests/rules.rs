use tavern_core::rule::{Action::*, Error, Gold as Payment, Rule};

#[test]
fn quantities_and_token_grade_are_independent() {
    for (text, normal, golden, upgraded) in [
        ("summon 2/4 normal", 2, 4, false),
        ("summon 2 match", 2, 2, true),
        ("summon 1/3 match", 1, 3, true),
        ("summon 1 normal", 1, 1, false),
    ] {
        let rule = Rule::parse_v1(text, Some(7)).unwrap();
        assert_eq!(
            rule.resolve(false),
            Summon {
                item: 7,
                count: normal,
                golden: false
            }
        );
        assert_eq!(
            rule.resolve(true),
            Summon {
                item: 7,
                count: golden,
                golden: upgraded
            }
        );
    }
    let grant = Rule::parse_v1("give 2/3", Some(9)).unwrap();
    assert_eq!(grant.resolve(false), Give { item: 9, count: 2 });
    assert_eq!(grant.resolve(true), Give { item: 9, count: 3 });
}

#[test]
fn distinct_destinations_and_timings() {
    use Payment::*;
    for (row, base, upgraded) in [
        ("gold 2/5", Gold(Now, 2), Gold(Now, 5)),
        ("max_gold 4", Gold(Capacity, 4), Gold(Capacity, 4)),
        ("next_gold 3/6", Gold(NextTurn, 3), Gold(NextTurn, 6)),
        (
            "self 0 1/2",
            BuffSelf {
                attack: 0,
                health: 1,
            },
            BuffSelf {
                attack: 0,
                health: 2,
            },
        ),
        (
            "target 4 0",
            BuffTarget {
                attack: 4,
                health: 0,
            },
            BuffTarget {
                attack: 4,
                health: 0,
            },
        ),
        (
            "gem 1/3 2/4",
            GemBonus {
                attack: 1,
                health: 2,
            },
            GemBonus {
                attack: 3,
                health: 4,
            },
        ),
    ] {
        let rule = Rule::<u16>::parse_v1(row, None).unwrap();
        assert_eq!((rule.resolve(false), rule.resolve(true)), (base, upgraded));
    }
}

#[test]
fn invalid_rows_do_not_turn_into_zero_or_fallbacks() {
    use Error::*;
    for (text, item, expected) in [
        ("", None, Syntax),
        ("gain 1", None, Syntax),
        ("gold 2 3", None, Syntax),
        ("give 1", None, MissingItem),
        ("summon 2 match", None, MissingItem),
        ("next_gold 2", Some(1), UnexpectedItem),
        ("target 1 2", Some(1), UnexpectedItem),
        ("summon 2", Some(1), Syntax),
        ("summon 2 maybe", Some(1), SummonQuality),
        ("give 0/2", Some(1), Quantity),
        ("summon 1/0 normal", Some(1), Quantity),
        ("gold +1", None, Quantity),
        ("self 2 1/2/3", None, Quantity),
        ("gem -1 2", None, Quantity),
        ("max_gold 1/", None, Quantity),
        ("give 256", Some(1), Quantity),
        ("target 1 2 extra", None, Syntax),
    ] {
        assert_eq!(Rule::parse_v1(text, item), Err(expected), "{text}");
    }
}
