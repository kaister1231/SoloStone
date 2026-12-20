use tavern_core::rule::{Action::*, Error, Gold as Payment, Rule};

#[test]
fn combat_buff_rows_keep_grade_arithmetic_and_destinations() {
    use tavern_core::rule::{CombatBuff as Buff, RuleRace};

    for (golden, grade) in [(false, 1), (true, 2)] {
        let resolve = |text| Rule::<u16>::parse_v1(text, None).unwrap().resolve(golden);
        assert_eq!(
            resolve("combat_counter 7 2 elemental"),
            CombatBuff(Buff::FriendlyByCounter {
                grade,
                attack: 7,
                health: 2,
                other_race: Some(RuleRace::Elemental),
            })
        );
        assert_eq!(
            resolve("combat_neighbors add"),
            CombatBuff(Buff::Neighbors {
                multiplier: grade,
                saturating: false,
            })
        );
        assert_eq!(
            resolve("combat_neighbors saturating"),
            CombatBuff(Buff::Neighbors {
                multiplier: grade,
                saturating: true,
            })
        );
        assert_eq!(
            resolve("combat_edges 1/2"),
            CombatBuff(Buff::Edges { repeats: grade })
        );
        assert_eq!(
            resolve("combat_self both"),
            CombatBuff(Buff::SelfStats { multiplier: grade })
        );
    }
    for invalid in [
        "combat_self unknown",
        "combat_self both extra",
        "combat_edges 0/2",
        "combat_neighbors add extra",
        "combat_counter 2 3 unknown",
        "combat_counter 256 2 any",
    ] {
        assert!(Rule::<u16>::parse_v1(invalid, None).is_err());
    }
    assert_eq!(
        Rule::parse_v1("combat_counter 2 3 any", Some(7)),
        Err(Error::UnexpectedItem)
    );
}

#[test]
fn consume_rows_keep_count_grade_and_recipients_independent() {
    use tavern_core::rule::ConsumeEater;

    let rule = Rule::<u16>::parse_v1("consume 3 1/2 chosen", None).unwrap();
    for (golden, multiplier) in [(false, 1), (true, 2)] {
        assert_eq!(
            rule.resolve(golden),
            Consume {
                count: 3,
                multiplier,
                eater: ConsumeEater::Chosen
            },
        );
    }
    for invalid in [
        "consume 0 1 source",
        "consume 3 1/0 chosen",
        "consume 3 1 edges",
        "consume 1 1 invalid",
        "consume 1 1 source extra",
    ] {
        assert!(Rule::<u16>::parse_v1(invalid, None).is_err(), "{invalid}");
    }
    assert!(Rule::parse_v1("consume 1 1 source", Some(7)).is_err());
}

#[test]
fn spellcraft_rows_preserve_keyword_and_select_card_grade() {
    use tavern_core::rule::{ShopMode, ShopRace, SpellcraftKeyword};

    let shop = Rule::<u16>::parse_v1("shop_minion 1/2 elemental frozen", None).unwrap();
    assert!(!shop.uses_spell_card_form());
    for (golden, count) in [(false, 1), (true, 2)] {
        assert_eq!(
            shop.resolve(golden),
            ShopMinion {
                count,
                race: ShopRace::Elemental,
                mode: ShopMode::Frozen,
            }
        );
    }
    for bad in [
        "shop_minion 1 elemental",
        "shop_minion 0/2 elemental frozen",
        "shop_minion 1 unknown frozen",
        "shop_minion 1 elemental unknown",
        "shop_minion 1 elemental frozen extra",
        "other_tribe 1 3",
        "golden_played 1 1 capped",
    ] {
        assert!(Rule::<u16>::parse_v1(bad, None).is_err());
    }
    assert_eq!(
        Rule::parse_v1("shop_minion 1 any capped", Some(7)),
        Err(Error::UnexpectedItem)
    );
    assert_eq!(
        Rule::<u16>::parse_v1("other_tribe 1/2 3/6 dragon", None)
            .unwrap()
            .resolve(true),
        OtherTribe {
            attack: 2,
            health: 6,
            race: ShopRace::Dragon
        },
    );
    assert_eq!(
        Rule::<u16>::parse_v1("golden_played 4 4", None)
            .unwrap()
            .resolve(true),
        GoldenPlayed {
            attack: 4,
            health: 4
        },
    );
    for (tag, keyword) in [
        ("none", SpellcraftKeyword::None),
        ("taunt", SpellcraftKeyword::Taunt),
        ("stealth", SpellcraftKeyword::Stealth),
        ("shield", SpellcraftKeyword::Shield),
    ] {
        let rule = Rule::<u16>::parse_v1(&format!("spellcraft 2/4 5/10 {tag}"), None).unwrap();
        assert!(rule.uses_spell_card_form());
        assert_eq!(
            rule.resolve(false),
            Spellcraft {
                attack: 2,
                health: 5,
                keyword
            }
        );
        assert_eq!(
            rule.resolve(true),
            Spellcraft {
                attack: 4,
                health: 10,
                keyword
            }
        );
    }
    assert!(
        !Rule::<u16>::parse_v1("target 2/4 5/10", None)
            .unwrap()
            .uses_spell_card_form()
    );
    for invalid in [
        "spellcraft 1 2",
        "spellcraft 1 2 unknown",
        "spellcraft 1 2 none taunt",
        "spellcraft 2/999 2 taunt",
    ] {
        assert!(Rule::<u16>::parse_v1(invalid, None).is_err());
    }
    assert_eq!(
        Rule::parse_v1("spellcraft 1 2 taunt", Some(7)),
        Err(Error::UnexpectedItem)
    );
}

