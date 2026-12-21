// Included only by --check-preview in the existing effect test module.
#[test]
fn season15_direct_hit_rounds_up_without_halving_return_hits_or_cleave() {
    for (atk, loss) in [(1, 1), (8, 4), (9, 5), (10, 5)] {
        let (mut g, mut a) = setup();
        a.give(Kw::RESILIENT);
        a.give(Kw::CLEAVE);
        a.set_stats(atk, 40);
        let mut d = a.clone();
        d.eid = g.alloc_eid();
        d.set_stats(9, 40);
        let mut neighbor = d.clone();
        neighbor.eid = g.alloc_eid();
        let (src, dst, adj) = (a.eid, d.eid, neighbor.eid);
        let mut c = Ctx::new(&mut g, [vec![a], vec![d, neighbor]], [Some(3), None], true);
        taverngym::combat::do_attack(&mut c, 0, src, dst);
        assert_eq!(c.minion(dst).unwrap().hp, 40 - loss);
        assert_eq!(c.minion(adj).unwrap().hp, 40 - atk);
        assert_eq!(c.minion(src).unwrap().hp, 31);
        c.damage(src, dst, 3);
        assert_eq!(c.minion(dst).unwrap().hp, 37 - loss);
    }
}

#[test]
fn season15_bonus_keyword_choice_copy_and_intrinsic_stealth() {
    let (mut g, mut m) = setup();
    assert_eq!(Kw::from_name("RESILIENT"), Kw::RESILIENT);
    assert_eq!(Kw::from_name("STEALTH"), Kw::STEALTH);
    m.give(Kw::STEALTH);
    for k in [
        Kw::DIVINE_SHIELD,
        Kw::WINDFURY,
        Kw::TAUNT,
        Kw::VENOMOUS,
        Kw::REBORN,
    ] {
        m.give(k);
    }
    assert_eq!(m.kw.count_bonus(), 5);
    let eid = m.eid;
    let mut c = Ctx::new(&mut g, [vec![m], vec![]], [Some(3), None], true);
    taverngym::content::give_random_bonus_keyword(&mut c, eid);
    let unit = c.minion(eid).unwrap();
    assert!(unit.has(Kw::STEALTH) && unit.has(Kw::RESILIENT));
    let copy = taverngym::content::bonus_keywords(unit.kw);
    assert_eq!(copy.count_bonus(), 6);
    assert!(copy.has(Kw::RESILIENT) && !copy.has(Kw::STEALTH));
}

#[test]
fn season15_rally_strips_resilient_before_damage() {
    let (mut g, mut d) = setup();
    let mut a = Minion::new(g.alloc_eid(), taverngym::cards::db().id("BG25_016"));
    a.set_stats(9, 40);
    d.set_stats(0, 40);
    for k in [
        Kw::REBORN,
        Kw::RESILIENT,
        Kw::TAUNT,
        Kw::WINDFURY,
        Kw::VENOMOUS,
    ] {
        d.give(k);
    }
    let (src, dst) = (a.eid, d.eid);
    let mut c = Ctx::new(&mut g, [vec![a], vec![d]], [Some(3), None], true);
    taverngym::combat::do_attack(&mut c, 0, src, dst);
    let target = c.minion(dst).unwrap();
    assert_eq!(target.hp, 31);
    assert!(!target.has(Kw::TAUNT) && !target.has(Kw::RESILIENT) && !target.has(Kw::REBORN));
    assert!(target.has(Kw::WINDFURY) && target.has(Kw::VENOMOUS));
}

#[test]
fn season15_god_enters_at_last_aberration_left_middle_right_and_only_once() {
    for slot in 0..=3 {
        let (mut g, mut body) = setup();
        body.races = Races::ABERRATION;
        g.players[3].deity = Some(taverngym::state::DeityState {
            card: taverngym::cards::db().id("BGFYM_011"),
            atk: 10,
            hp: 10,
            golden: false,
            reborn: false,
        });
        let units = (0..7)
            .map(|_| {
                let mut unit = body.clone();
                unit.eid = g.alloc_eid();
                unit
            })
            .collect();
        let mut c = Ctx::new(&mut g, [units, vec![]], [Some(3), None], true);
        for _ in 0..3 {
            c.boards[0][0].hp = 0;
            c.resolve_deaths();
            assert!(!c.cs[0].deity_awakened);
        }
        c.boards[0][slot].hp = 0;
        c.resolve_deaths();
        assert!(c.cs[0].deity_awakened);
        assert_eq!(c.boards[0][slot].eid, c.cs[0].deity_eid);
        c.boards[0][(slot + 1) % 4].hp = 0;
        c.resolve_deaths();
        assert_eq!(c.cstats[0].deity_wakes, 1);
    }
}

