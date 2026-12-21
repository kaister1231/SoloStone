//! Frozen mechanics, wire state and replay order. No rendering assumptions.
use super::*;
use taverngym::{
    combat::{do_attack, pick_target},
    content::{BONUS_KWS, give_random_bonus_keyword},
    engine::Ctx,
    script::script,
    types::{Kw, Races},
};

fn unit(id: u32, atk: i32, hp: i32, flags: &[Kw]) -> Minion {
    let mut m = Minion::new(id, effect_checks::vanilla());
    m.set_stats(atk, hp);
    for &k in flags {
        m.give(k);
    }
    m
}

fn flags(m: &Minion, zone: char) -> String {
    let mut text = String::new();
    keywords(&mut text, zone, 0, m, 0, None).unwrap();
    text.lines()
        .next()
        .unwrap()
        .split('|')
        .nth(3)
        .unwrap()
        .to_owned()
}

#[test]
fn add_clear_and_report_each_status() {
    let report = std::env::var_os("TAVERN_QA_EFFECTS").is_some();
    for name in Kw::NAMES {
        let wire = if name == "IMMUNE_ATTACKING" {
            "IMMUNE_WHILE_ATTACKING"
        } else {
            name
        };
        let k = Kw::from_name(name);
        for zone in ['S', 'H', 'B', 'C', 'X'] {
            let mut m = unit(101, 1, 1, &[]);
            let before = flags(&m, zone);
            assert!(!before.split(',').any(|f| f == wire));
            m.give(k);
            assert_eq!(flags(&m, zone).split(',').filter(|&f| f == wire).count(), 1);
            m.remove(k);
            assert_eq!(flags(&m, zone), before);
        }
        if report {
            println!("STATUS|{name}|{wire}|{}", u8::from(Kw::BONUS.contains(&k)));
        }
    }
    // Include rule-defined innate abilities such as cleave as well as printed tags.
    if report {
        for d in db().iter().filter(|d| d.is_minion()) {
            let base = script(d.cid).map_or(d.kw, |s| d.kw.union(s.innate));
            let keys: Vec<_> = Kw::NAMES
                .into_iter()
                .filter(|n| base.has(Kw::from_name(n)))
                .collect();
            println!("BASE|{}|{}", d.id, keys.join(","));
        }
    }
}

#[test]
fn every_missing_bonus_is_selectable_in_the_frozen_pool() {
    let mut g = hint_checks::recruit();
    let resilient = Kw::from_name("RESILIENT");
    let sixth = if resilient == Kw::NONE { Kw::STEALTH } else { resilient };
    assert_eq!(Kw::BONUS.len(), 6);
    assert_eq!(BONUS_KWS.len(), 6);
    g.with_recruit(0, |c| {
        for needle in [
            Kw::TAUNT,
            Kw::DIVINE_SHIELD,
            Kw::REBORN,
            Kw::VENOMOUS,
            Kw::WINDFURY,
            sixth,
        ] {
            assert!(Kw::BONUS.contains(&needle) && BONUS_KWS.contains(&needle));
            let mut m = unit(101, 1, 1, &BONUS_KWS);
            m.remove(needle);
            c.boards[0] = vec![m];
            give_random_bonus_keyword(c, 101);
            assert!(c.minion(101).unwrap().has(needle));
        }
    });
}

#[test]
fn visible_taunts_then_stealth_break_and_attacking_immunity() {
    let mut g = hint_checks::recruit();
    let mut c = Ctx::new(
        &mut g,
        [
            vec![unit(1_001, 2, 20, &[Kw::STEALTH, Kw::IMMUNE_ATTACKING])],
            vec![
                unit(2_001, 4, 20, &[]),
                unit(2_002, 4, 20, &[Kw::TAUNT, Kw::STEALTH]),
                unit(2_003, 4, 20, &[Kw::TAUNT]),
                unit(2_004, 4, 20, &[Kw::TAUNT]),
            ],
        ],
        [Some(0), Some(1)],
        true,
    );
    assert_eq!(pick_target(&mut c, 0), None);
    let targets: std::collections::BTreeSet<_> =
        (0..40).map(|_| pick_target(&mut c, 1).unwrap()).collect();
    assert_eq!(targets, std::collections::BTreeSet::from([2_003, 2_004]));
    do_attack(&mut c, 0, 1_001, 2_003);
    assert_eq!(pick_target(&mut c, 0), Some(1_001));
    assert_eq!(c.minion(1_001).unwrap().hp, 20);
    do_attack(&mut c, 1, 2_003, 1_001);
    assert_eq!(c.minion(1_001).unwrap().hp, 16);
    c.give_kw(1_001, Kw::IMMUNE);
    assert_eq!(c.damage(2_003, 1_001, 4), 0);
    assert_eq!(c.minion(1_001).unwrap().hp, 16);
}