#[test]
fn hand_copy_and_lockbox_rows_validate_reference_and_grade() {
    for (row, normal, golden) in [
        (
            "last_tavern_spell 1/2",
            CopyLastTavernSpell(1),
            CopyLastTavernSpell(2),
        ),
        ("lockbox 2", Lockbox(2), Lockbox(2)),
        ("copy_hand source", CopyHandSource, CopyHandSource),
        (
            "copy_left_hand 2/1",
            CopyLeftHand { interval: 2 },
            CopyLeftHand { interval: 1 },
        ),
    ] {
        let rule = Rule::<u8>::parse_v1(row, None).unwrap();
        assert_eq!(rule.resolve(false), normal);
        assert_eq!(rule.resolve(true), golden);
        assert_eq!(
            Rule::<u8>::parse_v1(row, Some(1)),
            Err(Error::UnexpectedItem)
        );
    }
    for row in [
        "last_tavern_spell 0",
        "lockbox 1/0",
        "copy_hand target",
        "copy_left_hand 256",
    ] {
        assert!(Rule::<u8>::parse_v1(row, None).is_err(), "{row}");
    }
}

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
    let timed = Rule::parse_v1("tick_give 2/3 1/4", Some(8)).unwrap();
    assert_eq!(
        timed.resolve(false),
        TickGive {
            every: 2,
            count: 1,
            item: 8
        }
    );
    assert_eq!(
        timed.resolve(true),
        TickGive {
            every: 3,
            count: 4,
            item: 8
        }
    );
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
fn player_stacks_and_counter_resets_preserve_grade() {
    for (row, normal, golden) in [
        ("effect 1/3", PlayerEffect(1), PlayerEffect(3)),
        ("effect 2", PlayerEffect(2), PlayerEffect(2)),
        ("data 0", SetData(0), SetData(0)),
        ("data 255/0", SetData(255), SetData(0)),
        ("data 0/7", SetData(0), SetData(7)),
        (
            "board_counter_add 1/2",
            AddBoardCounter(1),
            AddBoardCounter(2),
        ),
        ("any_counter_add 2/4", AddAnyCounter(2), AddAnyCounter(4)),
        ("counter 0", SetCounter(0), SetCounter(0)),
        ("create source_id", CounterFromId, CounterFromId),
        ("create all_tribes", AllTribes, AllTribes),
        (
            "create golden_without_reward",
            GoldenWithoutReward,
            GoldenWithoutReward,
        ),
        (
            "create shield_hits 3/4",
            InitialShieldHits(3),
            InitialShieldHits(4),
        ),
        (
            "create attack_shield 6 1",
            AttackShield {
                attack: 6,
                counter: 1,
            },
            AttackShield {
                attack: 6,
                counter: 1,
            },
        ),
        ("counter 7/0", SetCounter(7), SetCounter(0)),
        ("discount 3", UpgradeDiscount(3), UpgradeDiscount(3)),
        ("refresh 1/4", FreeRefresh(1), FreeRefresh(4)),
        ("turn 2/3", TurnData(2), TurnData(3)),
        (
            "fodder 1/2 3/5",
            Fodder {
                count: 1,
                refreshes: 3,
            },
            Fodder {
                count: 2,
                refreshes: 5,
            },
        ),
    ] {
        let rule = Rule::<u16>::parse_v1(row, None).unwrap();
        assert_eq!((rule.resolve(false), rule.resolve(true)), (normal, golden));
    }
}

#[test]
fn stat_pairs_preserve_the_destination_and_grade() {
    macro_rules! pair {
        ($op:literal, $kind:ident) => {
            (
                $op,
                $kind {
                    attack: 0,
                    health: 1,
                },
                $kind {
                    attack: 4,
                    health: 0,
                },
            )
        };
    }
    for (op, normal, golden) in [
        pair!("spell_bonus", SpellBonus),
        pair!("tavern_bonus", TavernBonus),
        pair!("target_taunt", TauntTarget),
        pair!("all", BuffAll),
        pair!("left", BuffLeft),
        pair!("right", BuffRight),
        pair!("direct", DirectBuff),
        pair!("perm", BuffPermanent),
    ] {
        let text = format!("{op} 0/4 1/0");
        let rule = Rule::<u16>::parse_v1(&text, None).unwrap();
        assert_eq!((rule.resolve(false), rule.resolve(true)), (normal, golden));
        assert_eq!(Rule::parse_v1(&text, Some(9)), Err(Error::UnexpectedItem));
        assert_eq!(
            Rule::<u16>::parse_v1(&format!("{text} 1"), None),
            Err(Error::Syntax)
        );
    }
}

#[test]
fn linked_grants_and_taunt_summons_require_exact_arguments() {
    use tavern_core::rule::Action;
    for (text, expected) in [
        ("linked reward", Action::LinkedReward),
        (
            "linked temporary",
            Action::LinkedSpell {
                recruit_only: false,
            },
        ),
        ("linked recruit", Action::LinkedSpell { recruit_only: true }),
    ] {
        let rule = Rule::<u16>::parse_v1(text, None).unwrap();
        assert_eq!(rule.resolve(false), expected);
        assert_eq!(rule.resolve(true), expected);
        assert_eq!(Rule::parse_v1(text, Some(2u16)), Err(Error::UnexpectedItem));
    }
    for bad in [
        "linked",
        "linked cost",
        "linked reward 1",
        "target_taunt 1",
        "target_taunt 1 256",
    ] {
        assert!(Rule::<u16>::parse_v1(bad, None).is_err());
    }
    let rule = Rule::parse_v1("summon_taunt 1/2", Some(9u16)).unwrap();
    for (gold, count) in [(false, 1), (true, 2)] {
        assert_eq!(rule.resolve(gold), Action::SummonTaunt { item: 9, count });
    }
    assert_eq!(
        Rule::<u16>::parse_v1("summon_taunt 1", None),
        Err(Error::MissingItem)
    );
    for bad in ["summon_taunt 0", "summon_taunt 1/0", "summon_taunt 1 extra"] {
        assert!(Rule::parse_v1(bad, Some(9u16)).is_err());
    }
}

#[test]
fn tavern_bonus_rejects_malformed_and_out_of_range_stats() {
    for args in ["256 1", "1 0/256", "-1 0", "1/ 0"] {
        assert_eq!(
            Rule::<u16>::parse_v1(&format!("tavern_bonus {args}"), None),
            Err(Error::Quantity)
        );
    }
}