#[test]
fn season15_balance_uses_both_grades_and_credits_only_own_card_adds() {
    use taverngym::{cards::db, event::Event, state::DeityState};
    for (id, value) in [("BG36_109", 1), ("BG36_109_G", 2)] {
        let (mut g, _) = setup();
        let d = db();
        let shadow = Minion::new(g.alloc_eid(), d.id(id));
        assert_eq!((shadow.atk, shadow.hp), (10 * value, 10 * value));
        let spawn = d.get(d.id(if value == 1 { "BG36_116" } else { "BG36_116_G" }));
        assert_eq!((spawn.atk, spawn.hp), (2 * value, value));
        g.players[3].deity = Some(DeityState {
            card: d.id("BGFYM_011"),
            atk: 2,
            hp: 3,
            golden: false,
            reborn: false,
        });
        let mut c = Ctx::new(&mut g, [vec![shadow], vec![]], [Some(3), None], false);
        for side in [1, 0] {
            c.emit(Event::CardAdded { side, hid: 9001 });
            let deity = c.g.players[3].deity.as_ref().unwrap();
            let delta = if side == 0 { 5 * value } else { 0 };
            assert_eq!((deity.atk, deity.hp), (2 + delta, 3 + delta));
        }
    }
}

#[test]
fn season15_bird_affects_present_and_future_non_beasts() {
    use taverngym::{
        cards::db,
        script::{Me, script},
    };
    for (id, grade) in [("BG26_805", 1), ("BG26_805_G", 2)] {
        let (mut g, mut other) = setup();
        let card = db().id(id);
        let bird = Minion::new(g.alloc_eid(), card);
        assert_eq!((bird.atk, bird.hp), (grade, 3 * grade));
        let me = Me {
            side: 0,
            eid: bird.eid,
            card,
            golden: grade == 2,
            opt: 0,
            pos: 0,
            data: 0,
        };
        other.races = Races::NONE;
        let mut later = other.clone();
        later.eid = g.alloc_eid();
        let mut enemy = other.clone();
        enemy.eid = g.alloc_eid();
        let mut c = Ctx::new(
            &mut g,
            [vec![bird, other], vec![enemy]],
            [Some(3), None],
            true,
        );
        script(card).unwrap().start_of_combat.unwrap()(&mut c, me);
        assert_eq!(c.boards[0][1].atk, 3 + grade);
        assert_eq!(c.boards[1][0].atk, 3);
        c.boards[0][0].hp = 0;
        c.resolve_deaths();
        let eid = c.summon(0, 1, later).unwrap();
        assert_eq!(c.minion(eid).unwrap().atk, 3 + grade);
    }
}

#[test]
fn season15_demon_rewinds_and_dragon_buff_only_applies_to_dragons() {
    use taverngym::{cards::db, event::Event};
    for grade in [1, 2] {
        let (mut g, mut other) = setup();
        let by_grade = |id| {
            let normal = db().id(id);
            if grade == 1 {
                normal
            } else {
                db().golden_of(normal)
            }
        };
        let demon = Minion::new(g.alloc_eid(), by_grade("BG32_873"));
        let distractor = Minion::new(g.alloc_eid(), by_grade("BG36_762"));
        let dragon = Minion::new(g.alloc_eid(), by_grade("BGS_041"));
        assert_eq!((demon.atk, demon.hp), (8 * grade, 8 * grade));
        assert_eq!((distractor.atk, distractor.hp), (4 * grade, 8 * grade));
        let old = (dragon.atk, dragon.hp);
        let mut target = other.clone();
        target.races = Races::DRAGON;
        target.eid = g.alloc_eid();
        other.races = Races::NONE;
        let before = (g.players[3].health, g.players[3].armor);
        let mut c = Ctx::new(
            &mut g,
            [vec![demon, dragon, target, other], vec![]],
            [Some(3), None],
            false,
        );
        c.hero_damage(0, 1);
        assert_eq!((c.g.players[3].health, c.g.players[3].armor), before);
        assert_eq!(c.g.players[3].tavern_turn_health, grade);
        c.emit(Event::BattlecryTriggered {
            side: 0,
            eid: c.boards[0][3].eid,
        });
        let line = &c.boards[0];
        let bonus = grade * 3;
        assert_eq!((line[1].atk, line[1].hp), (old.0 + bonus, old.1 + bonus));
        assert_eq!((line[2].atk, line[2].hp), (3 + bonus, 8 + bonus));
        assert_eq!((line[3].atk, line[3].hp), (3, 8));
    }
}
#[test]
fn season15_waveling_refresh_uses_the_new_amount() {
    use taverngym::{
        cards::db,
        event::Event,
        script::{Me, script},
    };
    let (mut g, _) = setup();
    let card = db().id("BG34_856");
    assert_eq!((db().get(card).atk, db().get(card).hp), (3, 1));
    let gold = db().get(db().golden_of(card));
    assert_eq!((gold.atk, gold.hp), (6, 2));
    g.with_recruit(0, |c| {
        let sum = |c: &Ctx| {
            c.tavern_minions(0)
                .into_iter()
                .map(|id| {
                    let m = c.find_any(id).unwrap();
                    (m.atk, m.hp)
                })
                .reduce(|a, b| (a.0 + b.0, a.1 + b.1))
                .unwrap()
        };
        let before = sum(c);
        let me = Me {
            side: 0,
            eid: 0,
            card,
            golden: false,
            opt: 0,
            pos: 0,
            data: 0,
        };
        script(card).unwrap().persistent_event.unwrap()(
            c,
            me,
            &Event::Refreshed {
                side: 0,
                auto: false,
            },
        );
        assert_eq!(sum(c), (before.0 + 6, before.1 + 6));
    });
}