#[test]
fn shields_and_poison_consumption_follow_actual_damage() {
    for k in [Kw::VENOMOUS, Kw::POISONOUS] {
        let mut g = hint_checks::recruit();
        let mut c = Ctx::new(
            &mut g,
            [
                vec![unit(101, 1, 30, &[k])],
                vec![
                    unit(201, 1, 20, &[Kw::DIVINE_SHIELD]),
                    unit(202, 1, 20, &[]),
                ],
            ],
            [Some(0), Some(1)],
            true,
        );
        do_attack(&mut c, 0, 101, 201);
        let victim = c.minion(201).unwrap();
        assert_eq!(victim.hp, 20);
        assert!(!victim.has(Kw::DIVINE_SHIELD));
        assert!(c.minion(101).unwrap().has(k));
        do_attack(&mut c, 0, 101, 201);
        assert!(!c.minion(201).unwrap().alive());
        assert_eq!(c.minion(101).unwrap().has(k), k == Kw::POISONOUS);
        do_attack(&mut c, 0, 101, 202);
        assert_eq!(c.minion(202).unwrap().alive(), k == Kw::VENOMOUS);
    }
}

#[test]
fn cleave_resolves_neighbors_before_spending_venom() {
    let mut g = hint_checks::recruit();
    let mut c = Ctx::new(
        &mut g,
        [
            vec![unit(101, 1, 30, &[Kw::VENOMOUS, Kw::CLEAVE])],
            vec![
                unit(201, 1, 20, &[]),
                unit(202, 1, 20, &[Kw::DIVINE_SHIELD]),
                unit(203, 1, 20, &[]),
                unit(204, 1, 20, &[]),
            ],
        ],
        [Some(0), Some(1)],
        true,
    );
    do_attack(&mut c, 0, 101, 202);
    c.resolve_deaths();
    assert!(!c.minion(101).unwrap().has(Kw::VENOMOUS));
    assert_eq!(
        c.boards[1]
            .iter()
            .map(|m| (m.eid, m.hp))
            .collect::<Vec<_>>(),
        [(202, 20), (204, 20)]
    );
    assert!(!c.minion(202).unwrap().has(Kw::DIVINE_SHIELD));
}

#[test]
fn ordinary_reborn_replaces_the_host_and_drops_granted_keywords() {
    let mut g = hint_checks::recruit();
    let original = unit(101, 80, 100, &[Kw::REBORN, Kw::DIVINE_SHIELD, Kw::TAUNT]);
    let base_atk = db().get(original.card).atk;
    let mut c = Ctx::new(
        &mut g,
        [vec![original], vec![unit(201, 1, 20, &[])]],
        [Some(0), Some(1)],
        true,
    );
    c.destroy(101);
    c.resolve_deaths();
    assert_eq!(c.boards[0].len(), 1);
    let m = &c.boards[0][0];
    assert_ne!(m.eid, 101);
    assert_eq!((m.atk, m.hp), (base_atk, 1));
    for k in [Kw::REBORN, Kw::DIVINE_SHIELD, Kw::TAUNT] {
        assert!(!m.has(k));
    }
    let id = m.eid;
    c.destroy(id);
    c.resolve_deaths();
    assert!(c.boards[0].is_empty());
}

#[test]
fn windfury_has_a_damage_frame_between_strikes() {
    let mut g = hint_checks::recruit();
    g.cfg.record_log = true;
    g.players[0].board = vec![unit(101, 3, 30, &[Kw::WINDFURY])];
    g.players[1].board = vec![unit(201, 1, 9, &[])];
    let outcome = g.simulate_combat_after_start(0, Some(1), None, 0);
    g.apply_combat_result(0, Some(1), outcome);
    let replay = combat_view(&g).unwrap();
    let mut frames = replay
        .split("\nF\n")
        .skip(1)
        .filter(|f| f.lines().any(|l| l.starts_with("A|")));
    for hp in [6, 3] {
        let f = frames.next().unwrap();
        assert_eq!(
            f.lines()
                .filter(|l| l.starts_with("A|"))
                .collect::<Vec<_>>(),
            ["A|101|201"]
        );
        let target = f.lines().find(|l| l.starts_with("U|201|")).unwrap();
        assert_eq!(
            target.split('|').nth(7).unwrap().parse::<i32>().unwrap(),
            hp
        );
    }
}