#[test]
fn card_data_rows_require_fixed_positive_arithmetic_operands() {
    for (row, action) in [
        ("card_data_flip 3", FlipCardData(3)),
        (
            "card_data_scale 4 5",
            ScaleCardData {
                floor: 4,
                multiplier: 5,
            },
        ),
    ] {
        let parsed = Rule::<u16>::parse_v1(row, None).unwrap();
        assert_eq!(parsed.resolve(false), action);
        assert_eq!(parsed.resolve(true), action);
        assert!(Rule::<u16>::parse_v1(row, Some(1)).is_err());
    }
    for row in [
        "card_data_flip 0",
        "card_data_flip 3 4",
        "card_data_flip 1/2",
        "card_data_scale 0 5",
        "card_data_scale 5 0",
        "card_data_scale 5 256",
        "card_data_scale 5/6 2",
        "card_data_scale 5 1/2",
        "card_data_scale 5",
    ] {
        assert!(Rule::<u16>::parse_v1(row, None).is_err(), "accepted {row}");
    }
}

#[test]
fn area_spell_repetitions_and_sampling_are_independent_of_stats() {
    for (op, normal, golden) in [
        (
            "spell_all",
            SpellAll {
                times: 2,
                attack: 0,
                health: 4,
            },
            SpellAll {
                times: 3,
                attack: 5,
                health: 1,
            },
        ),
        (
            "spell_random",
            SpellRandom {
                count: 2,
                attack: 0,
                health: 4,
            },
            SpellRandom {
                count: 3,
                attack: 5,
                health: 1,
            },
        ),
    ] {
        let text = format!("{op} 2/3 0/5 4/1");
        let rule = Rule::<u16>::parse_v1(&text, None).unwrap();
        assert_eq!((rule.resolve(false), rule.resolve(true)), (normal, golden));
        assert_eq!(Rule::parse_v1(&text, Some(9)), Err(Error::UnexpectedItem));
        for (args, expected) in [
            ("2", Error::Syntax),
            ("2 1", Error::Syntax),
            ("2 1 3 4", Error::Syntax),
            ("0 2 3", Error::Quantity),
            ("2/0 1 1", Error::Quantity),
            ("3 2/ 1", Error::Quantity),
            ("3 1 256", Error::Quantity),
        ] {
            assert_eq!(
                Rule::<u16>::parse_v1(&format!("{op} {args}"), None),
                Err(expected)
            );
        }
    }
}

#[test]
fn single_grants_and_shields_do_not_scale() {
    for (op, key, action) in [
        ("shield_self", None, ShieldSelf),
        ("shield_target", None, ShieldTarget),
        ("start", Some(7), StartWith { item: 7 }),
        ("recurring", Some(8), GiveAndStack { item: 8 }),
    ] {
        let row = format!("{op} 1");
        let rule = Rule::parse_v1(&row, key).unwrap();
        assert_eq!((rule.resolve(false), rule.resolve(true)), (action, action));
        for invalid in ["0", "2", "01", "1/1", "1/2"] {
            assert_eq!(
                Rule::parse_v1(&format!("{op} {invalid}"), key),
                Err(Error::Quantity)
            );
        }
        assert_eq!(Rule::parse_v1(&format!("{row} 2"), key), Err(Error::Syntax));
        if key.is_some() {
            assert_eq!(Rule::<u16>::parse_v1(&row, None), Err(Error::MissingItem));
        } else {
            assert_eq!(Rule::parse_v1(&row, Some(9)), Err(Error::UnexpectedItem));
        }
    }
}

#[test]
fn ordered_target_steps_keep_their_source_order_and_reject_invalid_operands() {
    use tavern_core::rule::{Action, TargetStep};

    let rule =
        Rule::<u32>::parse_v1("target_sequence windfury divine_shield buff_15_15", None).unwrap();
    for golden in [false, true] {
        assert_eq!(
            rule.resolve(golden),
            Action::TargetSequence {
                steps: [TargetStep::Windfury, TargetStep::DivineShield],
                last: Some(TargetStep::Buff {
                    attack: 15,
                    health: 15
                }),
            }
        );
    }
    let tier = Rule::<u32>::parse_v1("tier_craft both", None).unwrap();
    assert_eq!(tier.resolve(false), Action::TierSpellcraft);
    assert!(tier.uses_spell_card_form());
    for invalid in [
        "tier_craft attack",
        "target_sequence taunt",
        "target_sequence shield taunt",
        "target_sequence buff_256_0 taunt",
        "target_sequence buff_+1_0 taunt",
        "target_sequence buff_5/10_0 taunt",
        "target_sequence reborn taunt windfury divine_shield",
    ] {
        assert!(Rule::<u32>::parse_v1(invalid, None).is_err(), "{invalid}");
    }
}

