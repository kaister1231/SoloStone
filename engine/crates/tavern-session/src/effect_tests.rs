//! Exercise the actual private provider writes, separate from ABI parity.
use super::*;

#[path = "lifecycle_tests.rs"]
mod lifecycle;
use tavern_core::effect::{Effect, HeroOp, MinionOp, Phase};
use taverngym::{
    engine::Ctx,
    state::Minion,
    types::{Kw, Races},
};

fn setup() -> (Game, Minion) {
    let mut session = open(722);
    play(&mut session, Action::Choose(0));
    let mut g = session.game().unwrap().clone();
    let card = g.players[0]
        .shop
        .iter()
        .find_map(|slot| slot.item.as_minion())
        .unwrap()
        .card;
    let mut m = Minion::new(g.alloc_eid(), card);
    m.kw = Kw::NONE;
    m.shield_hits = 0;
    m.set_stats(3, 8);
    (g, m)
}

fn take(g: &mut Game) -> Vec<Effect> {
    let mut rows = vec![];
    g.observed_effects.drain(&mut |row| rows.push(row));
    rows
}

#[test]
fn shields_block_venom_and_immunity_emits_no_phantom_damage() {
    let (mut g, mut attacker) = setup();
    let mut target = attacker.clone();
    target.eid = g.alloc_eid();
    let (src, dst) = (attacker.eid, target.eid);
    attacker.give(Kw::VENOMOUS);
    target.give(Kw::DIVINE_SHIELD);
    target.shield_hits = 2;
    target.give(Kw::IMMUNE);
    g.observed_effects.begin();
    {
        let mut c = Ctx::new(
            &mut g,
            [vec![attacker], vec![target]],
            [Some(3), None],
            true,
        );
        assert_eq!(c.damage(src, dst, 2), 0);
        c.minion_mut(dst).unwrap().remove(Kw::IMMUNE);
        assert_eq!(c.damage(src, dst, 0), 0);
        assert_eq!(c.damage(src, dst, 2), 0);
        assert_eq!(c.damage(src, dst, 2), 0);
        assert!(c.minion(src).unwrap().has(Kw::VENOMOUS));
        assert_eq!(c.damage(src, dst, 2), 2);
    }
    let rows = take(&mut g);
    let [
        Effect::Minion(first),
        Effect::Minion(second),
        Effect::Minion(hit),
        Effect::Minion(spent),
    ] = rows.as_slice()
    else {
        panic!("{rows:?}")
    };
    assert_eq!((first.op, second.op), (MinionOp::Shield, MinionOp::Shield));
    assert_eq!(
        (
            first.before.shields,
            first.after.shields,
            second.after.shields
        ),
        (2, 1, 0)
    );
    assert_eq!(first.after, second.before);
    assert_eq!(second.after, hit.before);
    assert_eq!(
        (hit.op, hit.actor, hit.target),
        (MinionOp::Damage, src, dst)
    );
    assert_eq!((hit.phase, hit.seat), (Phase::Combat, None));
    assert_eq!(hit.before.health - hit.after.health, 2);
    assert!(hit.after.destroyed);
    assert_eq!(
        (spent.op, spent.target, spent.seat),
        (MinionOp::VenomSpent, src, Some(3))
    );
    assert_eq!(spent.before.keywords ^ spent.after.keywords, Kw::VENOMOUS.0);
}

#[test]
fn observe_decrease_temp_keyword_promotion_and_reversible_auras() {
    let (mut g, mut m) = setup();
    let id = m.eid;
    m.races = Races::UNDEAD;
    g.players[0].board = vec![m];
    g.with_recruit(0, |c| {
        c.g.observed_effects.begin();
        c.set_stats(id, 1, 2);
        c.set_stats(id, 1, 2);
        c.buff_temp(id, 3, 1);
        c.give_kw_temp(id, Kw::TAUNT);
        c.give_kw(id, Kw::TAUNT);
        c.give_kw(id, Kw::TAUNT);
        c.bump_player_stat(0, |s| s.undead_atk += 3);
        c.bump_player_stat(0, |_| {});
        c.bump_player_stat(0, |s| s.undead_atk -= 3);
    });
    let rows: Vec<_> = take(&mut g)
        .into_iter()
        .filter_map(|event| match event {
            Effect::Minion(row) if row.target == id => Some(row),
            _ => None,
        })
        .collect();
    assert_eq!(
        rows.iter().map(|r| r.op).collect::<Vec<_>>(),
        [
            MinionOp::SetStats,
            MinionOp::TempStats,
            MinionOp::TempKeyword,
            MinionOp::Keyword,
            MinionOp::Aura,
            MinionOp::Aura
        ]
    );
    assert!(rows.windows(2).all(|p| p[0].after == p[1].before));
    assert!(rows[0].after.maximum < rows[0].before.maximum);
    assert_eq!(rows[3].before.keywords, rows[3].after.keywords);
    assert_ne!(rows[3].before.temporary, rows[3].after.temporary);
    assert_eq!(rows[4].before, rows[5].after);
}

