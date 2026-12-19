//! Check each migrated callback even if the policy matrix never draws its card.
//! Here we exercise the effect body. The historic ABI suite covers registration,
//! target validation, hook scheduling and command order during actual games.
use super::{Game, Item, Minion, db, hint_checks};
use tavern_core::effect::Effect;
use taverngym::{
    cards::CardKind,
    content::compiled::{previews, probes},
    script::{FxT, Me, Shown, script},
};

const SOURCE: u32 = 900_001;
const TARGET: u32 = 900_002;

fn position(full: bool) -> (Game, Me) {
    let mut game = hint_checks::recruit();
    let body = db()
        .iter()
        .find(|d| d.is_minion() && d.normal.is_none() && script(d.cid).is_none())
        .unwrap()
        .cid;
    let spell = db()
        .iter()
        .find(|d| d.kind == CardKind::TavernSpell && d.tier > 0)
        .unwrap()
        .cid;
    let p = &mut game.players[0];
    p.stats.spell_atk = 3;
    p.stats.spell_hp = 7;
    p.stats.gem_atk = 1;
    p.stats.gem_hp = if full { i32::MAX } else { 2 };
    p.board = (0..if full { 7 } else { 2 })
        .map(|i| Minion::new(SOURCE + i, body))
        .collect();
    if full {
        game.with_recruit(0, |ctx| {
            for _ in 0..10 {
                ctx.add_to_hand(0, Item::spell(spell)).unwrap();
            }
        });
        assert_eq!(game.players[0].hand.len(), 10);
        assert_eq!(game.players[0].board.len(), 7);
    }
    let me = Me {
        side: 0,
        eid: SOURCE,
        card: spell,
        golden: false,
        opt: 0,
        pos: 0,
        data: 0,
    };
    (game, me)
}

#[test]
fn bound_previews_match_the_original_and_observed_target_delta() {
    let rows = previews();
    assert_eq!(rows.len(), 3);
    for (key, legacy) in rows {
        let card = db().id(key);
        let script = script(card).unwrap();
        for (atk, hp) in [(0, 0), (3, 7), (6, 2)] {
            let (mut game, mut me) = position(false);
            me.card = card;
            game.players[0].stats.spell_atk = atk;
            game.players[0].stats.spell_hp = hp;
            let shown = Shown {
                card,
                side: 0,
                golden: false,
                minion: None,
                data: 0,
            };
            let before = game.players[0].board[1].clone();
            let values = game.with_recruit(0, |ctx| {
                let values = script.shown.unwrap()(ctx, &shown);
                assert_eq!(values, legacy(ctx, &shown));
                script.spell.unwrap()(ctx, me, TARGET);
                values
            });
            let after = &game.players[0].board[1];
            assert_eq!(values[0], after.atk - before.atk);
            if values.len() == 2 {
                assert_eq!(values[1], after.hp - before.hp);
            }
        }
    }
}

fn apply(initial: &Game, me: Me, f: FxT) -> (serde_json::Value, Vec<Effect>) {
    let mut game = initial.clone();
    game.observed_effects.begin();
    game.with_recruit(0, |ctx| f(ctx, me, TARGET));
    let mut effects = Vec::new();
    game.observed_effects
        .drain(&mut |event| effects.push(event));
    (serde_json::to_value(game).unwrap(), effects)
}

#[test]
fn frozen_inputs_and_calls_match_the_original_expressions() {
    let (_, mut me) = position(false);
    let baseline = include_str!("../../../core/tests/reference.rules");
    for side in [0, 1] {
        me.side = side;
        let raw = taverngym::content::compiled::record::capture(me, TARGET);
        assert_eq!(raw.lines().count(), 126);
        assert_eq!(baseline.lines().count(), 126);
        for (slot, (old, saved)) in raw.lines().zip(baseline.lines()).enumerate() {
            assert!(old == saved, "frozen primitive mismatch at slot {slot}");
        }
    }
}

#[test]
fn every_migrated_callback_matches_its_prior_body() {
    let pairs = probes();
    assert_eq!(pairs.len(), 126);
    for full in [false, true] {
        let (initial, mut me) = position(full);
        let unchanged = apply(&initial, me, |_, _, _| {});
        for golden in [false, true] {
            me.golden = golden;
            for (slot, &(old, new)) in pairs.iter().enumerate() {
                let expected = apply(&initial, me, old);
                let actual = apply(&initial, me, new);
                let case = format!("slot {slot}, golden {golden}, full {full}");
                if !full {
                    assert!(expected != unchanged, "vacuous case at {case}");
                }
                // Keep fixture strings and state dumps out of the test output.
                assert!(expected.0 == actual.0, "state mismatch at {case}");
                assert!(expected.1 == actual.1, "event mismatch at {case}");
            }
        }
    }
}