#[test]
fn random_draws_are_distinct_from_ordered_and_temporary_grants() {
    let pool = &[9, 2, 9];
    let draw = Rule::parse_v1("random 1/4", Some(pool)).unwrap();
    let fixed = Rule::parse_v1("random 2", Some(pool)).unwrap();
    let bundle = Rule::parse_v1("bundle 3", Some(pool)).unwrap();
    let temporary = Rule::parse_v1("temporary 1", Some(9)).unwrap();
    for (golden, count) in [(false, 1), (true, 4)] {
        assert_eq!(draw.resolve(golden), RandomGive { pool, count });
        assert_eq!(fixed.resolve(golden), RandomGive { pool, count: 2 });
        assert_eq!(
            bundle.resolve(golden),
            GiveSet {
                items: pool,
                count: 3
            }
        );
        assert_eq!(temporary.resolve(golden), Temporary { item: 9 });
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
        ("effect 0/1", None, Quantity),
        ("effect 1/0", None, Quantity),
        ("effect 2", Some(1), UnexpectedItem),
        ("data 0", Some(1), UnexpectedItem),
        ("data -1", None, Quantity),
        ("data 0/256", None, Quantity),
        ("data 0//3", None, Quantity),
        ("counter 0", Some(1), UnexpectedItem),
        ("create all_tribes", Some(1), UnexpectedItem),
        ("create source_id 1", None, Syntax),
        ("create arbitrary", None, Syntax),
        ("tick_give 2 1", None, MissingItem),
        ("tick_give 0 1", Some(1), Quantity),
        ("tick_give 2 1/0", Some(1), Quantity),
        ("any_counter_add 1", Some(1), UnexpectedItem),
        ("board_counter_add 0", None, Quantity),
        ("counter -1", None, Quantity),
        ("counter 1/256", None, Quantity),
        ("discount 3", Some(1), UnexpectedItem),
        ("discount 0", None, Quantity),
        ("refresh 2", Some(1), UnexpectedItem),
        ("refresh 0", None, Quantity),
        ("refresh 1/0", None, Quantity),
        ("turn 0/1", None, Quantity),
        ("turn 1", Some(1), UnexpectedItem),
        ("fodder 2", None, Syntax),
        ("fodder 2 3 4", None, Syntax),
        ("fodder 1 1", Some(1), UnexpectedItem),
        ("fodder 0 1", None, Quantity),
        ("fodder 1 2/0", None, Quantity),
        ("summon 2 match 1", Some(1), Syntax),
        ("random 2", None, MissingItem),
        ("random 0", Some(1), Quantity),
        ("random 2/0", Some(1), Quantity),
        ("random 1/2/3", Some(1), Quantity),
        ("bundle 1", None, MissingItem),
        ("bundle 0", Some(1), Quantity),
        ("bundle 2/2", Some(1), Quantity),
        ("bundle 1/2", Some(1), Quantity),
        ("bundle 256", Some(1), Quantity),
        ("bundle 2 extra", Some(1), Syntax),
        ("temporary 1", None, MissingItem),
        ("temporary 1/1", Some(1), Quantity),
        ("temporary 2", Some(1), Quantity),
        ("temporary 0", Some(1), Quantity),
        ("temporary 01", Some(1), Quantity),
        ("temporary 1 extra", Some(1), Syntax),
    ] {
        assert_eq!(Rule::parse_v1(text, item), Err(expected), "{text}");
    }
}

#[test]
fn discover_filters_slots_and_counts_remain_distinct() {
    for (row, normal, golden) in [
        (
            "discover_minion 2/3 6 tribal",
            DiscoverMinion {
                count: 2,
                tier: 6,
                tribal: true,
            },
            DiscoverMinion {
                count: 3,
                tier: 6,
                tribal: true,
            },
        ),
        (
            "discover_minion 3 1 any",
            DiscoverMinion {
                count: 3,
                tier: 1,
                tribal: false,
            },
            DiscoverMinion {
                count: 3,
                tier: 1,
                tribal: false,
            },
        ),
        ("discover_seven 1/2", DiscoverSeven(1), DiscoverSeven(2)),
        (
            "discover_timewarp minor",
            DiscoverTimewarp { major: false },
            DiscoverTimewarp { major: false },
        ),
        (
            "discover_timewarp major",
            DiscoverTimewarp { major: true },
            DiscoverTimewarp { major: true },
        ),
        ("discover_spells 1/2", DiscoverSpells(1), DiscoverSpells(2)),
        ("quest_options 2/3", OfferQuests(2), OfferQuests(3)),
        (
            "power_options 2/3 0",
            OfferPowers { count: 2, slot: 0 },
            OfferPowers { count: 3, slot: 0 },
        ),
    ] {
        let rule = Rule::<u8>::parse_v1(row, None).unwrap();
        assert_eq!((rule.resolve(false), rule.resolve(true)), (normal, golden));
        assert_eq!(Rule::parse_v1(row, Some(1)), Err(Error::UnexpectedItem));
    }
    for row in [
        "discover_minion 3 8 any",
        "discover_minion 3 1 both",
        "discover_seven 0",
        "power_options 3 2",
        "quest_options 2 0",
        "discover_spells 0/1",
        "discover_timewarp 4",
        "discover_timewarp minor major",
    ] {
        assert!(Rule::<u8>::parse_v1(row, None).is_err());
    }
}
#[test]
fn conditional_spellcraft_parses_independent_grades_and_validates_constraints() {
    use tavern_core::rule::{Action, Error, RaceKeyword, Rule, RuleRace};
    let rule = Rule::<u16>::parse_v1("craft_race 2/4 3/6 beast windfury", None).unwrap();
    assert!(rule.uses_spell_card_form());
    for (golden, attack, health) in [(false, 2, 3), (true, 4, 6)] {
        assert_eq!(
            rule.resolve(golden),
            Action::RaceSpellcraft {
                attack,
                health,
                race: RuleRace::Beast,
                keyword: RaceKeyword::Windfury,
            }
        );
    }
    for invalid in [
        "craft_race 2 3 beast",
        "craft_race 2 3 all reborn",
        "craft_race 2 3 naga none",
        "craft_race 2 3 naga reborn extra",
        "spellcraft 2 3 none reborn",
    ] {
        assert_eq!(Rule::<u16>::parse_v1(invalid, None), Err(Error::Syntax));
    }
    assert_eq!(
        Rule::parse_v1("craft_race 2 3 naga reborn", Some(1)),
        Err(Error::UnexpectedItem),
    );
}

#[test]
fn catalog_draws_validate_count_tier_and_race() {
    use tavern_core::rule::{DrawTier, RuleRace};

    let rule = Rule::<u8>::parse_v1("draw_minion 1/2 up_to_own demon", None).unwrap();
    assert_eq!(
        rule.resolve(true),
        DrawMinion {
            count: 2,
            tier: DrawTier::UpToOwn,
            race: Some(RuleRace::Demon),
        }
    );
    for (input, expected) in [
        (
            "draw_minion 1 6 any",
            DrawMinion {
                count: 1,
                tier: DrawTier::Exact(6),
                race: None,
            },
        ),
        (
            "draw_minion 3 own any",
            DrawMinion {
                count: 3,
                tier: DrawTier::Own,
                race: None,
            },
        ),
        ("draw_choose_one 2", DrawChooseOne(2)),
    ] {
        assert_eq!(
            Rule::<u8>::parse_v1(input, None).unwrap().resolve(false),
            expected
        );
        assert_eq!(
            Rule::<u8>::parse_v1(input, Some(1)),
            Err(Error::UnexpectedItem)
        );
    }
    for input in [
        "draw_minion 0 own any",
        "draw_minion 1 8 any",
        "draw_minion 1 own unknown",
        "draw_minion 1 own",
        "draw_minion 1 own any trailing",
        "draw_choose_one 0",
    ] {
        assert!(Rule::<u8>::parse_v1(input, None).is_err(), "{input}");
    }
}

