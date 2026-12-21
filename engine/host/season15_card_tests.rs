mod season15_cards {
    use super::*;
    use taverngym::{
        cards::db,
        event::Event,
        script::script,
        state::{DeityState, Item, Pending, ShopSlot},
    };
    const ORDER: [&str; 4] = ["BG37_890", "BG37_893", "BG37_891", "BG37_892"];

    fn empty() -> Game {
        let (mut g, _) = setup();
        g.players[0].hand.clear();
        g.players[0].board.clear();
        g
    }

    fn place(g: &mut Game, id: &str) -> u32 {
        let eid = g.alloc_eid();
        g.players[0].board.push(Minion::new(eid, db().id(id)));
        eid
    }
    fn cast(g: &mut Game, id: &str, target: u32) {
        g.with_recruit(0, |c| {
            let hid = c.give_card(0, db().id(id)).unwrap();
            c.play_hand_spell(0, hid, 0, target);
        });
    }
    fn hand(g: &Game) -> Vec<&str> {
        g.players[0]
            .hand
            .iter()
            .map(|h| db().get(h.item.card()).id.as_str())
            .collect()
    }

    #[test]
    fn additions_resolve_in_both_directions_and_obey_lobby_types() {
        let d = db();
        let mut with = false;
        let mut without = false;
        for seed in 700..728 {
            let mut session = open(seed);
            play(&mut session, Action::Choose(0));
            let g = session.game().unwrap();
            let elems = g.lobby_races.intersects(Races::ELEMENTAL);
            with |= elems;
            without |= !elems;
            for card in d.iter().skip(3983) {
                assert!(script(card.cid).is_some(), "no script {}", card.id);
                if card.id == "BG36_305" {
                    assert_eq!(card.cid, d.golden_of(card.cid));
                    assert!(!card.pools.minion && !g.universe.contains(&card.cid));
                } else if let Some(base) = card.normal {
                    assert_eq!(d.golden_of(base), card.cid);
                    assert!(!g.universe.contains(&card.cid));
                } else if card.pools.spell {
                    assert_eq!(g.spell_universe.contains(&card.cid), elems);
                } else {
                    assert_ne!(card.cid, d.golden_of(card.cid));
                    assert_eq!(
                        g.universe.contains(&card.cid),
                        card.races == Races::NONE || g.lobby_races.intersects(card.races),
                        "wrong lobby {}",
                        card.id
                    );
                }
            }
            if with && without {
                break;
            }
        }
        assert!(with && without);
        // The audit only needs stable IDs, never localized labels or the input table.
        if let Some(dest) = std::env::var_os("S15_COVERAGE_IDS") {
            let ids = d
                .iter()
                .skip(3983)
                .map(|card| card.id.as_str())
                .collect::<Vec<_>>();
            assert_eq!(ids.len(), 48);
            std::fs::write(dest, ids.join("\n") + "\n").unwrap();
        }
    }

    #[test]
    fn invocation_stats_are_permanent_and_only_missing_keywords_expire() {
        for (id, n, kw) in [
            ("BG37_890", 6, Kw::DIVINE_SHIELD),
            ("BG37_893", 5, Kw::WINDFURY),
            ("BG37_891", 3, Kw::TAUNT),
            ("BG37_892", 4, Kw::REBORN),
        ] {
            let mut g = empty();
            let elem = place(&mut g, "BG37_015");
            let old = place(&mut g, "BG37_015");
            let other = place(&mut g, "BG37_005");
            g.players[0].board[1].give(kw);
            g.players[0].stats.spell_hp = 1;
            for eid in [elem, old, other] {
                cast(&mut g, id, eid);
            }
            let b = &g.players[0].board;
            assert_eq!((b[0].atk, b[0].hp), (3 + n, 4 + n));
            assert_eq!((b[2].atk, b[2].hp), (2 + n, 5 + n));
            assert!(b[0].has(kw) && b[1].has(kw) && !b[2].has(kw));
            g.start_turn();
            let b = &g.players[0].board;
            assert_eq!((b[0].atk, b[0].hp), (3 + n, 4 + n));
            assert!(!b[0].has(kw) && b[1].has(kw));
        }
    }
    #[test]
    fn shop_targets_and_discounted_pirate_use_actual_purchase() {
        let mut g = empty();
        let sid = g.alloc_eid();
        let m = Minion::new(sid, db().id("BG37_015"));
        g.players[0].shop = vec![ShopSlot::new(sid, Item::Minion(m))];
        cast(&mut g, "BG37_890", sid);
        let target = g.players[0].shop[0].item.as_minion().unwrap();
        assert!(target.has(Kw::DIVINE_SHIELD));
        assert_eq!((target.atk, target.hp), (9, 9));
        let sid = g.alloc_eid();
        let pirate = Minion::new(sid, db().id("BG37_238"));
        assert!(pirate.has(Kw::TAUNT));
        g.players[0].shop = vec![ShopSlot::new(sid, Item::Minion(pirate))];
        assert_eq!(g.slot_price(0, 0).unwrap().0, 2);
        g.players[0].shop[0].price = Some(0);
        assert_eq!(g.slot_price(0, 0).unwrap().0, 0);
        g.players[0].shop[0].price = None;
        g.players[0].gold = 2;
        g.buy(0, 0).unwrap();
        assert_eq!(g.players[0].gold, 0);
        assert_eq!(hand(&g), ["BG37_238"]);
    }
    #[test]
    fn sell_then_command_matches_observed_order_including_at_hand_limit() {
        for (id, grade) in [("BG37_013", 1), ("BG37_013_G", 2)] {
            let mut g = empty();
            place(&mut g, id);
            g.sell(0, 0).unwrap();
            assert_eq!(hand(&g), vec!["BG37_894"; grade]);
            g.with_recruit(0, |c| {
                let hid = c.g.players[0].hand[0].hid;
                c.play_hand_spell(0, hid, 0, 0);
            });
            assert_eq!(&hand(&g)[grade - 1..], ORDER);
        }
        let mut g = empty();
        g.with_recruit(0, |c| {
            for _ in 0..8 {
                c.give_card(0, db().id("BG20_GEM"));
            }
        });
        cast(&mut g, "BG37_894", 0);
        assert_eq!(&hand(&g)[8..], &ORDER[..2]);
    }
    #[test]
    fn both_dancer_hooks_and_end_turn_generate_the_right_quantity() {
        for (suffix, n) in [("", 1), ("_G", 2)] {
            let mut g = empty();
            let dancer = place(&mut g, &format!("BG37_016{suffix}"));
            place(&mut g, &format!("BG37_015{suffix}"));
            g.with_recruit(0, |c| {
                c.trigger_battlecry(0, dancer, 0, 0);
                assert_eq!(hand(c.g).len(), n);
                c.trigger_deathrattles(0, dancer);
                assert_eq!(hand(c.g).len(), 2 * n);
                c.run_board_hook(0, |s| s.end_of_turn, 1, "end of turn");
            });
            assert_eq!(hand(&g).len(), 3 * n);
            assert!(hand(&g).iter().all(|c| ORDER.contains(c)));
        }
    }
    #[test]
    fn missions_count_own_purchases_and_pay_only_once() {
        for (suffix, n) in [("", 1), ("_G", 2)] {
            let mut g = empty();
            let pirate = place(&mut g, &format!("BG37_314{suffix}"));
            place(&mut g, &format!("BG37_001{suffix}"));
            g.with_recruit(0, |c| {
                c.minion_mut(pirate).unwrap().atk = 6;
                c.run_board_hook(0, |s| s.end_of_turn, 1, "end of turn");
                assert_eq!(c.g.players[0].max_gold_bonus, 0);
                c.minion_mut(pirate).unwrap().atk = 7;
                c.run_board_hook(0, |s| s.end_of_turn, 2, "end of turn");
                assert_eq!(c.g.players[0].max_gold_bonus, n);
                for i in 0..9 {
                    c.emit(Event::Bought {
                        side: if i == 0 { 1 } else { 0 },
                        card: db().id("BG37_891"),
                        eid: 4000 + i,
                        sid: 5000 + i,
                        price: 1,
                    });
                    assert_eq!(
                        c.g.players[0].pending.len(),
                        if i < 5 { 0 } else { n as usize }
                    );
                }
                for choice in &c.g.players[0].pending {
                    let Pending::Discover { options, .. } = choice else {
                        panic!("expected discover")
                    };
                    assert_eq!(options.len(), 3);
                    assert!(options.iter().all(|x| db().get(x.card()).tier == 4));
                }
            });
        }
    }
    #[test]
    fn wave_counts_different_keywords_and_land_uses_lifetime_plays() {
        let mut g = empty();
        let land = place(&mut g, "BG37_014");
        place(&mut g, "BG37_883");
        place(&mut g, "BG37_005");
        place(&mut g, "BG37_005");
        g.players[0].board[2].give(Kw::TAUNT);
        g.players[0].stats.elementals_played = 4;
        g.with_recruit(0, |c| {
            c.run_board_hook(0, |s| s.end_of_turn, 1, "end of turn");
            c.trigger_deathrattles(0, land);
        });
        let b = &g.players[0].board;
        assert_eq!((b[1].atk, b[1].hp), (4 + 3 * 4 + 7, 9 + 3 * 3 + 6));
        assert_eq!((b[2].atk, b[2].hp), (2, 4));
    }
    #[test]
    fn defender_reward_and_aberration_summon_have_distinct_triggers() {
        let mut g = empty();
        g.players[0].deity = Some(DeityState {
            card: db().id("BGFYM_011"),
            atk: 2,
            hp: 3,
            golden: false,
            reborn: false,
        });
        let demon = place(&mut g, "BG37_006_G");
        let eye = place(&mut g, "BG37_050");
        let other = place(&mut g, "BG37_050");
        g.with_recruit(0, |c| {
            c.emit(Event::Attacks {
                side: 0,
                attacker: demon,
                defender: 9010,
            });
            assert!(hand(c.g).is_empty());
            c.emit(Event::Attacks {
                side: 1,
                attacker: 9010,
                defender: demon,
            });
            assert_eq!(hand(c.g).len(), 2);
            assert!(
                c.g.players[0]
                    .hand
                    .iter()
                    .all(|h| c.g.spell_universe.contains(&h.item.card()))
            );
            c.emit(Event::Summoned {
                side: 0,
                eid: demon,
            });
            c.emit(Event::Summoned {
                side: 0,
                eid: other,
            });
            let m = c.minion(eye).unwrap();
            assert_eq!((m.atk, m.hp), (3, 7));
            assert_eq!(c.minion(other).unwrap().atk, 1);
            let d = c.g.players[0].deity.as_ref().unwrap();
            assert_eq!((d.atk, d.hp), (4, 4));
        });
    }

    #[test]
    fn ooze_generators_cannot_triple_or_create_shop_copies() {
        let mut g = empty();
        let caster = place(&mut g, "BG37_514");
        let other = place(&mut g, "BG37_521_G");
        g.with_recruit(0, |c| {
            c.trigger_battlecry(0, caster, 0, 0);
            c.trigger_deathrattles(0, caster);
            assert_eq!(hand(c.g), ["BG36_305"; 2]);
            c.trigger_rally(0, other, 0);
            assert_eq!(hand(c.g), ["BG36_305"; 4]);
        });
    }
    #[test]
    fn discard_adjacent_uses_original_hand_and_credit_per_discard() {
        for (card, n) in [("BG37_052", 1), ("BG37_052_G", 2)] {
            let mut g = empty();
            g.players[0].gold = 0;
            g.players[0].deity = Some(DeityState {
                card: db().id("BGFYM_011"),
                atk: 1,
                hp: 1,
                golden: false,
                reborn: false,
            });
            place(&mut g, card);
            assert!(!g.can_activate(0, 0));
            g.with_recruit(0, |c| {
                for id in ["BG37_890", "BG36_305", "BG37_891", "BG36_305", "BG37_892"] {
                    c.give_card(0, db().id(id));
                }
            });
            assert!(g.can_activate(0, 0));
            g.activate(0, 0).unwrap();
            g.choose(0, 2).unwrap();
            assert!(!g.can_activate(0, 0));
            assert_eq!(hand(&g), ["BG37_890", "BG37_892"]);
            assert_eq!(g.players[0].gold, 3 * n);
            assert_eq!(g.players[0].stats.oozes_discarded, 2);
            assert_eq!(g.players[1].stats.oozes_discarded, 0);
            let m = &g.players[0].board[0];
            assert_eq!((m.atk, m.hp), (4 * n + 6, 8 * n + 3));
            let d = g.players[0].deity.as_ref().unwrap();
            assert_eq!((d.atk, d.hp), (7, 4));
        }
    }
    #[test]
    fn discard_grants_only_leftmost_aberrations_temporary_reborn() {
        for (card, n) in [("BG37_512", 1), ("BG37_512_G", 2)] {
            let mut g = empty();
            for id in ["BG37_005", "BG37_054", "BG37_050", card] {
                place(&mut g, id);
            }
            g.with_recruit(0, |c| {
                for s in ["BG37_890", "BG37_891"] {
                    c.give_card(0, db().id(s));
                }
            });
            g.activate(0, 3).unwrap();
            g.choose(0, 0).unwrap();
            assert_eq!(hand(&g), ["BG37_891"]);
            let b = &g.players[0].board;
            assert!(!b[0].has(Kw::REBORN) && b[1].has(Kw::REBORN));
            assert_eq!(b[2].has(Kw::REBORN), n == 2);
            g.start_turn();
            let b = &g.players[0].board;
            assert!(!b[1].has(Kw::REBORN) && !b[2].has(Kw::REBORN) && b[3].has(Kw::REBORN));
        }
    }
    #[test]
    fn deity_avenge_waits_for_three_friendly_deaths() {
        for (id, n) in [("BG37_054", 7), ("BG37_054_G", 14)] {
            let mut g = empty();
            g.players[0].deity = Some(DeityState {
                card: db().id("BGFYM_011"),
                atk: 1,
                hp: 2,
                golden: false,
                reborn: false,
            });
            let board = [id, "BG37_005", "BG37_005", "BG37_005"]
                .into_iter()
                .map(|k| Minion::new(g.alloc_eid(), db().id(k)))
                .collect();
            let mut c = Ctx::new(&mut g, [board, vec![]], [Some(0), None], true);
            for i in 0..3 {
                let victim = c.friendly(0)[1];
                c.minion_mut(victim).unwrap().hp = 0;
                c.resolve_deaths();
                let d = c.g.players[0].deity.as_ref().unwrap();
                let gain = if i == 2 { n } else { 0 };
                assert_eq!((d.atk, d.hp), (1 + gain, 2 + gain));
            }
        }
    }

    #[test]
    fn water_reproduces_the_observed_double_elemental_turn() {
        let mut g = empty();
        let djinni = place(&mut g, "BG37_887");
        place(&mut g, "BG37_888");
        g.players[0].board[0].set_stats(62, 50);
        cast(&mut g, "BG37_890", djinni);
        let b = &g.players[0].board;
        assert_eq!((b[0].atk, b[1].atk), (77, 12));
        assert!(b[0].has(Kw::DIVINE_SHIELD));
        // A second cast still gives the stats, but does not grant a second shield.
        cast(&mut g, "BG37_890", djinni);
        let b = &g.players[0].board;
        assert_eq!((b[0].atk, b[1].atk), (83, 12));
        let sid = g.alloc_eid();
        g.players[0].shop = vec![ShopSlot::new(
            sid,
            Item::Minion(Minion::new(sid, db().id("BG37_015"))),
        )];
        cast(&mut g, "BG37_890", sid);
        assert_eq!(g.players[0].board[1].atk, 12);
    }
    #[test]
    fn multiple_keywords_and_mission_payout_count_each_real_gain_once() {
        for (id, n) in [("BG37_886", 1), ("BG37_886_G", 2)] {
            let mut g = empty();
            let mission = place(&mut g, id);
            let djinni = place(&mut g, "BG37_887_G");
            g.with_recruit(0, |c| {
                c.give_kw(djinni, Kw::STEALTH);
                c.give_kw(djinni, Kw::WINDFURY.union(Kw::RESILIENT));
                c.give_kw_temp(djinni, Kw::RESILIENT);
                assert_eq!(c.minion(mission).unwrap().counter, 2);
                assert_eq!(c.minion(djinni).unwrap().atk, 12 + 2 * 2 * 3);
                for flag in Kw::BONUS.into_iter().take(5) {
                    c.give_kw(mission, flag);
                }
                assert!(hand(c.g).is_empty());
                c.give_kw(mission, Kw::RESILIENT);
                c.give_kw_temp(djinni, Kw::TAUNT);
                assert_eq!(c.minion(mission).unwrap().counter, 8);
                assert_eq!(hand(c.g), vec!["BG26_175"; n]);
            });
        }
    }
    #[test]
    fn infestor_uses_actual_attack_and_only_buffs_new_tentacles() {
        for (card, n) in [("BG37_051", 2), ("BG37_051_G", 4)] {
            let mut g = empty();
            let host = place(&mut g, card);
            place(&mut g, "BGFYM_002t");
            g.players[0].board[0].set_stats(17, 8);
            let board = std::mem::take(&mut g.players[0].board);
            let mut c = Ctx::new(&mut g, [board, vec![]], [Some(0), None], true);
            c.minion_mut(host).unwrap().hp = 0;
            c.resolve_deaths();
            let b = &c.boards[0];
            assert_eq!(b.len(), n + 1);
            assert_eq!(
                b.iter()
                    .filter(|m| m.is_card("BGFYM_002t") && (m.atk, m.hp) == (18, 1))
                    .count(),
                n
            );
            assert_eq!(
                b.iter()
                    .filter(|m| m.is_card("BGFYM_002t") && (m.atk, m.hp) == (1, 1))
                    .count(),
                1
            );
            assert!(b.iter().all(|m| !m.has(Kw::TAUNT)));
        }
    }
    #[test]
    fn fill_mission_does_not_pay_again_after_selling() {
        let mut g = empty();
        let patron = place(&mut g, "BG37_400");
        for id in ["BG37_005", "BG37_014", "BG37_238", "BG37_314", "BG37_006"] {
            place(&mut g, id);
        }
        g.with_recruit(0, |c| {
            c.summon_card(0, 6, db().id("BG37_015"), 1);
            let m = c.minion(patron).unwrap();
            assert_eq!((m.atk, m.hp, m.counter), (4, 4, 1));
            c.sell_minion(0, 6);
            c.summon_card(0, 6, db().id("BG37_015"), 1);
            assert_eq!(c.minion(patron).unwrap().atk, 4);
        });
    }
}