#[test]
fn magnetic_attachment_and_pool_copy_have_separate_lifetimes() {
    let mut g = hint_checks::recruit();
    let part = db()
        .iter()
        .find(|d| {
            d.is_minion()
                && d.normal.is_none()
                && d.kw.has(Kw::MAGNETIC)
                && script(d.cid).is_none_or(|s| s.on_attach.is_none())
        })
        .unwrap();
    let i = part.cid.idx();
    g.pool.counts[i] = 3;
    let mut host = unit(101, 2, 3, &[]);
    host.races = Races::MECH;
    g.players[0].board.push(host);
    g.with_recruit(0, |c| {
        let mut m = Minion::new(102, part.cid);
        m.give(Kw::TAUNT);
        c.take_pool_copy(&mut m);
        c.add_to_hand(0, Item::Minion(m)).unwrap();
    });
    assert_eq!(g.pool.counts[i], 2);
    assert!(g.can_magnetize(0, 0, 0));
    g.magnetize(0, 0, 0).unwrap();
    assert_eq!(g.pool.counts[i], 3);
    let m = &g.players[0].board[0];
    assert_eq!((m.atk, m.max_hp), (2 + part.atk, 3 + part.hp));
    assert!(m.has(Kw::TAUNT) && !m.has(Kw::MAGNETIC));
    let out = view(&g).unwrap();
    let att = out
        .lines()
        .find(|l| l.starts_with("ATT|B|0|101|0|"))
        .unwrap();
    assert_eq!(att.split('|').nth(8), Some("1"));
    assert_eq!(att.split('|').nth(10), Some("102"));
    g.sell(0, 0).unwrap();
    assert_eq!(g.pool.counts[i], 3);
    assert!(!view(&g).unwrap().contains("ATT|B|0|101|"));
}

#[test]
fn gold_from_magnets_and_sale_is_not_a_refill_bonus() {
    let mut game = hint_checks::recruit();
    let id = |name: &str| db().iter().find(|d| d.id == name).unwrap().cid;
    game.set_hero_power(0, 0, id("TB_BaconShop_HP_008"));
    let mut host = unit(101, 2, 3, &[]);
    host.races = Races::MECH;
    game.players[0].board.push(host);
    let mut extra = 0;
    for (name, amount) in [("BG26_147", 1), ("BG26_147", 1), ("BG26_147_G", 2)] {
        game.with_recruit(0, |c| {
            let magnet = c.new_minion(0, id(name));
            c.add_to_hand(0, Item::Minion(magnet)).unwrap();
        });
        let before = game.players[0].gold;
        game.magnetize(0, 0, 0).unwrap();
        assert_eq!(game.players[0].gold, before);
        extra += amount;
        game.start_turn();
        let p = &game.players[0];
        let refill = 2 + game.turn as i32;
        assert!(view(&game).unwrap().lines().any(|l| l == format!("GOLD|{refill}|10|0")));
        assert_eq!(p.gold, refill + extra);
        assert_eq!(p.max_gold_bonus, 0);
    }
    game.sell(0, 0).unwrap();
    let p = &game.players[0];
    assert_eq!((p.gold, p.gold_next_turn, p.max_gold_bonus), (11, 1, 0));
    assert!(view(&game).unwrap().contains("\nGOLD|6|10|1\n"));
    game.start_turn();
    assert!(view(&game).unwrap().contains("\nGOLD|7|10|0\n"));
    assert_eq!((game.players[0].gold, game.players[0].gold_next_turn), (8, 0));
    game.start_turn();
    assert_eq!(game.players[0].gold, 8);
    game.with_recruit(0, |c| c.add_max_gold(0, 2));
    assert!(view(&game).unwrap().contains("\nGOLD|10|12|0\n"));
    game.turn = 9;
    game.start_turn();
    assert_eq!(game.players[0].gold, 12);
    assert!(view(&game).unwrap().contains("\nGOLD|12|12|0\n"));
}