#[test]
fn power_rows_keep_operations_and_bindings_distinct() {
    for (row, item, action) in [
        ("power_counter_add 1", None, AddPowerCounter(1)),
        ("power_counter_set 0", None, SetPowerCounter(0)),
        ("power_counter_target target", None, PowerCounterFromTarget),
        ("power_memory_clear memory", None, ClearPowerMemory),
        ("next_power source_slot", Some(17), NextPower(17)),
    ] {
        let rule = Rule::parse_v1(row, item).unwrap();
        assert_eq!(rule.resolve(false), action);
        assert_eq!(rule.resolve(true), action);
    }
    for row in [
        "power_counter_add 0",
        "power_counter_set 256",
        "power_counter_target source",
        "power_memory_clear values",
        "next_power first_slot",
    ] {
        assert!(Rule::<u16>::parse_v1(row, None).is_err());
    }
    assert_eq!(
        Rule::<u16>::parse_v1("next_power source_slot", None),
        Err(Error::MissingItem)
    );
    assert_eq!(
        Rule::parse_v1("power_counter_set 0", Some(17)),
        Err(Error::UnexpectedItem)
    );
}
#[test]
fn player_stats_preserve_phase_amounts_and_require_summon_bindings() {
    use tavern_core::rule::Action;

    let rule = Rule::<u16>::parse_v1("undead_attack 4/8 2/4", None).unwrap();
    assert_eq!(
        rule.resolve(false),
        Action::UndeadAttack {
            attack: 4,
            combat: 2,
            saturating: true,
        }
    );
    assert_eq!(
        rule.resolve(true),
        Action::UndeadAttack {
            attack: 8,
            combat: 4,
            saturating: true,
        }
    );
    let plain = Rule::<u16>::parse_v1("undead_attack 1/2 plain", None).unwrap();
    assert_eq!(
        plain.resolve(true),
        Action::UndeadAttack {
            attack: 2,
            combat: 2,
            saturating: false,
        }
    );
    let summoning = Rule::parse_v1("beetle_bonus 2/4 3/6 1/2", Some(9)).unwrap();
    assert_eq!(
        summoning.resolve(true),
        Action::BeetleBonus {
            attack: 4,
            health: 6,
            summon: Some((9, 2)),
        }
    );
    assert_eq!(
        Rule::<u16>::parse_v1("beetle_bonus 2 3 1", None),
        Err(Error::MissingItem)
    );
    assert_eq!(
        Rule::parse_v1("beetle_bonus 2 3", Some(9)),
        Err(Error::UnexpectedItem)
    );
}
#[test]
fn targeted_edits_keep_spell_bonuses_grade_and_destinations_distinct() {
    use tavern_core::rule::Action;

    let spell = Rule::<u32>::parse_v1("set_spell_stats 20 20", None).unwrap();
    let activation = Rule::<u32>::parse_v1("set_target_stats 50/100", None).unwrap();
    for golden in [false, true] {
        assert_eq!(
            spell.resolve(golden),
            Action::SetTargetStats {
                attack: 20,
                health: 20,
                spell_bonus: true
            },
        );
        let value = if golden { 100 } else { 50 };
        assert_eq!(
            activation.resolve(golden),
            Action::SetTargetStats {
                attack: value,
                health: value,
                spell_bonus: false
            },
        );
        for (row, action) in [
            (
                "toggle_taunt 1 2",
                Action::ToggleTaunt {
                    attack: 1,
                    health: 2,
                },
            ),
            ("golden_target board", Action::GoldenTarget),
            ("trigger_deathrattle target", Action::TriggerDeathrattle),
        ] {
            assert_eq!(
                Rule::<u32>::parse_v1(row, None).unwrap().resolve(golden),
                action
            );
        }
    }
    for row in [
        "set_spell_stats 20/40 20",
        "set_target_stats 50 100",
        "toggle_taunt 1 256",
        "golden_target shop",
        "trigger_deathrattle source",
    ] {
        assert!(Rule::<u32>::parse_v1(row, None).is_err(), "{row}");
    }
}

mod flow_rows {
    use std::ops::ControlFlow;

    use tavern_core::rule::{Action, Block, Error, Operation, Program, Rule};

    fn flow(row: &str, golden: bool) -> Program {
        let rule = Rule::<u16>::parse_v1(row, None).unwrap();
        let Action::Flow(plan) = rule.resolve(golden) else {
            panic!("expected flow action for {row}");
        };
        plan
    }

    #[test]
    fn configured_amount_uses_the_observed_count_and_offset() {
        for golden in [false, true] {
            let plan = flow("flow 0 read2_read1_call 6_1", golden);
            assert_eq!(plan.scale_value(0, 1, -1), 0);
            assert_eq!(plan.scale_value(0, 1, 0), 6);
            assert_eq!(plan.scale_value(0, 1, 3), 24);
        }
    }

    #[test]
    fn scheduled_values_select_the_configured_field_and_saturate_biases() {
        let plan = flow("flow 0 read3_read2_read1_buff 0_1", false);
        assert_eq!(plan.payload_value(0, [7, 3]), 7);
        assert_eq!(plan.payload_value(1, [7, 3]), 3);
        assert_eq!(plan.add_payload_value(1, [7, i32::MAX - 1], 9), i32::MAX);
        assert_eq!(plan.add_payload_value(0, [i32::MIN + 1, 3], -9), i32::MIN);
    }