#[test]
fn same_entity_can_have_distinct_combat_and_reserve_writes() {
    let (mut g, mut m) = setup();
    m.races = Races::UNDEAD;
    let id = m.eid;
    g.players[3].board = vec![m.clone()];
    g.observed_effects.begin();
    {
        let mut c = Ctx::new(&mut g, [vec![m], vec![]], [Some(3), Some(2)], true);
        c.bump_player_stat(0, |s| s.undead_hp += 1);
    }
    let zones: Vec<_> = take(&mut g)
        .into_iter()
        .filter_map(|e| match e {
            Effect::Minion(row) if row.entity == id => Some((row.seat, row.zone)),
            _ => None,
        })
        .collect();
    assert_eq!(
        zones,
        [(Some(3), BuffZone::Board), (Some(3), BuffZone::Reserve)]
    );
}

#[test]
fn result_keeps_nominal_damage_separate_from_real_armor_and_rewind() {
    let (mut g, _) = setup();
    g.players[4].health = 30;
    g.players[4].armor = 1;
    g.players[4].practice_flags = 2;
    g.observed_effects.begin();
    let mut outcome = g.simulate_combat(2, Some(4), None);
    outcome.winner = 0;
    outcome.damage = 100;
    g.apply_combat_result(2, Some(4), outcome);
    let rows = take(&mut g);
    let [
        Effect::BattleStart(pair),
        Effect::Hero(hit),
        Effect::Hero(back),
        Effect::BattleEnd {
            battle,
            damage,
            winner,
        },
    ] = rows.as_slice()
    else {
        panic!("{rows:?}")
    };
    assert_eq!(pair, battle);
    assert_eq!((*winner, battle.left, battle.right), (0, 2, Some(4)));
    assert_eq!(
        (hit.phase, hit.op, hit.seat),
        (Phase::Result, HeroOp::HeroDamage, 4)
    );
    assert_eq!(
        (back.phase, back.op, back.seat),
        (Phase::Result, HeroOp::Rewind, 4)
    );
    assert_eq!(hit.after, back.before);
    assert_eq!(hit.before, back.after);
    assert!(*damage > 1 && *damage < 100);
    assert_eq!(hit.before, [30, 1]);
    assert_eq!(hit.after, [31 - damage, 0]);
    assert_eq!(g.last_combats.last().unwrap().damage, *damage);
}

#[test]
fn committed_outcomes_match_untraced_games_even_after_failed_publications() {
    for seed in [722, 780, 383063730, 1, 5] {
        let (mut watched, mut control) = (open(seed), open(seed));
        watched.set_tracing(true);
        let mut rounds = 0;
        for _ in 0..4096 {
            if control.game().unwrap().is_over() || !control.game().unwrap().players[0].alive {
                break;
            }
            let old = watched.snapshot().unwrap();
            let revision = old.revision;
            let previous = old.events.map(|e| e.to_vec());
            // Reject a whole policy step, including any fights it started.
            let failed: Option<()> =
                watched.transact(Command::Policy, Probe::default(), |_, _, _| None);
            assert!(failed.is_none());
            assert_eq!(watched.snapshot().unwrap().revision, revision);
            assert_eq!(watched.snapshot().unwrap().events, previous.as_deref());
            submit(&mut watched, Command::Policy).unwrap();
            submit(&mut control, Command::Policy).unwrap();
            same(&watched, &control);
            let g = control.game().unwrap();
            let events = watched.snapshot().unwrap().events.unwrap();
            let results = events
                .iter()
                .filter_map(|e| match e {
                    TraceEvent::Effect(Effect::BattleEnd {
                        battle,
                        winner,
                        damage,
                    }) => Some((battle.turn, battle.left, battle.right, *winner, *damage)),
                    _ => None,
                })
                .collect::<Vec<_>>();
            if !results.is_empty() {
                rounds += 1;
                let records = g
                    .last_combats
                    .iter()
                    .map(|r| (r.turn, r.a, r.b, r.winner as usize, r.damage))
                    .collect::<Vec<_>>();
                assert_eq!(results, records, "seed {seed} round {rounds}");
            }
        }
        let g = control.game().unwrap();
        assert!(rounds > 0 && (g.is_over() || !g.players[0].alive));
    }
}

#[test]
fn tavern_attack_keeps_the_offer_owner_and_surviving_slot() {
    use taverngym::state::{Item, ShopSlot};
    let (mut game, attacker) = setup();
    let mut offer = attacker.clone();
    offer.eid = game.alloc_eid();
    offer.set_stats(0, 9);
    let (src, sid) = (attacker.eid, offer.eid);
    game.players[2].board = vec![attacker];
    game.players[2].shop = vec![ShopSlot::new(sid, Item::Minion(offer))];
    game.observed_effects.begin();
    game.with_recruit(2, |c| c.tavern_attack(0, src, sid));
    let rows = take(&mut game);
    let hit = rows
        .iter()
        .find_map(|e| match e {
            Effect::Minion(row) if row.op == MinionOp::Damage && row.target == sid => Some(row),
            _ => None,
        })
        .unwrap();
    assert_eq!(
        (hit.seat, hit.phase, hit.zone),
        (Some(2), Phase::Recruit, BuffZone::Shop)
    );
    assert_eq!((hit.actor, hit.entity), (src, sid));
    let slot = &game.players[2].shop[0];
    assert_eq!(slot.sid, sid);
    assert_eq!(slot.item.as_minion().unwrap().hp, hit.after.health);
    assert_eq!(hit.after.health, 6);
    assert!(!rows.iter().any(|e| matches!(e, Effect::BattleStart(_))));
}