    #[test]
    fn refill_rechecks_live_capacity_and_stops_on_failure() {
        let plan = flow("flow 0 whileok1_call", false);
        let mut state = (0, 0);
        plan.start(0).next().unwrap().while_success(
            &mut state,
            |(slots, _)| *slots < 3,
            |(slots, draws), step| {
                assert_eq!(step.operation(), Operation::Effect);
                *draws += 1;
                if *draws == 2 {
                    return false;
                }
                *slots += 1;
                true
            },
        );
        assert_eq!(state, (1, 2));
        assert!(Rule::<u16>::parse_v1("flow 0 whileok2_if1_call", None).is_err());
    }

    #[test]
    fn staged_pair_clamps_instead_of_wrapping_or_doubling() {
        let plan = flow("flow 0 read1_buff 1_2_3_4_5_6", true);
        assert_eq!(plan.staged_pair(i32::MIN), (1, 2));
        assert_eq!(plan.staged_pair(1), (3, 4));
        assert_eq!(plan.staged_pair(i32::MAX), (5, 6));
    }


    fn ports(block: Block<'_>) -> Vec<(u8, Operation)> {
        block
            .map(|instruction| (instruction.port(), instruction.operation()))
            .collect()
    }

    #[test]
    fn event_gate_and_nested_branches_keep_siblings_in_order() {
        use Operation::{Buff, Grant, State, Unless, When};

        let plan = flow("flow 9 if3_unless1_buff_give_set", false);
        for other_event in [0, 8, 10, u8::MAX] {
            assert!(plan.start(other_event).next().is_none());
        }

        let mut root = plan.start(9);
        let when = root.next().unwrap();
        assert_eq!((when.port(), when.operation()), (0, When));
        assert!(when.branch(false).next().is_none());
        assert_eq!(ports(root), [(4, State)]);

        let mut taken = when.branch(true);
        let unless = taken.next().unwrap();
        assert_eq!((unless.port(), unless.operation()), (1, Unless));
        assert!(unless.branch(true).next().is_none());
        assert_eq!(ports(unless.branch(false)), [(2, Buff)]);
        assert_eq!(ports(taken), [(3, Grant)]);

        let ungated = flow("flow 0 call_give", false);
        for event in [0, 9, u8::MAX] {
            assert_eq!(
                ports(ungated.start(event)),
                [(0, Operation::Effect), (1, Grant)]
            );
        }
    }

    #[test]
    fn grades_select_values_and_repetitions_independently() {
        use Operation::{Buff, Grant, State, Summon};

        for (golden, grade, values, expected) in [
            (false, 1, [0, 7, 255], vec![1, 2, 4, 6, 6]),
            (true, 2, [255, 7, 0], vec![1, 2, 1, 2, 4, 6, 6]),
        ] {
            let plan = flow(
                "flow 0 grade2_buff_give_once1_summon_twice1_set 0/255_7_255/0",
                golden,
            );
            assert_eq!(plan.golden(), golden);
            assert_eq!(plan.grade(), grade);
            assert_eq!([plan.value(0), plan.value(1), plan.value(2)], values);

            let mut root = plan.start(0);
            let by_grade = root.next().unwrap();
            let once = root.next().unwrap();
            let twice = root.next().unwrap();
            assert!(root.next().is_none());
            assert_eq!(ports(by_grade.body()), [(1, Buff), (2, Grant)]);
            assert_eq!(ports(once.body()), [(4, Summon)]);
            assert_eq!(ports(twice.body()), [(6, State)]);

            let sequence: Vec<_> = by_grade
                .repeat()
                .chain(once.repeat())
                .chain(twice.repeat())
                .flatten()
                .map(|instruction| instruction.port())
                .collect();
            assert_eq!(sequence, expected);

            let grade_only = flow("flow 0 grade1_call", golden);
            let repeat = grade_only.start(0).next().unwrap();
            assert_eq!(
                repeat.repeat().map(ports).collect::<Vec<_>>(),
                vec![vec![(1, Operation::Effect)]; grade as usize]
            );
        }
    }

    #[test]
    fn bindings_and_target_iteration_keep_their_own_scope() {
        use Operation::{Buff, Each, Effect, Grant, Read, Require, State, With};

        let plan = flow(
            "flow 0 with1_call_require4_read3_each2_buff_give_set",
            false,
        );
        let mut root = plan.start(0);
        let with = root.next().unwrap();
        let require = root.next().unwrap();
        assert_eq!((with.port(), with.operation()), (0, With));
        assert!(!with.required());
        assert_eq!(ports(with.body()), [(1, Effect)]);
        assert_eq!((require.port(), require.operation()), (2, Require));
        assert!(require.required());
        assert_eq!(ports(root), [(7, State)]);

        let read = require.body().next().unwrap();
        let each = read.body().next().unwrap();
        assert_eq!((read.port(), read.operation()), (3, Read));
        assert_eq!((each.port(), each.operation()), (4, Each));
        assert!(each.each([] as [u8; 0]).next().is_none());
        assert_eq!(
            each.each([11, 4, 11])
                .map(|(target, body)| (target, ports(body)))
                .collect::<Vec<_>>(),
            [
                (11, vec![(5, Buff), (6, Grant)]),
                (4, vec![(5, Buff), (6, Grant)]),
                (11, vec![(5, Buff), (6, Grant)]),
            ]
        );
    }

    #[test]
    fn required_binding_and_nested_stop_allow_callback_exit() {
        use Operation::{Buff, Grant, Read, Require, Stop, When};

        // A provider supplies the binding, predicate, effect and callback exit.
        fn record(
            block: Block<'_>,
            bound: bool,
            halt: bool,
            trace: &mut Vec<(u8, Operation)>,
        ) -> ControlFlow<()> {
            for instruction in block {
                match instruction.operation() {
                    Require if instruction.required() && !bound => return ControlFlow::Break(()),
                    Require | Read => record(instruction.body(), bound, halt, trace)?,
                    When => record(instruction.branch(halt), bound, halt, trace)?,
                    Stop => return ControlFlow::Break(()),
                    Buff | Grant => trace.push((instruction.port(), instruction.operation())),
                    other => panic!("unexpected operation in test callback: {other:?}"),
                }
            }
            ControlFlow::Continue(())
        }

        let plan = flow("flow 0 require4_read3_buff_if1_stop_give", false);
        for (bound, halt, outcome, expected) in [
            (false, false, ControlFlow::Break(()), vec![]),
            (true, true, ControlFlow::Break(()), vec![(2, Buff)]),
            (
                true,
                false,
                ControlFlow::Continue(()),
                vec![(2, Buff), (5, Grant)],
            ),
        ] {
            let mut trace = Vec::new();
            assert_eq!(record(plan.start(0), bound, halt, &mut trace), outcome);
            assert_eq!(trace, expected);
        }
    }

    #[test]
    fn choice_only_visits_the_selected_subtree_and_keeps_the_next_sibling() {
        use tavern_core::rule::Branch;
        let plan = flow(
            "flow 3 choice6_if3_twice1_give_stop_unless1_buff_call",
            false,
        );
        assert!(plan.start(2).next().is_none());
        for condition in [false, true] {
            let mut steps = plan.start(3);
            match steps.next().unwrap().choose(condition) {
                Branch::Then(mut body) => {
                    assert!(condition);
                    for mut pass in body.next().unwrap().repeat() {
                        assert_eq!(pass.next().unwrap().port(), 3);
                        assert!(pass.next().is_none());
                    }
                    assert_eq!(body.next().unwrap().port(), 4);
                    assert!(body.next().is_none());
                }
                Branch::Else(mut body) => {
                    assert!(!condition);
                    assert_eq!(body.next().unwrap().port(), 6);
                    assert!(body.next().is_none());
                }
            }
            assert_eq!(steps.next().unwrap().port(), 7);
            assert!(steps.next().is_none());
        }
    }

    #[test]
    fn missing_loop_inputs_preserve_break_and_continue() {
        use tavern_core::rule::LoopExit;

        for (token, exit) in [("requirebreak", LoopExit::Break), ("requirecontinue", LoopExit::Continue)] {
            let row = format!("flow 0 each2_{token}1_buff");
            let plan = flow(&row, false);
            let each = plan.start(0).next().unwrap();
            let (_, body) = each.each([1]).next().unwrap();
            assert_eq!(body.into_iter().next().unwrap().loop_exit(), exit);
            let invalid = format!("flow 0 {token}1_buff");
            assert!(Rule::<u16>::parse_v1(&invalid, None).is_err());
        }
    }

    #[test]
    fn malformed_flow_rows_report_syntax_or_quantity_errors() {
        for row in [
            "flow 0 choice2_if1_give",
            "flow 0 choice4_unless1_call_if1_give",
            "flow 0 choice4_if1_give_if1_give",
            "flow 0 choice5_if1_give_unless1_call_buff",
            "flow 0 choice3_if1_give_unless1_buff",
            "flow 0",
            "flow 0 odd_call",
            "flow 0 if0_call",
            "flow 0 if15_call",
            "flow 0 call1_give",
            "flow 0 stop1_call",
            "flow 0 call",
            "flow 0 stop_stop",
            "flow 0 if1__call",
            "flow 0 if1_call 1 extra",
        ] {
            assert_eq!(
                Rule::<u16>::parse_v1(row, None),
                Err(Error::Syntax),
                "{row}"
            );
        }
        for row in [
            "flow 256 if1_call",
            "flow -1 if1_call",
            "flow 0 if1_call 1/256",
            "flow 0 if1_call 1/",
            "flow 0 if1_call 1__2",
            "flow 0 if1_call 1_2_3_4_5_6_7_8_9",
        ] {
            assert_eq!(
                Rule::<u16>::parse_v1(row, None),
                Err(Error::Quantity),
                "{row}"
            );
        }
        let too_long = format!("flow 0 {}", ["call"; 16].join("_"));
        assert_eq!(Rule::<u16>::parse_v1(&too_long, None), Err(Error::Quantity));
        assert_eq!(
            Rule::parse_v1("flow 0 if1_call", Some(7_u16)),
            Err(Error::UnexpectedItem)
        );
    }

    #[test]
    fn child_spans_end_within_their_parent_scope() {
        for row in [
            "flow 0 if2_buff",
            "flow 0 if1_unless1_buff",
            "flow 0 read2_each2_call_give",
        ] {
            assert_eq!(
                Rule::<u16>::parse_v1(row, None),
                Err(Error::Syntax),
                "{row}"
            );
        }

        let max_span = format!("flow 0 if14_{}", ["call"; 14].join("_"));
        let plan = flow(&max_span, false);
        let mut root = plan.start(0);
        let only = root.next().unwrap();
        assert!(root.next().is_none());
        assert_eq!(
            only.branch(true)
                .map(|instruction| instruction.port())
                .collect::<Vec<_>>(),
            (1..=14).collect::<Vec<_>>()
        );
    }
}

#[test]
fn program_selects_one_or_all_and_requires_both_optional_picks() {
    use tavern_core::rule::{Action, Rule};
    let row = Rule::<u8>::parse_v1("flow 0 with1_buff_each1_give", None).unwrap();
    let Action::Flow(plan) = row.resolve(false) else {
        panic!("expected program")
    };
    let mut steps = plan.start(0);
    let one = steps.next().unwrap();
    let all = steps.next().unwrap();
    assert_eq!(
        one.each([9, 7, 5]).map(|(id, _)| id).collect::<Vec<_>>(),
        [9]
    );
    assert_eq!(
        all.each([9, 7, 5]).map(|(id, _)| id).collect::<Vec<_>>(),
        [9, 7, 5]
    );
    assert!(one.each(None::<u8>).next().is_none());
    assert!(one.pair((Some(9), None::<u8>)).is_none());
    assert!(one.pair((None::<u8>, Some(7))).is_none());
    let (both, mut inner) = one.pair((Some(9), Some(7))).unwrap();
    assert_eq!(both, (9, 7));
    assert_eq!(inner.next().unwrap().port(), 1);
    assert!(inner.next().is_none());
}

#[test]
fn selected_input_preserves_laziness_and_resumes_at_the_next_sibling() {
    use tavern_core::rule::Operation;
    for condition in [false, true] {
        let Flow(plan) = Rule::<u16>::parse_v1("flow 0 select1_buff_set", None)
            .unwrap()
            .resolve(false)
        else {
            panic!()
        };
        let mut steps = plan.start(0);
        let (value, mut tail) = steps.next().unwrap().select(
            condition,
            || {
                assert!(condition);
                (9, 2)
            },
            || {
                assert!(!condition);
                (3, 1)
            },
        );
        assert_eq!(value, if condition { (9, 2) } else { (3, 1) });
        assert_eq!(tail.next().unwrap().operation(), Operation::Buff);
        assert!(tail.next().is_none());
        assert_eq!(steps.next().unwrap().operation(), Operation::State);
        assert!(steps.next().is_none());
    }
    for row in [
        "flow 0 select0_set",
        "flow 0 select2_buff",
        "flow 0 select1_stop",
    ] {
        assert!(Rule::<u16>::parse_v1(row, None).is_err());
    }
}

#[test]
fn sequence_dispatches_effects_in_order_only_on_the_requested_event() {
    use tavern_core::rule::Operation;
    let Flow(plan) = Rule::<u16>::parse_v1("flow 3 give_set_buff 1_2_4", None)
        .unwrap()
        .resolve(true)
    else {
        panic!()
    };
    assert!(plan.sequence(4).next().is_none());
    let mut result = Vec::new();
    for op in plan.sequence(3) {
        result.push((op.operation(), plan.value(usize::from(op.port()))));
    }
    assert_eq!(
        result,
        [
            (Operation::Grant, 1),
            (Operation::State, 2),
            (Operation::Buff, 4)
        ]
    );
}

#[test]
#[should_panic]
fn sequence_rejects_nested_program_before_running_an_effect() {
    let Flow(plan) = Rule::<u16>::parse_v1("flow 0 give_if1_set", None)
        .unwrap()
        .resolve(false)
    else {
        panic!()
    };
    let _ = plan.sequence(0);
}

#[test]
fn flow_counter_keeps_signed_remainder_and_crosses_multiple_thresholds() {
    for golden in [false, true] {
        let Flow(plan) = Rule::<u16>::parse_v1("flow 14 each1_call 7", None)
            .unwrap()
            .resolve(golden)
        else {
            panic!("expected a flow");
        };
        for (previous, payment, left, count) in [
            (3, 2, 5, 0),
            (3, 4, 0, 1),
            (6, 19, 4, 3),
            (2, -6, -4, 0),
            (2, -11, -2, -1),
        ] {
            assert_eq!(plan.counter(0, previous, payment), (left, count));
            assert_eq!(plan.start(13).count(), 0);
            let step = plan.start(14).next().unwrap();
            assert_eq!(step.each(0..count).count(), count.max(0) as usize);
        }
    }
}

#[test]
fn match_flow_routes_only_the_selected_arm_and_then_resumes() {
    use tavern_core::rule::Operation;
    let Flow(plan) = Rule::<u16>::parse_v1(
        "flow 3 switch5_case1_set_case_case1_give_matchval5_case_case1_stop_resume1_buff",
        None,
    )
    .unwrap()
    .resolve(false)
    else {
        panic!("expected a flow");
    };
    assert_eq!(plan.start(4).count(), 0);
    let mut steps = plan.start(3);
    let dispatch = steps.next().unwrap();
    assert_eq!(dispatch.match_arm(0).next().unwrap().operation(), Operation::State);
    assert!(dispatch.match_arm(1).next().is_none());
    assert_eq!(dispatch.match_arm(2).next().unwrap().operation(), Operation::Grant);
    let value = steps.next().unwrap();
    assert_eq!(value.match_value(0, || (2, 5)), (2, 5));
    value.match_stop(1);
    assert_eq!(value.match_resume().next().unwrap().operation(), Operation::Buff);
    assert!(steps.next().is_none());
    for row in [
        "flow 0 case1_set",
        "flow 0 switch2_case_set",
        "flow 0 switch3_case_case_resume1_set",
        "flow 0 matchval4_resume1_set_case_case",
        "flow 0 matchval5_case1_give_case_resume1_buff",
    ] {
        assert!(Rule::<u16>::parse_v1(row, None).is_err(), "{row}");
    }
}

#[test]
fn while_flow_rechecks_its_condition_and_break_requires_a_loop() {
    use tavern_core::rule::{LoopExit, Operation};
    let Flow(plan) = Rule::<u16>::parse_v1("flow 0 while3_if1_break_give_set", None)
        .unwrap()
        .resolve(false)
    else {
        panic!("expected a flow");
    };
    let mut steps = plan.start(0);
    let repeat = steps.next().unwrap();
    assert!(repeat.while_step(false).is_none());
    let mut body = repeat.while_step(true).unwrap();
    let stop = body.next().unwrap().branch(true).next().unwrap();
    assert!(matches!(stop.loop_exit(), LoopExit::Break));
    assert_eq!(body.next().unwrap().operation(), Operation::Grant);
    assert!(repeat.while_step(false).is_none());
    assert_eq!(steps.next().unwrap().operation(), Operation::State);
    assert!(Rule::<u16>::parse_v1("flow 0 if1_break_set", None).is_err());
}

#[test]
fn flow_grade_arithmetic_and_reset_have_explicit_values() {
    for (golden, grade) in [(false, 1), (true, 2)] {
        let Flow(plan) = Rule::<u16>::parse_v1("flow 0 reset", None)
            .unwrap()
            .resolve(golden)
        else {
            panic!("expected a flow");
        };
        let mut steps = plan.start(0);
        assert_eq!(steps.next().unwrap().reset_value(), 0);
        assert!(steps.next().is_none());
        assert_eq!(plan.scale_grade(5, 1), 6 * grade);
        assert_eq!(plan.scale_grade(-2, 1), -grade);
    }
    for bad in ["flow 0 reset 1", "flow 0 reset_set", "flow 0 read1_reset"] {
        assert!(Rule::<u16>::parse_v1(bad, None).is_err());
    }
}
