//! Check each migrated callback even if the policy matrix never draws its card.
//! Here we exercise the effect body. The historic ABI suite covers registration,
//! target validation, hook scheduling and command order during actual games.
use super::{Game, Item, Minion, db, hint_checks};
use tavern_core::effect::Effect;
use taverngym::{
    cards::CardKind,
    content::compiled::{
        OfferFixture, attack_shield_slots, golden_creation_card, golden_creation_slots,
        offer_fixture, power_slots, previews, probes,
    },
    script::{FxT, Me, Shown, script},
    state::{HeroPowerState, Pending},
};

const SOURCE: u32 = 900_001;
const TARGET: u32 = 900_002;

#[test]
fn last_tavern_spell_copies_keep_the_instance_parameter() {
    use taverngym::content::{is_tavern_spell, is_tavern_spell_instance};

    let spell = db().iter().find(|d| is_tavern_spell(d.cid)).unwrap().cid;
    let special = db()
        .iter()
        .find(|d| !is_tavern_spell(d.cid) && is_tavern_spell_instance(d.cid, 4))
        .unwrap()
        .cid;
    let pairs: Vec<_> = taverngym::content::compiled::hand_copy_probes()
        .into_iter()
        .filter(|&(op, _, _)| op == "last_tavern_spell")
        .collect();
    assert_eq!(pairs.len(), 3);
    for (_, old, new) in pairs {
        for full in [false, true] {
            for golden in [false, true] {
                for (last, data, eligible) in [
                    (None, 0, false),
                    (Some(spell), 17, true),
                    (Some(special), 4, true),
                    (Some(special), 0, false),
                ] {
                    let (mut game, mut me) = position(full);
                    me.golden = golden;
                    let player = &mut game.players[0];
                    player.stats.last_spell_cast = last;
                    player.stats.last_spell_cast_data = data;
                    let size = player.hand.len();
                    assert!(apply(&game, me, old) == apply(&game, me, new));
                    game.with_recruit(0, |ctx| new(ctx, me, TARGET));
                    let copies = &game.players[0].hand[size..];
                    assert_eq!(!copies.is_empty(), eligible && !full);
                    for entry in copies {
                        assert!(matches!(entry.item, Item::Spell { card, data: value }
                            if Some(card) == last && value == data));
                    }
                }
            }
        }
    }
}

#[test]
fn hand_copy_uses_the_source_instance_and_leaves_missing_sources_alone() {
    let pairs: Vec<_> = taverngym::content::compiled::hand_copy_probes()
        .into_iter()
        .filter(|&(op, _, _)| op == "copy_hand")
        .collect();
    assert_eq!(pairs.len(), 1);
    for (_, old, new) in pairs {
        for full in [false, true] {
            let (mut game, me) = position(full);
            if full {
                game.players[0].hand.pop();
            }
            let eid = game.with_recruit(0, |ctx| {
                ctx.add_to_hand(
                    0,
                    Item::Spell {
                        card: me.card,
                        data: 37,
                    },
                )
                .unwrap()
            });
            let source = Me { eid, ..me };
            let missing = Me { eid: 0, ..me };
            let unchanged = apply(&game, missing, |_, _, _| {});
            assert!(apply(&game, missing, old) == unchanged);
            assert!(apply(&game, missing, new) == unchanged);
            assert!(apply(&game, source, old) == apply(&game, source, new));
            let size = game.players[0].hand.len();
            game.with_recruit(0, |ctx| new(ctx, source, TARGET));
            let copies = &game.players[0].hand[size..];
            assert_eq!(copies.len(), usize::from(!full));
            for entry in copies {
                assert_ne!(entry.hid, eid);
                assert!(matches!(entry.item, Item::Spell { card, data: 37 } if card == me.card));
            }
        }
    }
}

#[test]
fn left_hand_copy_fires_on_schedule_and_preserves_reward_tier() {
    let pairs: Vec<_> = taverngym::content::compiled::hand_copy_probes()
        .into_iter()
        .filter(|&(op, _, _)| op == "copy_left_hand")
        .collect();
    assert_eq!(pairs.len(), 1);
    let reward = db().id(taverngym::recruit::TRIPLE_REWARD);
    let spell = position(false).1.card;
    for (_, old, new) in pairs {
        for golden in [false, true] {
            for (card, data, copied) in [(None, 0, 0), (Some(reward), 4, 4), (Some(spell), 29, 0)] {
                let (mut game, mut me) = position(false);
                me.golden = golden;
                game.turn = 5;
                if let Some(card) = card {
                    game.with_recruit(0, |ctx| {
                        ctx.add_to_hand(0, Item::Spell { card, data }).unwrap();
                    });
                }
                for due in [golden, true] {
                    let size = game.players[0].hand.len();
                    assert!(apply(&game, me, old) == apply(&game, me, new));
                    game.with_recruit(0, |ctx| new(ctx, me, TARGET));
                    let copies = &game.players[0].hand[size..];
                    assert_eq!(copies.len(), usize::from(due && card.is_some()));
                    for entry in copies {
                        assert!(matches!(entry.item, Item::Spell { card: id, data: value }
                            if Some(id) == card && value == copied));
                    }
                    game.turn += 1;
                }
            }
        }
    }
}

#[test]
fn lockbox_grants_advances_the_first_and_opens_into_a_golden_minion() {
    use taverngym::content::{ESCAPEE_PORTRAIT, LOCKBOX, LOCKBOX_TURNS};

    let card = db().id(LOCKBOX);
    let tribal = db()
        .iter()
        .find(|d| {
            d.is_minion()
                && d.normal.is_none()
                && d.golden.is_some_and(|gold| gold != d.cid)
                && !d.races.is_none()
                && (1..=4).contains(&d.tier)
        })
        .unwrap()
        .cid;
    let pairs: Vec<_> = taverngym::content::compiled::hand_copy_probes()
        .into_iter()
        .filter(|&(op, _, _)| op == "lockbox")
        .collect();
    assert_eq!(pairs.len(), 4);
    for (_, old, new) in pairs {
        for golden in [false, true] {
            for (starting, portraits) in [(None, 0), (None, 1), (Some(1), 0), (Some(4), 0)] {
                let (initial, mut me) = position(false);
                let mut game = initial;
                game.players[0].tier = 4;
                game.universe = vec![tribal];
                game.uidx = Default::default();
                me.golden = golden;
                let portrait = db().id(ESCAPEE_PORTRAIT);
                game.players[0]
                    .trinkets
                    .extend(std::iter::repeat_n(portrait, portraits));
                if let Some(data) = starting {
                    game.with_recruit(0, |ctx| {
                        ctx.add_to_hand(0, Item::Spell { card, data }).unwrap();
                        ctx.add_to_hand(0, Item::Spell { card, data: 8 }).unwrap();
                    });
                }
                assert!(apply(&game, me, old) == apply(&game, me, new));
                game.with_recruit(0, |ctx| new(ctx, me, TARGET));
                let hand = &game.players[0].hand;
                match starting {
                    None => assert!(matches!(hand[0].item, Item::Spell { card: id, data }
                        if id == card && data == LOCKBOX_TURNS - portraits as i32)),
                    Some(1) => assert!(matches!(&hand[1].item, Item::Minion(m)
                        if m.golden && m.triple_reward)),
                    Some(_) => assert!(matches!(hand[0].item, Item::Spell { card: id, data }
                        if id == card && (2..=3).contains(&data))),
                }
                if starting.is_some() {
                    let second = usize::from(starting != Some(1));
                    assert!(
                        matches!(hand[second].item, Item::Spell { card: id, data: 8 }
                        if id == card)
                    );
                }
            }
        }
        let (full, me) = position(true);
        assert!(apply(&full, me, old) == apply(&full, me, new));
    }
}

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
    // Make a reset observable, and grant the shield to a shieldless body.
    p.board[0].counter = 99;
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

// Ensure every tier/race predicate and Choose One has a positive candidate.
fn draw_position(initial: &Game) -> Game {
    use taverngym::types::{Mech, Races};

    let mut game = initial.clone();
    game.players[0].tier = 4;
    for (tier, race, choose_one) in [
        (1, Races::NONE, false),
        (4, Races::NONE, false),
        (6, Races::NONE, false),
        (3, Races::BEAST, false),
        (3, Races::DEMON, false),
        (3, Races::MECH, false),
        (4, Races::NONE, true),
    ] {
        let card = db()
            .iter()
            .find(|d| {
                d.is_minion()
                    && d.normal.is_none()
                    && (d.tier == tier || choose_one && (1..=4).contains(&d.tier))
                    && (race == Races::NONE || d.races.intersects(race))
                    && (!choose_one || d.mech.has(Mech::CHOOSE_ONE))
            })
            .expect("draw fixture requires an eligible catalog minion")
            .cid;
        if !game.universe.contains(&card) {
            game.universe.push(card);
        }
        if game.pool.get(card) < 4 {
            game.pool.put(card, 4 - game.pool.get(card));
        }
    }
    for cost in [1, 2] {
        let card = db()
            .iter()
            .find(|d| {
                d.kind == CardKind::TavernSpell && (1..=4).contains(&d.tier) && d.cost == cost
            })
            .expect("draw fixture requires an eligible catalog spell")
            .cid;
        if !game.spell_universe.contains(&card) {
            game.spell_universe.push(card);
        }
    }
    game.uidx = Default::default();
    game
}

#[test]
fn bound_previews_match_the_original_and_observed_target_delta() {
    let rows = previews();
    assert_eq!(rows.len(), 5);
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
            // Learn the single-stat axis from the *old* preview alone.
            // A health-only spell can still add attack via a tavern aura.
            let delta = (after.atk - before.atk, after.hp - before.hp);
            game.players[0].stats.spell_hp += 1;
            let changed = game.with_recruit(0, |ctx| legacy(ctx, &shown));
            let hp_only = values.len() == 1 && values != changed;
            assert_eq!(values[0], if hp_only { delta.1 } else { delta.0 });
            if values.len() == 2 {
                assert_eq!(values[1], delta.1);
            }
        }
    }
}

fn apply(initial: &Game, me: Me, f: FxT) -> (serde_json::Value, Vec<Effect>) {
    apply_phase(initial, me, f, false)
}

fn apply_phase(initial: &Game, me: Me, f: FxT, combat: bool) -> (serde_json::Value, Vec<Effect>) {
    apply_to(initial, me, f, combat, TARGET)
}

fn apply_to(
    initial: &Game,
    me: Me,
    f: FxT,
    combat: bool,
    target: u32,
) -> (serde_json::Value, Vec<Effect>) {
    let mut game = initial.clone();
    game.observed_effects.begin();
    game.with_recruit(0, |ctx| {
        let previous = ctx.combat;
        if combat {
            ctx.combat = true;
        }
        f(ctx, me, target);
        ctx.combat = previous;
    });
    let mut effects = Vec::new();
    game.observed_effects
        .drain(&mut |event| effects.push(event));
    (serde_json::to_value(game).unwrap(), effects)
}

#[test]
fn consume_callbacks_match_with_targets_board_edges_and_depleted_shop() {
    use tavern_core::rule::ConsumeEater;
    use taverngym::{
        content::compiled::consume_slots,
        state::ShopSlot,
        types::{Kw, Races},
    };

    let cases = consume_slots();
    assert_eq!(cases.len(), 10);
    let (mut initial, me) = position(false);
    let body = initial.players[0].board[0].card;
    let mut middle = Minion::new(TARGET + 1, body);
    middle.races = Races::BEAST;
    initial.players[0].board.insert(1, middle);
    initial.players[0].board[0].races = Races::DEMON;
    initial.players[0].board[2].races = Races::DEMON;
    initial.players[0].shop = vec![ShopSlot::new(TARGET + 10, Item::spell(me.card))];
    let mut stocked = initial.clone();
    for offset in 0..3 {
        let mut stock = Minion::new(TARGET + 20 + offset, body);
        stock.atk = 2 + offset as i32;
        stock.give(Kw::TAUNT);
        stocked.players[0]
            .shop
            .push(ShopSlot::new(stock.eid, Item::Minion(stock)));
    }
    let mut lone = stocked.clone();
    lone.players[0].board.truncate(1);
    let mut no_demons = stocked.clone();
    for minion in &mut no_demons.players[0].board {
        minion.races = Races::BEAST;
    }
    let noop = |_: &mut taverngym::engine::Ctx, _: Me, _: u32| {};
    let pairs = probes();
    for (slot, eater) in cases {
        let (old, new) = pairs[slot];
        for golden in [false, true] {
            let me = Me { golden, ..me };
            let expected = apply(&stocked, me, old);
            assert!(
                expected != apply(&stocked, me, noop),
                "{eater:?} never consumed"
            );
            assert!(
                expected == apply(&stocked, me, new),
                "{eater:?} changed stocked state"
            );
            let empty = apply(&initial, me, noop);
            assert!(empty == apply(&initial, me, old));
            assert!(empty == apply(&initial, me, new));

            match eater {
                ConsumeEater::Demons | ConsumeEater::OtherDemons => {
                    let empty = apply(&no_demons, me, noop);
                    assert!(empty == apply(&no_demons, me, old));
                    assert!(empty == apply(&no_demons, me, new));
                }
                ConsumeEater::Edges => {
                    assert!(apply(&lone, me, old) == apply(&lone, me, new));
                }
                ConsumeEater::ChosenIfSet => {
                    let absent = apply_to(&stocked, me, noop, false, 0);
                    assert!(absent == apply_to(&stocked, me, old, false, 0));
                    assert!(absent == apply_to(&stocked, me, new, false, 0));
                }
                _ => {}
            }
        }
    }
}

fn set_combat_stats(game: &mut Game) {
    use taverngym::types::Races;
    for (index, minion) in game.players[0].board.iter_mut().enumerate() {
        let offset = index as i32;
        minion.atk = 5 + offset;
        minion.hp = 10 + offset;
        minion.max_hp = 18 + offset;
        minion.pbonus_atk = 2;
        minion.counter = 2 + offset;
        minion.races = if index % 3 == 2 {
            Races::BEAST
        } else {
            Races::ELEMENTAL
        };
    }
}

#[test]
fn combat_stat_buffs_match_with_edges_counters_and_missing_sources() {
    use taverngym::content::compiled::combat_buff_probe_slots;

    let slots = combat_buff_probe_slots();
    assert_eq!(slots.len(), 9);
    let pairs = probes();
    let (mut game, me) = position(true);
    set_combat_stats(&mut game);
    for golden in [false, true] {
        for slot in slots.iter().copied() {
            let (old, new) = pairs[slot];
            for eid in [SOURCE, SOURCE + 3, SOURCE + 6, SOURCE + 7] {
                let me = Me { golden, eid, ..me };
                let expected = apply_phase(&game, me, old, true);
                assert_eq!(expected, apply_phase(&game, me, new, true), "slot {slot}");
                if eid == SOURCE + 3 {
                    assert_ne!(
                        expected,
                        apply_phase(&game, me, |_, _, _| {}, true),
                        "slot {slot}"
                    );
                }
            }
        }
    }
}

#[test]
fn linked_callbacks_follow_all_sources_and_skip_missing_links() {
    let pairs = probes();
    let links = taverngym::content::compiled::linked_sources();
    assert_eq!(links.len(), 3);
    assert_eq!(links.iter().map(|(_, keys)| keys.len()).sum::<usize>(), 11);
    for full in [false, true] {
        let (game, me) = position(full);
        assert!(db().get(me.card).reward_card.is_none() && db().get(me.card).spellcraft.is_none());
        for &(slot, keys) in links {
            let (old, new) = pairs[slot];
            for combat in [false, true] {
                let empty = apply_phase(&game, me, |_, _, _| {}, combat);
                assert!(empty == apply_phase(&game, me, old, combat));
                assert!(empty == apply_phase(&game, me, new, combat));
                for &key in keys {
                    let source = Me {
                        card: db().id(key),
                        ..me
                    };
                    let prior = apply_phase(&game, source, old, combat);
                    if !full && !combat {
                        assert!(prior != empty, "missing linked reward at {slot}");
                    }
                    assert!(
                        prior == apply_phase(&game, source, new, combat),
                        "linked mismatch at {slot}"
                    );
                }
            }
        }
    }
}

#[test]
fn frozen_inputs_and_calls_match_the_original_expressions() {
    let (_, mut me) = position(false);
    let baseline = include_str!("../../../core/tests/reference.rules");
    for side in [0, 1] {
        me.side = side;
        let raw = taverngym::content::compiled::record::capture(me, TARGET);
        assert_eq!(raw.lines().count(), 437);
        assert_eq!(baseline.lines().count(), 437);
        for (slot, (old, saved)) in raw.lines().zip(baseline.lines()).enumerate() {
            assert!(old == saved, "frozen primitive mismatch at slot {slot}");
        }
    }
}

fn with_power_source(initial: &Game, mut me: Me, present: bool) -> (Game, Me) {
    let mut game = initial.clone();
    let mut cards = db()
        .iter()
        .filter(|d| d.kind == CardKind::HeroPower && script(d.cid).is_none());
    let decoy = cards.next().unwrap().cid;
    me.card = cards.find(|d| d.cid != decoy).unwrap().cid;
    let powers = &mut game.players[me.side].powers;
    *powers = vec![HeroPowerState::new(decoy)];
    if present {
        let mut source = HeroPowerState::new(me.card);
        source.counter = 43;
        source.memory = vec![decoy, me.card];
        powers.push(source);
    }
    (game, me)
}

fn shop_position(initial: &Game, me: Me) -> Game {
    use taverngym::{engine::UniverseIndex, state::Pool, types::Races};

    let mut game = initial.clone();
    game.universe = db()
        .iter()
        .filter(|d| d.is_minion() && d.normal.is_none() && (1..=7).contains(&d.tier))
        .map(|d| d.cid)
        .collect();
    game.uidx = UniverseIndex::build(&game.universe);
    game.pool = Pool::empty();
    for &card in &game.universe {
        game.pool.put(card, 8);
    }
    game.players[0].tier = 3;
    game.with_recruit(0, |c| {
        c.set_card_data(me.side, me.card, i32::from(Races::PIRATE.0))
    });
    game
}

fn check_shop_edges(initial: &Game, me: Me, old: FxT, new: FxT) {
    use taverngym::{state::ShopSlot, types::Races};

    let mut game = shop_position(initial, me);
    let body = game.players[0].board[0].card;
    let minion = Minion::new(TARGET + 10, body);
    let mut slot = ShopSlot::new(minion.eid, Item::Minion(minion));
    game.cfg.shop_max_cards = 1;
    for frozen in [false, true] {
        slot.frozen = frozen;
        slot.filled = !frozen;
        game.players[0].shop = vec![slot.clone()];
        let legacy = apply(&game, me, old);
        let actual = apply(&game, me, new);
        assert!(legacy == actual, "shop capacity or freezing changed");
    }
    for &(tier, tier7, counter) in &[
        (5, false, 0),
        (6, false, i32::MAX),
        (6, true, i32::MAX),
        (7, true, i32::MIN),
    ] {
        game.players[0].shop.clear();
        game.cfg.shop_max_cards = 7;
        game.players[0].tier = tier;
        game.players[0].tier7 = tier7;
        game.players[0].board[0].counter = counter;
        game.with_recruit(0, |c| {
            c.set_card_data(me.side, me.card, i32::from(Races::ELEMENTAL.0))
        });
        let legacy = apply(&game, me, old);
        let actual = apply(&game, me, new);
        assert!(legacy == actual, "shop tier or grant bonus changed");
    }
    slot.frozen = false;
    slot.filled = true;
    game.players[0].shop = vec![slot];
    game.pool.counts.fill(0);
    let unchanged = apply(&game, me, |_, _, _| {});
    let legacy = apply(&game, me, old);
    let actual = apply(&game, me, new);
    assert!(
        legacy == unchanged && actual == unchanged,
        "depleted shop draw changed the state"
    );
}

fn target_edit_position(initial: &Game, me: Me, old: FxT, deathrattle: bool) -> Game {
    let mut game = initial.clone();
    if !deathrattle {
        let card = db()
            .iter()
            .find(|card| card.is_minion() && card.golden.is_some() && script(card.cid).is_none())
            .expect("target edit fixture needs a plain minion with a golden version");
        let mut target = Minion::new(TARGET, card.cid);
        target.remove(taverngym::types::Kw::TAUNT);
        game.players[me.side].board[1] = target;
        return game;
    }
    for card in db().iter().filter(|card| {
        card.is_minion()
            && card.normal.is_none()
            && script(card.cid).is_some_and(|script| script.deathrattle.is_some())
    }) {
        game.players[me.side].board[1] = Minion::new(TARGET, card.cid);
        if apply(&game, me, old) != apply(&game, me, |_, _, _| {}) {
            return game;
        }
    }
    assert_eq!(initial.players[me.side].board.len(), 7);
    game
}

fn callback_position(initial: &Game, mut me: Me, slot: usize, full: bool) -> (Game, Me) {
    if let Some((_, keys)) = taverngym::content::compiled::linked_sources()
        .iter()
        .find(|(id, _)| *id == slot)
    {
        me.card = db().id(keys[0]);
    }
    if power_slots().iter().any(|&(id, _)| id == slot) {
        return with_power_source(initial, me, true);
    }
    if taverngym::content::compiled::draw_slots().contains(&slot) {
        return (draw_position(initial), me);
    }
    if taverngym::content::compiled::shop_probe_slots().contains(&slot) {
        return (shop_position(initial, me), me);
    }
    let mut game = initial.clone();
    if taverngym::content::compiled::combat_buff_probe_slots().contains(&slot) {
        set_combat_stats(&mut game);
    }
    if taverngym::content::compiled::consume_slots()
        .iter()
        .any(|&(index, _)| index == slot)
    {
        use taverngym::{state::ShopSlot, types::Races};
        let player = &mut game.players[me.side];
        player.board[0].races = Races::DEMON;
        player.board[1].races = Races::DEMON;
        let mut stock = player.board[0].clone();
        stock.eid = TARGET + 105;
        stock.atk = 6;
        player.shop = vec![ShopSlot::new(stock.eid, Item::Minion(stock))];
    }
    match taverngym::content::compiled::hand_copy_kind(slot) {
        Some("last_tavern_spell") => {
            let stats = &mut game.players[me.side].stats;
            stats.last_spell_cast = Some(me.card);
            stats.last_spell_cast_data = 17;
        }
        Some("copy_left_hand" | "copy_hand") => {
            let eid = if full {
                game.players[me.side].hand[0].hid
            } else {
                game.with_recruit(me.side, |ctx| {
                    ctx.add_to_hand(
                        me.side,
                        Item::Spell {
                            card: me.card,
                            data: 37,
                        },
                    )
                    .unwrap()
                })
            };
            if taverngym::content::compiled::hand_copy_kind(slot) == Some("copy_hand") {
                me.eid = eid;
            } else {
                game.turn = 5;
                game.players[me.side].board[0].cycle_turn = 4;
                game.players[me.side].board[0].cycle = 1;
            }
        }
        _ => {}
    }
    match offer_fixture(slot) {
        Some(OfferFixture::SourcePower) => return with_power_source(initial, me, true),
        Some(OfferFixture::Discover) => {
            game = draw_position(initial);
            let spell = db()
                .iter()
                .find(|d| d.kind == CardKind::TavernSpell && d.tier == 4)
                .expect("discover fixture requires a tier-four spell")
                .cid;
            game.spell_universe = vec![spell];
        }
        Some(OfferFixture::Eclipse { greater }) => {
            let kind = if greater {
                CardKind::TrinketGreater
            } else {
                CardKind::TrinketLesser
            };
            let option = db()
                .iter()
                .find(|d| {
                    d.kind == kind
                        && (1..=4).contains(&d.cost)
                        && !taverngym::content::is_eclipse(d.cid)
                        && game.trinket_eligible(me.side, d.cid)
                })
                .expect("Eclipse fixture requires an affordable eligible trinket");
            game.players[me.side].gold = option.cost;
            game.cfg.trinket_choices = 1;
            game.trinket_universe = vec![option.cid];
        }
        Some(OfferFixture::FixedPower { .. }) | None => {}
    }
    if let Some((_, threshold)) = attack_shield_slots()
        .into_iter()
        .find(|&(id, _)| slot == id)
    {
        let m = &mut game.players[me.side].board[0];
        m.atk = threshold;
        m.kw = taverngym::types::Kw::NONE;
        m.bonus_kw = taverngym::types::Kw::NONE;
        m.shield_max = 3;
        m.shield_hits = 0;
    }
    if golden_creation_slots().contains(&slot) {
        let mut m = Minion::new(me.eid, golden_creation_card(me.golden));
        m.triple_reward = true;
        game.players[me.side].board[0] = m;
    }
    if taverngym::content::compiled::card_data_slots()
        .iter()
        .any(|&(index, _)| index == slot)
    {
        game.with_recruit(0, |ctx| {
            ctx.set_card_data(me.side, me.card, if full { 1_500_000_000 } else { 3 })
        });
    }
    if taverngym::content::compiled::timewarp_slots().contains(&slot) {
        game.cfg.content = taverngym::config::ContentMode::AllVanilla;
        game.cfg.timewarp_type_min = [0, 0];
        game.lobby_races = taverngym::types::Races::ALL;
        for minion in &mut game.players[me.side].board {
            minion.races = taverngym::types::Races::ALL;
        }
    }
    if taverngym::content::compiled::target_sequence_slots().contains(&slot) {
        use taverngym::types::Kw;

        let target = &mut game.players[me.side].board[1];
        target.kw = Kw::NONE;
        target.bonus_kw = Kw::NONE;
    }
    let board_slots = taverngym::content::compiled::board_probe_slots();
    if let Some(&(_, filtered)) = board_slots.iter().find(|&&(index, _)| index == slot) {
        use taverngym::types::Races;

        let player = &mut game.players[0];
        if filtered {
            player.board[0].races = Races::DRAGON;
            player.board[1].races = Races::DRAGON;
            for minion in &mut player.board[2..] {
                minion.races = Races::NONE;
            }
        } else {
            player.stats.golden_played = if full { i32::MAX - 1 } else { 3 };
        }
    }
    if taverngym::content::compiled::shop_stats_slots().contains(&slot) {
        use taverngym::{state::ShopSlot, types::Races};

        let player = &mut game.players[me.side];
        player.stats.spell_atk = 5;
        player.stats.spell_hp = 9;
        if full {
            player.stats.tavern_atk = i32::MAX - 1;
            player.stats.tavern_elemental_atk = i32::MAX - 1;
        }
        let mut elemental = player.board[0].clone();
        elemental.eid += 100;
        elemental.races = Races::ELEMENTAL;
        let mut other = player.board[1].clone();
        other.eid += 100;
        other.races = Races::DRAGON;
        player.shop = vec![
            ShopSlot::new(other.eid, Item::Minion(other)),
            ShopSlot::new(TARGET + 120, Item::spell(me.card)),
            ShopSlot::new(elemental.eid, Item::Minion(elemental)),
        ];
    }
    (game, me)
}

#[test]
fn offer_callbacks_cover_unavailable_choices_and_missing_power_source() {
    let (initial, me) = position(false);
    let mut checked = [false; 4];
    for (slot, (old, new)) in probes().into_iter().enumerate() {
        let Some(fixture) = offer_fixture(slot) else {
            continue;
        };
        let (mut game, mut source) = callback_position(&initial, me, slot, false);
        let mut offered = game.clone();
        offered.with_recruit(source.side, |ctx| old(ctx, source, TARGET));
        let pending = &offered.players[source.side].pending;
        match fixture {
            OfferFixture::Eclipse { .. } => assert!(matches!(
                pending.last(),
                Some(Pending::Trinket { options, free: false, replace: Some(_) })
                    if options.len() == 1
            )),
            OfferFixture::Discover => assert!(matches!(
                pending.last(),
                Some(Pending::Discover { options, source: card })
                    if !options.is_empty() && *card == source.card
            )),
            OfferFixture::SourcePower => assert!(matches!(
                pending.last(),
                Some(Pending::HeroPowerChoice { options, slot: 1 }) if !options.is_empty()
            )),
            OfferFixture::FixedPower { slot } => assert!(matches!(
                pending.last(),
                Some(Pending::HeroPowerChoice { options, slot: actual })
                    if !options.is_empty() && *actual == slot
            )),
        }
        assert!(apply(&game, source, old) == apply(&game, source, new));
        match fixture {
            OfferFixture::Eclipse { greater } => {
                checked[0] = true;
                let kind = if greater {
                    CardKind::TrinketGreater
                } else {
                    CardKind::TrinketLesser
                };
                source.card = db()
                    .iter()
                    .find(|d| d.kind == kind && taverngym::content::is_eclipse(d.cid))
                    .expect("Eclipse fixture requires the original trinket kind")
                    .cid;
                let mut offered = game.clone();
                offered.with_recruit(source.side, |ctx| old(ctx, source, TARGET));
                assert!(matches!(
                    offered.players[source.side].pending.last(),
                    Some(Pending::Trinket { options, free: false, replace: Some(card) })
                        if options.len() == 1 && *card == source.card
                ));
                assert!(apply(&game, source, old) == apply(&game, source, new));
                game.players[source.side].gold = 0;
            }
            OfferFixture::Discover => {
                checked[1] = true;
                game.universe.clear();
                game.spell_universe.clear();
                game.uidx = Default::default();
            }
            OfferFixture::SourcePower => {
                checked[2] = true;
                (game, source) = with_power_source(&initial, me, false);
            }
            OfferFixture::FixedPower { .. } => {
                checked[3] = true;
                continue;
            }
        }
        let mut offered = game.clone();
        offered.with_recruit(source.side, |ctx| old(ctx, source, TARGET));
        let pending = &offered.players[source.side].pending;
        match fixture {
            OfferFixture::SourcePower => assert!(matches!(
                pending.last(),
                Some(Pending::HeroPowerChoice { options, slot: 0 }) if !options.is_empty()
            )),
            _ => assert!(pending.is_empty()),
        }
        assert!(apply(&game, source, old) == apply(&game, source, new));
    }
    assert_eq!(checked, [true; 4]);
}

#[test]
fn creation_attack_shield_matches_below_at_and_above_the_boundary() {
    use taverngym::types::Kw;

    let slots = attack_shield_slots();
    assert!(!slots.is_empty());
    let probes = probes();
    for (slot, threshold) in slots {
        let (old, new) = probes[slot];
        for golden in [false, true] {
            let (initial, mut me) = position(false);
            me.golden = golden;
            let (mut game, me) = callback_position(&initial, me, slot, false);
            for atk in [threshold - 1, threshold, threshold + 1] {
                game.players[me.side].board[0].atk = atk;
                let unchanged = apply(&game, me, |_, _, _| {});
                let expected = apply(&game, me, old);
                assert_eq!(expected != unchanged, atk >= threshold);
                assert!(
                    expected == apply(&game, me, new),
                    "creation boundary mismatch at slot {slot}"
                );
                let mut observed = game.clone();
                observed.with_recruit(me.side, |c| old(c, me, TARGET));
                let m = &observed.players[me.side].board[0];
                assert_eq!(m.has(Kw::DIVINE_SHIELD), atk >= threshold);
                assert_eq!(m.shield_hits, if atk >= threshold { 3 } else { 0 });
            }
        }
    }
}

#[test]
fn golden_creation_upgrades_the_normal_form_and_always_clears_the_reward() {
    let slots = golden_creation_slots();
    assert!(!slots.is_empty());
    let probes = probes();
    for slot in slots {
        let (old, new) = probes[slot];
        for golden in [false, true] {
            let (initial, mut me) = position(false);
            me.golden = golden;
            let (game, me) = callback_position(&initial, me, slot, false);
            let before = &game.players[me.side].board[0];
            let expected = apply(&game, me, old);
            assert!(
                expected == apply(&game, me, new),
                "golden creation mismatch at slot {slot}"
            );
            let mut observed = game.clone();
            observed.with_recruit(me.side, |c| old(c, me, TARGET));
            let after = &observed.players[me.side].board[0];
            assert!(after.golden && !after.triple_reward);
            assert_eq!(before.card == after.card, golden);
            assert_eq!(before.atk < after.atk, !golden);
        }
    }
}

#[test]
fn every_migrated_callback_matches_its_prior_body() {
    assert_eq!(taverngym::content::compiled::shop_probe_slots().len(), 9);
    assert_eq!(taverngym::content::compiled::board_probe_slots().len(), 5);
    assert_eq!(taverngym::content::compiled::draw_slots().len(), 24);
    let pairs = probes();
    let target_edits = taverngym::content::compiled::target_edit_slots();
    assert_eq!(pairs.len(), 437);
    let combat_slots = taverngym::content::compiled::combat_buff_probe_slots();
    for full in [false, true] {
        let (initial, mut me) = position(full);
        for golden in [false, true] {
            me.golden = golden;
            for (slot, &(old, new)) in pairs.iter().enumerate() {
                let (mut initial, me) = callback_position(&initial, me, slot, full);
                if let Some(&(_, deathrattle)) = target_edits.iter().find(|&&(id, _)| id == slot) {
                    initial = target_edit_position(&initial, me, old, deathrattle);
                }
                let combat = combat_slots.contains(&slot);
                let unchanged = apply_phase(&initial, me, |_, _, _| {}, combat);
                let expected = apply_phase(&initial, me, old, combat);
                let actual = apply_phase(&initial, me, new, combat);
                if taverngym::content::compiled::timewarp_slots().contains(&slot) {
                    let mut offered = initial.clone();
                    offered.with_recruit(me.side, |ctx| old(ctx, me, TARGET));
                    assert!(
                        offered.players[me.side]
                            .pending
                            .iter()
                            .any(|pending| matches!(
                                pending,
                                taverngym::state::Pending::Discover { source, options }
                                    if *source == me.card && !options.is_empty()
                            )),
                        "timewarp fixture must offer at least one real candidate at {slot}"
                    );
                }
                if !full && taverngym::content::compiled::shop_probe_slots().contains(&slot) {
                    check_shop_edges(&initial, me, old, new);
                }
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

#[test]
fn targeted_edits_match_with_taunt_and_without_a_target() {
    use taverngym::types::Kw;

    let (mut game, mut me) = position(false);
    let pairs = probes();
    let slots = taverngym::content::compiled::target_edit_slots();
    assert!(!slots.is_empty());
    game = target_edit_position(&game, me, |_, _, _| {}, false);
    game.players[me.side].board[1].give(Kw::TAUNT);
    let mut absent = game.clone();
    absent.players[me.side].board.pop();
    for golden in [false, true] {
        me.golden = golden;
        for &(slot, deathrattle) in &slots {
            let (old, new) = pairs[slot];
            let expected = apply(&game, me, old);
            assert!(expected == apply(&game, me, new), "taunt case at {slot}");
            let unchanged = apply(&absent, me, |_, _, _| {});
            assert!(
                apply(&absent, me, old) == unchanged && apply(&absent, me, new) == unchanged,
                "missing target at {slot}"
            );
            if deathrattle {
                assert!(expected == apply(&game, me, |_, _, _| {}));
            } else {
                assert!(expected != apply(&game, me, |_, _, _| {}));
            }
        }
    }
}

#[test]
fn player_stat_callbacks_match_in_each_phase_and_at_board_capacity() {
    use taverngym::{content::compiled::player_stat_slots, types::Races};

    let pairs = probes();
    let slots = player_stat_slots();
    assert!(!slots.is_empty());
    for board_size in [2, 6, 7] {
        let (mut initial, mut me) = position(board_size > 2);
        let player = &mut initial.players[me.side];
        player.board.truncate(board_size);
        player.board[1].races = Races::UNDEAD;
        player.stats.undead_atk = 3;
        player.stats.beetle_atk = 7;
        player.stats.beetle_hp = 5;
        for golden in [false, true] {
            me.golden = golden;
            for combat in [false, true] {
                let unchanged = apply_phase(&initial, me, |_, _, _| {}, combat);
                for &(slot, _) in &slots {
                    let (old, new) = pairs[slot];
                    let expected = apply_phase(&initial, me, old, combat);
                    assert!(expected != unchanged, "vacuous stat case at slot {slot}");
                    assert!(
                        expected == apply_phase(&initial, me, new, combat),
                        "stat mismatch at slot {slot}, combat {combat}, golden {golden}, board {board_size}"
                    );
                }
            }
        }
    }
    let (mut initial, mut me) = position(true);
    let stats = &mut initial.players[me.side].stats;
    stats.undead_atk = i32::MAX - 1;
    stats.beetle_atk = i32::MAX - 1;
    stats.beetle_hp = i32::MAX - 1;
    me.golden = true;
    for (slot, saturating) in slots {
        if saturating {
            let (old, new) = pairs[slot];
            let expected = apply(&initial, me, old);
            assert!(
                expected == apply(&initial, me, new),
                "saturation mismatch at slot {slot}"
            );
        }
    }
}

#[test]
fn catalog_draws_match_for_no_candidates_and_zero_pool_weights() {
    let (initial, mut me) = position(false);
    let pairs = probes();
    let slots = taverngym::content::compiled::draw_slots();
    assert!(!slots.is_empty());
    for empty in [false, true] {
        let mut game = draw_position(&initial);
        game.pool.counts.fill(0);
        game.cfg.spell_copies_by_tier.fill(0);
        if empty {
            game.universe.clear();
            game.spell_universe.clear();
        }
        for golden in [false, true] {
            me.golden = golden;
            for &slot in &slots {
                let (old, new) = pairs[slot];
                let expected = apply(&game, me, old);
                assert!(
                    expected == apply(&game, me, new),
                    "draw mismatch at slot {slot}"
                );
                if empty {
                    assert!(expected == apply(&game, me, |_, _, _| {}));
                }
            }
        }
    }
}

#[test]
fn power_updates_respect_source_lookup_and_replacement_slot() {
    let pairs = probes();
    let slots = power_slots();
    assert_eq!(slots.len(), 11);
    let (initial, me) = position(false);
    let side = me.side;
    for present in [false, true] {
        let (initial, me) = with_power_source(&initial, me, present);
        let (unchanged, _) = apply(&initial, me, |_, _, _| {});
        for &(slot, action) in &slots {
            let (old, new) = pairs[slot];
            let expected = apply(&initial, me, old);
            let actual = apply(&initial, me, new);
            assert!(
                expected == actual,
                "power state or event mismatch at slot {slot}"
            );
            if action == "next_power" {
                let before = &unchanged["players"][side]["powers"];
                let after = &actual.0["players"][side]["powers"];
                let changed = usize::from(present);
                assert!(before[changed]["card"] != after[changed]["card"]);
                if present {
                    assert!(before[0] == after[0]);
                }
            } else if !present {
                assert!(actual.0 == unchanged && actual.1.is_empty());
            } else {
                assert!(actual.0 != unchanged);
            }
        }
    }
}

#[test]
fn tavern_bonus_accumulates_and_buffs_current_minions() {
    use taverngym::state::ShopSlot;

    let pairs = taverngym::content::compiled::tavern_bonus_probes();
    assert_eq!(pairs.len(), 2);
    for golden in [false, true] {
        let (mut initial, mut me) = position(false);
        me.golden = golden;
        let player = &mut initial.players[0];
        player.stats.tavern_atk = i32::MAX - 1;
        player.stats.tavern_hp = 7;
        let mut second = player.board[1].clone();
        second.eid += 10;
        let mut first = player.board[0].clone();
        first.eid += 10;
        player.shop = vec![
            ShopSlot::new(second.eid, Item::Minion(second.clone())),
            ShopSlot::new(TARGET + 20, Item::spell(me.card)),
            ShopSlot::new(first.eid, Item::Minion(first.clone())),
        ];
        let gain = if golden { 24 } else { 12 };
        for &(old, new) in &pairs {
            assert!(apply(&initial, me, old) == apply(&initial, me, new));
            initial.with_recruit(0, |ctx| new(ctx, me, TARGET));
        }
        let player = &initial.players[0];
        assert_eq!(player.stats.tavern_atk, i32::MAX);
        assert_eq!(player.stats.tavern_hp, 7 + 2 * gain);
        assert!(player.stats.tavern_buffed);
        for (slot, before) in [(0, second), (2, first)] {
            let Item::Minion(after) = &player.shop[slot].item else {
                panic!("expected a shop minion");
            };
            assert_eq!(after.eid, before.eid);
            assert_eq!(
                (after.atk, after.hp),
                (before.atk + 2 * gain, before.hp + 2 * gain)
            );
        }
        assert!(!matches!(&player.shop[1].item, Item::Minion(_)));
    }
}

#[test]
fn spellcraft_multiplier_follows_the_source_card_even_when_owner_grade_differs() {
    let (initial, mut me) = position(false);
    let pairs = taverngym::content::compiled::spellcraft_probes();
    assert_eq!(pairs.len(), 8);
    for multiplier in [1, 2] {
        me.golden = multiplier == 1;
        me.card = db()
            .iter()
            .find(|d| {
                d.spellcraft_spell
                    && taverngym::content::sc_g(Me { card: d.cid, ..me }) == multiplier
            })
            .expect("both spell card forms must be exercised")
            .cid;
        for &(old, new) in &pairs {
            assert!(apply(&initial, me, old) == apply(&initial, me, new));
        }
    }
}

#[test]
fn tier_spellcraft_follows_tavern_tier_and_source_card_grade() {
    let (initial, mut me) = position(false);
    let pairs = taverngym::content::compiled::tier_spellcraft_probes();
    assert!(!pairs.is_empty());
    for multiplier in [1, 2] {
        me.golden = multiplier == 1;
        me.card = db()
            .iter()
            .find(|d| {
                d.spellcraft_spell
                    && taverngym::content::sc_g(Me { card: d.cid, ..me }) == multiplier
            })
            .expect("both spell card forms must be exercised")
            .cid;
        for tier in [1, 4, 7] {
            let mut game = initial.clone();
            game.players[me.side].tier = tier;
            let unchanged = apply(&game, me, |_, _, _| {});
            for &(old, new) in &pairs {
                let expected = apply(&game, me, old);
                assert!(expected != unchanged);
                assert!(expected == apply(&game, me, new));
            }
        }
    }
}

#[test]
fn conditional_spellcraft_matches_on_matching_other_and_missing_targets() {
    use taverngym::types::Races;

    let (initial, mut me) = position(false);
    let pairs = taverngym::content::compiled::race_spellcraft_probes();
    assert_eq!(pairs.len(), 4);
    for multiplier in [1, 2] {
        me.golden = multiplier == 1;
        me.card = db()
            .iter()
            .find(|d| {
                d.spellcraft_spell
                    && taverngym::content::sc_g(Me { card: d.cid, ..me }) == multiplier
            })
            .expect("both spell card forms must be exercised")
            .cid;
        for target_race in [Some(Races::NAGA), Some(Races::BEAST), None] {
            let mut initial = initial.clone();
            if let Some(race) = target_race {
                let d = db()
                    .iter()
                    .find(|d| d.is_minion() && d.races == race && d.normal.is_none())
                    .expect("both target races must be exercised");
                initial.players[0].board[1] = Minion::new(TARGET, d.cid);
            } else {
                initial.players[0].board.pop();
            }
            for &(old, new) in &pairs {
                assert!(apply(&initial, me, old) == apply(&initial, me, new));
            }
        }
    }
}

#[test]
fn repeat_with_one_free_slot_and_existing_effects() {
    // A zero reset, accumulating stacks, partial ordered grants and consuming
    // another random draw can look identical on the first empty-hand call.
    let (mut initial, mut me) = position(false);
    initial.with_recruit(0, |ctx| {
        ctx.set_card_data(me.side, me.card, 11);
        ctx.add_player_effect(me.side, me.card, 3);
        for _ in 0..9 {
            ctx.add_to_hand(0, Item::spell(me.card)).unwrap();
        }
    });
    assert_eq!(initial.players[0].hand.len(), 9);
    let pairs = probes();
    for golden in [false, true] {
        me.golden = golden;
        for (slot, &(old, new)) in pairs.iter().enumerate() {
            let (initial, me) = callback_position(&initial, me, slot, false);
            let twice = |f: FxT| {
                let mut game = initial.clone();
                game.with_recruit(0, |ctx| f(ctx, me, TARGET));
                (serde_json::to_value(&game).unwrap(), apply(&game, me, f))
            };
            assert!(
                twice(old) == twice(new),
                "repeat mismatch at slot {slot}, golden {golden}"
            );
        }
    }
}

#[test]
fn counter_lookups_and_due_ticks_match_the_original() {
    let cases = taverngym::content::compiled::counter_probes();
    assert!(!cases.is_empty());
    for (op, old, new) in cases {
        let (mut initial, mut me) = position(false);
        if op == "tick_give" {
            for full in [false, true] {
                let (initial, me) = position(full);
                let mut game = initial.clone();
                for due in [false, true, false, true] {
                    assert!(apply(&game, me, old) == apply(&game, me, new));
                    let before = game.players[0].hand.len();
                    game.with_recruit(0, |ctx| old(ctx, me, TARGET));
                    assert_eq!(
                        game.players[0].hand.len() - before,
                        usize::from(due && !full)
                    );
                    let counter = game.players[0]
                        .counters
                        .iter()
                        .find(|v| v.0 == me.card)
                        .unwrap()
                        .1;
                    assert_eq!(counter, i32::from(!due));
                }
            }
        } else {
            for golden in [false, true] {
                me.golden = golden;
                initial.players[0].board[0].counter = i32::MAX - 1;
                assert!(apply(&initial, me, old) == apply(&initial, me, new));
            }
            let source = initial.players[0].board.remove(0);
            me.eid =
                initial.with_recruit(0, |ctx| ctx.add_to_hand(0, Item::Minion(source)).unwrap());
            let hand = apply(&initial, me, old);
            assert!(hand == apply(&initial, me, new));
            assert_eq!(
                hand != apply(&initial, me, |_, _, _| {}),
                op == "any_counter_add"
            );
            me.eid = 0;
            assert!(apply(&initial, me, old) == apply(&initial, me, new));
        }
    }
}

#[test]
fn upgrade_discount_matches_the_original_and_stops_at_zero() {
    let pairs = taverngym::content::compiled::discount_probes();
    assert_eq!(pairs.len(), 2);
    for (old, new) in pairs {
        for golden in [false, true] {
            for (before, expected) in [(0, 0), (1, 0), (3, 0), (5, 2)] {
                let (initial, mut me) = position(false);
                me.golden = golden;
                for callback in [old, new] {
                    let mut game = initial.clone();
                    game.players[0].upgrade_cost = before;
                    let other_cost = game.players[1].upgrade_cost;
                    game.with_recruit(0, |ctx| callback(ctx, me, TARGET));
                    assert_eq!(game.players[0].upgrade_cost, expected);
                    assert_eq!(game.players[1].upgrade_cost, other_cost);
                }
            }
        }
    }
}

#[test]
fn card_data_transform_matches_original_at_floor_and_saturation() {
    let pairs = probes();
    let slots = taverngym::content::compiled::card_data_slots();
    assert_eq!(slots.len(), 2);
    for (slot, scale) in slots {
        let (initial, me) = position(false);
        let (initial, me) = callback_position(&initial, me, slot, false);
        let cases = if scale {
            [(0, 14), (7, 14), (8, 16), (i32::MAX, i32::MAX)]
        } else {
            [(-2, 3), (0, 1), (1, 0), (i32::MAX, 1 - i32::MAX)]
        };
        let (old, new) = pairs[slot];
        for (before, expected) in cases {
            for callback in [old, new] {
                let mut game = initial.clone();
                game.with_recruit(0, |ctx| {
                    let other = ctx.card_data(1, me.card);
                    ctx.set_card_data(me.side, me.card, before);
                    callback(ctx, me, TARGET);
                    assert_eq!(ctx.card_data(me.side, me.card), expected);
                    assert_eq!(ctx.card_data(1, me.card), other);
                });
            }
        }
    }
}

mod program_checks {
    use super::*;
    // Run every distinct registered source. The registry can return the
    // same callback for a card and its golden alias. Both grades are already
    // covered by the inner fixture, so count that alias only once.
    fn flow_sources(hook: &str, address: usize) -> Vec<CardId> {
        assert_ne!(address, 0);
        let mut cards: Vec<_> = db()
            .iter()
            .filter(|card| {
                let Some(s) = taverngym::script::script(card.cid) else {
                    return false;
                };
                let registered = match hook {
                    "on_merge" => s.on_merge.map(|f| f as usize),
                    "discover_pick" => s.discover_pick.map(|f| f as usize),
                    "on_event" => s.on_event.map(|f| f as usize),
                    "spell" => s.spell.map(|f| f as usize),
                    "end_of_turn" => s.end_of_turn.map(|f| f as usize),
                    "start_of_combat" => s.start_of_combat.map(|f| f as usize),
                    "start_of_turn" => s.start_of_turn.map(|f| f as usize),
                    "on_attach" => s.on_attach.map(|f| f as usize),
                    "battlecry" => s.battlecry.map(|f| f as usize),
                    "deathrattle" => s.deathrattle.map(|f| f as usize),
                    "hero_power" => s.hero_power.map(|f| f as usize),
                    "rally" => s.rally.map(|f| f as usize),
                    "on_sell" => s.on_sell.map(|f| f as usize),
                    "activate" => s.activate.map(|(_, _, f)| f as usize),
                    "avenge" => s.avenge.map(|(_, _, f)| f as usize),
                    "on_fill_shop" => s.on_fill_shop.map(|f| f as usize),
                    "after_attack" => s.after_attack.map(|f| f as usize),
                    "on_stats" => s.on_stats.map(|f| f as usize),
                    "hand_start_of_combat" => s.hand_start_of_combat.map(|f| f as usize),
                    "followup" => s.followup.map(|f| f as usize),
                    "persistent_event" => s.persistent_event.map(|f| f as usize),
                    "scheduled" => s.scheduled.map(|f| f as usize),
                    _ => None,
                };
                registered == Some(address)
            })
            .map(|card| card.cid)
            .collect();
        cards.sort_by_key(|&c| (db().normal_of(c).0, db().get(c).normal.is_some()));
        cards.dedup_by_key(|c| db().normal_of(*c));
        cards
    }

    const NON_EVENT_SCENARIO_COUNT: usize = 6;

    fn scenario(initial: &Game, mut me: Me, variant: usize) -> (Game, Me) {
        use std::sync::OnceLock;
        use taverngym::{
            cards::CardId,
            config::ContentMode,
            engine::UniverseIndex,
            state::{Pool, ShopSlot},
            types::{Kw, Races},
        };

        struct CatalogStock {
            minions: Vec<CardId>,
            minion_index: UniverseIndex,
            pool: Pool,
            spells: Vec<CardId>,
            trinkets: Vec<CardId>,
            quiet: CardId,
            effects: [CardId; 2],
            power: Option<CardId>,
        }

        static STOCK: OnceLock<CatalogStock> = OnceLock::new();
        let stock = STOCK.get_or_init(|| {
            let catalog = db();
            let mut minions: Vec<_> = catalog
                .iter()
                .filter(|d| d.is_minion() && d.normal.is_none() && (1..=7).contains(&d.tier))
                .map(|d| d.cid)
                .collect();
            minions.sort_by_key(|&card| (catalog.get(card).tier, card.0));
            let quiet = minions
                .iter()
                .copied()
                .find(|&card| script(card).is_none())
                .expect("non-event fixtures require a base minion without callbacks");
            let effects = [true, false].map(|battlecry| {
                minions
                    .iter()
                    .copied()
                    .find(|&card| {
                        script(card).is_some_and(|s| {
                            s.on_event.is_none()
                                && s.on_attach.is_none()
                                && if battlecry {
                                    s.battlecry.is_some()
                                } else {
                                    s.deathrattle.is_some()
                                }
                        })
                    })
                    .unwrap_or(quiet)
            });
            let minion_index = UniverseIndex::build(&minions);
            let mut pool = Pool::empty();
            for &card in &minions {
                pool.put(card, 8);
            }
            CatalogStock {
                minions,
                minion_index,
                pool,
                spells: catalog
                    .iter()
                    .filter(|d| d.kind == CardKind::TavernSpell && (1..=7).contains(&d.tier))
                    .map(|d| d.cid)
                    .collect(),
                trinkets: catalog
                    .iter()
                    .filter(|d| d.kind.is_trinket())
                    .map(|d| d.cid)
                    .collect(),
                quiet,
                effects,
                power: catalog
                    .iter()
                    .find(|d| d.kind == CardKind::HeroPower && script(d.cid).is_none())
                    .map(|d| d.cid),
            }
        });

        assert!(variant < NON_EVENT_SCENARIO_COUNT);
        let mut game = initial.clone();
        let owner = me.side;
        let catalog = db();
        let source = catalog.get(me.card);
        let source_is_minion = source.is_minion();
        let source_is_spell = source.kind.is_spell();
        let tier = [1, 3, 4, 6, 7, 5][variant];
        let full = variant == 4;
        let sparse = variant == 0;
        let all_tribes = matches!(variant, 2 | 4);
        let spell = stock
            .spells
            .iter()
            .copied()
            .find(|&card| {
                let d = catalog.get(card);
                d.tier <= tier && d.cost == 1
            })
            .or_else(|| {
                stock
                    .spells
                    .iter()
                    .copied()
                    .find(|&card| catalog.get(card).tier <= tier)
            })
            .expect("non-event fixtures require an eligible Tavern spell");
        let target_card = if full {
            catalog.get(stock.quiet).golden.unwrap_or(stock.quiet)
        } else {
            stock.quiet
        };
        game.turn = [1, 4, 6, 8, 12, 10][variant];
        game.cfg.content = ContentMode::AllVanilla;
        game.lobby_races = Races::ALL;
        game.universe.clone_from(&stock.minions);
        game.uidx.clone_from(&stock.minion_index);
        game.pool.clone_from(&stock.pool);
        game.spell_universe.clone_from(&stock.spells);
        game.trinket_universe.clone_from(&stock.trinkets);

        // Allocate filler IDs in the game's normal range while retaining the probe's
        // known identities for the source and the second friendly minion.
        let mut next_eid = game.next_eid;
        let mut eid = || {
            while matches!(next_eid, SOURCE | TARGET) {
                next_eid += 1;
            }
            let id = next_eid;
            next_eid += 1;
            id
        };
        let minion_for = |card, id, races, atk, hp| {
            let mut m = Minion::new(id, card);
            m.races = races;
            m.add_stats(atk, hp);
            m
        };
        let neutral_or_all = if all_tribes { Races::ALL } else { Races::NONE };
        let target_races = [
            Races::NONE,
            Races::NAGA,
            Races::ALL,
            Races::MECH,
            Races::ALL,
            Races::DEMON,
        ][variant];
        let source_card = if source_is_minion {
            me.card
        } else {
            stock.quiet
        };
        let mut body = minion_for(
            source_card,
            if source_is_minion || !source_is_spell {
                me.eid
            } else {
                eid()
            },
            if all_tribes {
                Races::ALL
            } else {
                catalog.get(source_card).races
            },
            3,
            6,
        );
        if source_is_minion {
            body.golden = me.golden;
        }
        body.counter = [0, 1, 3, 8, 19, 2][variant];
        body.cycle = u32::from(!sparse);
        body.cycle_turn = game.turn.saturating_sub(1);
        body.gems = if sparse { 0 } else { 3 };
        body.attacks = u8::from(!sparse);

        let mut target = minion_for(target_card, TARGET, target_races, 5, 11);
        target.counter = if sparse { 0 } else { 5 };
        target.triple_reward = full && target.golden;
        if matches!(variant, 1 | 3 | 5) {
            target.give(Kw::TAUNT);
        }
        if matches!(variant, 3 | 4) {
            target.give(Kw::DIVINE_SHIELD);
        }

        let mut board = vec![body, target];
        if !sparse {
            let race_mix = [
                Races::BEAST,
                Races::DRAGON,
                Races::QUILBOAR,
                Races::PIRATE,
                Races::UNDEAD,
            ];
            let count = if full { 5 } else { 3 };
            for (i, race) in race_mix.into_iter().enumerate().take(count) {
                let effect = stock.effects.get(i).copied().unwrap_or(stock.quiet);
                let card = if matches!(variant, 1 | 3) && effect != me.card {
                    effect
                } else {
                    stock.quiet
                };
                board.push(minion_for(
                    card,
                    eid(),
                    if all_tribes { Races::ALL } else { race },
                    2 * i as i32,
                    3 + i as i32,
                ));
            }
            // Vary the source position without moving the targeted friendly.
            let source_pos = if variant == 3 { board.len() - 1 } else { 2 };
            board.swap(0, source_pos);
            me.pos = source_pos;
        } else {
            me.pos = 0;
        }

        let mut shop = Vec::new();
        if !sparse {
            for race in [Races::DEMON, Races::ELEMENTAL, neutral_or_all] {
                let id = eid();
                let minion = minion_for(stock.quiet, id, race, 4, 9);
                shop.push(ShopSlot::new(id, Item::Minion(minion)));
            }
            shop[0].frozen = variant == 5;
            shop.push(ShopSlot::new(eid(), Item::spell(spell)));
        }

        if let Some(enemy) = game
            .players
            .iter_mut()
            .enumerate()
            .find_map(|(seat, p)| (seat != owner && p.alive).then_some(p))
        {
            enemy.board = vec![
                minion_for(stock.quiet, eid(), Races::DEMON, 1, 2),
                minion_for(stock.quiet, eid(), Races::DRAGON, 2, 10),
            ];
        }
        game.next_eid = next_eid;
        let hand_limit = game.cfg.hand_size;
        {
            let p = &mut game.players[owner];
            p.board.clear();
            p.hand.clear();
            p.pending.clear();
            p.tier = tier;
            p.tier7 = tier == 7;
            p.health = [30, 18, 23, 8, 35, 12][variant];
            p.gold = [0, 5, 8, 10, 11, 4][variant];
            p.upgrade_cost = [5, 3, 1, 8, 0, 2][variant];
            p.free_refreshes = i32::from(!sparse);
            p.shop = shop;
            p.powers.clear();
            if let Some(card) = stock.power.filter(|&card| card != me.card) {
                p.powers.push(HeroPowerState::new(card));
            }
            if source.kind == CardKind::HeroPower {
                let mut power = HeroPowerState::new(me.card);
                power.counter = [0, 1, 5, 8, 19, 2][variant];
                power.memory = vec![stock.quiet, spell];
                p.powers.push(power);
            }
            if source.kind.is_trinket() && !p.trinkets.contains(&me.card) {
                p.trinkets.push(me.card);
            }
            if source.kind == CardKind::QuestReward && !p.rewards.contains(&me.card) {
                p.rewards.push(me.card);
            }
            if !sparse {
                p.stats.spell_atk = 3;
                p.stats.spell_hp = 7;
                p.stats.gem_atk = 2;
                p.stats.gem_hp = 5;
                p.stats.tavern_atk = 2;
                p.stats.tavern_hp = 4;
                p.stats.beetle_atk = 4;
                p.stats.beetle_hp = 6;
                p.stats.spells_cast = 8;
                p.stats.tavern_spells_cast = 5;
                p.stats.spellcraft_cast_turn = 2;
                p.stats.battlecries_triggered = 6;
                p.stats.deathrattles_triggered = 5;
                p.stats.elementals_played = 4;
                p.stats.gold_spent_turn = 4;
                p.stats.gold_spent_total = 22;
                p.stats.minions_bought = 8;
                p.stats.minions_sold = 3;
                p.stats.golden_played = 2;
                p.stats.last_spell_cast = Some(spell);
                p.stats.last_spell_cast_data = 7;
                p.stats.won_last = variant == 1;
                p.stats.lost_last = variant == 3;
                p.stats.tied_last = variant == 5;
            }
        }

        // Stock the hand before attaching the board to avoid running unrelated
        // on-gain hooks during fixture setup. Two base copies exercise triple checks.
        if !sparse {
            let hand_spells = if full {
                hand_limit.saturating_sub(2)
            } else {
                1
            };
            game.with_recruit(owner, |ctx| {
                for _ in 0..hand_spells {
                    let card = if source_is_spell { me.card } else { spell };
                    ctx.add_to_hand(0, Item::Spell { card, data: 3 }).unwrap();
                }
                for _ in 0..2.min(hand_limit.saturating_sub(hand_spells)) {
                    ctx.add_to_hand(0, Item::Minion(Minion::new(0, stock.quiet)))
                        .unwrap();
                }
                ctx.set_card_data(0, me.card, [0, 1, 2, 4, 9, 3][variant]);
            });
            if source_is_spell && hand_spells > 0 {
                let entry = &mut game.players[owner].hand[0];
                entry.hid = me.eid;
                if source.spellcraft_spell {
                    entry.temporary = true;
                    entry.src = TARGET;
                }
            }
        }
        game.players[owner].board = board;
        (game, me)
    }

    // Put in play only the sources and state that the selected hook can receive
    // during normal gameplay. The ordinary probes still cover missing state.
    fn extend_simple_position(game: &mut Game, me: &mut Me, hook: &str) {
        use taverngym::state::{PlayerEffect, QuestState};

        let catalog = db();
        let source = catalog.get(me.card);
        let owner = me.side;
        let turn = game.turn;
        let enemy = game
            .players
            .iter()
            .enumerate()
            .find_map(|(seat, p)| (seat != owner && p.alive).then_some(seat))
            .unwrap();
        let buddy_hero = catalog.iter().find(|d| {
            d.hero_power.is_some()
                && d.buddy
                    .is_some_and(|b| script(b).is_some() && catalog.get(b).golden.is_some())
        });
        let last_board = game.players[enemy].board.clone();
        game.players[enemy].seen_board = last_board;
        if let Some(hero) = buddy_hero {
            game.players[enemy].hero = Some(hero.cid);
            game.players[enemy].powers = vec![HeroPowerState::new(hero.hero_power.unwrap())];
        }

        let player = &mut game.players[owner];
        player.last_opponent = Some(enemy);
        match hook {
            "start_of_turn" | "on_sell" | "battlecry" => {
                if source.kind != CardKind::HeroPower {
                    if let Some(hero) = buddy_hero {
                        player.hero = Some(hero.cid);
                        let mut power = HeroPowerState::new(hero.hero_power.unwrap());
                        power.uses_game = 1;
                        power.uses_turn = 1;
                        player.powers = vec![power];
                    }
                }
            }
            _ => {}
        }
        if source.kind == CardKind::HeroPower {
            if let Some(power) = player.powers.iter_mut().find(|p| p.card == me.card) {
                power.uses_game = 1;
                power.uses_turn = 1;
                power.cost_mod = 1;
            }
        }
        if source.kind == CardKind::Quest {
            if let Some(reward) = catalog.iter().find(|d| d.kind == CardKind::QuestReward) {
                player.quests.push(QuestState {
                    card: me.card,
                    reward: reward.cid,
                    progress: 1,
                    goal: source.quest_goal.max(3),
                    data: 0,
                    reward_data: 0,
                });
            }
            player.stats.lost_last = true;
            player.stats.won_last = false;
        }
        if source.kind.is_trinket() && hook == "start_of_turn" {
            player.levels.push((me.card, 1));
        }
        if source.kind.is_spell() && hook == "start_of_combat" {
            me.data = 2;
            player.effects.push(PlayerEffect {
                card: me.card,
                stacks: me.data,
            });
        }

        match hook {
            "start_of_turn" if source.kind == CardKind::Spell => {
                player.secrets.push(me.card);
            }
            "start_of_combat" if source.kind == CardKind::HeroPower => {
                let minion = player.board[1].clone();
                player.owed.push((me.card, minion, true));
            }
            "start_of_combat" if source.is_minion() => {
                let base = catalog.normal_of(me.card);
                player.turn_data.push((base, 3));
                player.turn_data.push((catalog.golden_of(base), 5));
            }
            "on_sell" if source.is_minion() => {
                player.board.remove(me.pos);
                player.effects.push(PlayerEffect {
                    card: catalog.normal_of(me.card),
                    stacks: 2,
                });
            }
            "followup" => {
                me.eid = TARGET;
            }
            "end_of_turn" | "start_of_combat" | "on_attach" | "battlecry" | "rally" => {
                let suitable = |d: &taverngym::cards::CardDef| {
                    d.is_minion() && d.normal.is_none() && d.golden.is_some()
                };
                let target_number = player.board.iter().position(|m| m.eid == TARGET).unwrap();
                let target_card = match hook {
                    "end_of_turn" => catalog
                        .iter()
                        .find(|d| {
                            suitable(d)
                                && script(d.cid).is_some_and(|s| {
                                    s.battlecry.is_some()
                                        && !s.choose_one
                                        && s.battlecry_target == taverngym::script::TargetSpec::None
                                })
                        })
                        .map(|d| d.cid),
                    "start_of_combat" if source.kind == CardKind::DarkGift => catalog
                        .iter()
                        .find(|d| {
                            suitable(d) && script(d.cid).is_some_and(|s| s.deathrattle.is_some())
                        })
                        .map(|d| d.cid),
                    "battlecry" => buddy_hero.and_then(|d| d.buddy),
                    _ => catalog
                        .iter()
                        .find(|d| suitable(d) && d.tier == 3 && d.races.intersects(Races::PIRATE))
                        .map(|d| d.cid),
                };
                if let Some(card) = target_card {
                    let target = &mut player.board[target_number];
                    *target = Minion::new(TARGET, card);
                    if source.kind == CardKind::DarkGift {
                        me.eid = TARGET;
                        me.pos = target_number;
                        target.attached.push(me.card);
                        target.cycle = 1;
                        target.cycle_turn = turn.saturating_sub(1);
                    }
                }
                if let Some(card) = catalog.iter().find(|d| {
                    suitable(d)
                        && if hook == "battlecry" {
                            d.tier <= 4 && d.races.intersects(Races::PIRATE)
                        } else {
                            script(d.cid).is_some_and(|s| s.rally.is_some())
                        }
                }) {
                    let filler = player
                        .board
                        .iter_mut()
                        .find(|m| m.eid != me.eid && m.eid != TARGET);
                    if let Some(filler) = filler {
                        *filler = Minion::new(filler.eid, card.cid);
                    }
                }
                if hook == "rally" {
                    for m in &mut player.board {
                        if m.eid != me.eid {
                            let golden = catalog.get(m.card).golden.or_else(|| {
                                catalog.iter().find(|d| suitable(d)).and_then(|d| d.golden)
                            });
                            if let Some(card) = golden {
                                *m = Minion::new(m.eid, card);
                            }
                        }
                    }
                }
            }
            _ => {}
        }

        if source.kind == CardKind::Quest {
            player.board.sort_by_key(|m| m.atk);
        }
        // The baseline stock is intentionally inert. For upgrades use a
        // catalog pair, retaining the shop and board entity identities.
        if matches!(hook, "spell" | "start_of_turn" | "end_of_turn")
            && let Some(base) = catalog
                .iter()
                .find(|d| d.is_minion() && d.normal.is_none() && d.golden.is_some() && d.tier == 2)
        {
            let slot = player
                .shop
                .iter_mut()
                .find(|s| s.item.as_minion().is_some())
                .unwrap();
            slot.item = Item::Minion(Minion::new(slot.sid, base.cid));
            slot.frozen = true;
            if hook == "spell" {
                let target = player.board.iter_mut().find(|m| m.eid == TARGET).unwrap();
                *target = Minion::new(TARGET, base.cid);
                target.add_stats(3, 2);
            }
        }
        if hook == "deathrattle" && source.kind == CardKind::DarkGift {
            me.pos = player.board.iter().position(|m| m.eid == TARGET).unwrap();
            me.eid = TARGET;
            player.board[me.pos].attached.push(me.card);
        }
        if hook == "hand_start_of_combat" && source.is_minion() {
            let mut actor = player.board.remove(me.pos);
            let entry = player
                .hand
                .iter_mut()
                .find(|h| h.item.as_minion().is_some())
                .unwrap();
            me.eid = entry.hid;
            actor.eid = entry.hid;
            entry.item = Item::Minion(actor);
        }
        if matches!(hook, "on_attach" | "start_of_turn") {
            player.gold = 15;
            game.with_recruit(owner, |ctx| ctx.set_card_data(0, me.card, 0));
        }
        if matches!(hook, "rally" | "deathrattle") {
            if let Some(card) = catalog
                .iter()
                .find(|d| d.is_minion() && d.normal.is_none() && d.races.intersects(Races::MURLOC))
            {
                let board = std::mem::take(&mut game.players[owner].board);
                game.with_recruit(owner, |ctx| {
                    for bonus in [2, 5] {
                        let mut m = Minion::new(0, card.cid);
                        m.add_stats(bonus, bonus);
                        ctx.add_to_hand(0, Item::Minion(m)).unwrap();
                    }
                });
                game.players[owner].board = board;
            }
        }
    }

    #[derive(Clone, Copy, Debug)]
    enum SimpleProbeTarget {
        Friendly,
        Enemy,
        Absent,
        ShopMinion,
        ShopSpell,
        FriendlyPirate,
        Hand,
    }

    #[derive(PartialEq)]
    struct SimpleCallbackSnapshot {
        game_and_warbands: Vec<u8>,
        combat_state: String,
        effects: Vec<Effect>,
    }

    fn run_simple_callback(
        initial: &Game,
        mut me: Me,
        f: impl FnOnce(&mut taverngym::engine::Ctx<'_>, Me, u32),
        combat: bool,
        target: SimpleProbeTarget,
        source_died: bool,
        supplemental: bool,
    ) -> SimpleCallbackSnapshot {
        use taverngym::engine::{Ctx, DeadRecord};

        let mut game = initial.clone();
        let enemy = game
            .players
            .iter()
            .enumerate()
            .find_map(|(i, p)| (i != me.side && p.alive && !p.board.is_empty()).then_some(i))
            .expect("non-event fixture requires an opposing warband");
        let owner = me.side;
        let mut boards = [game.players[owner].board.clone(), Vec::new()];
        if combat {
            boards[1].clone_from(&game.players[enemy].board);
        }
        let target = match target {
            SimpleProbeTarget::Friendly => TARGET,
            SimpleProbeTarget::Enemy => boards[1][0].eid,
            SimpleProbeTarget::Absent => 0,
            SimpleProbeTarget::ShopMinion => game.players[owner]
                .shop
                .iter()
                .rev()
                .find(|slot| slot.item.as_minion().is_some())
                .map_or(0, |slot| slot.sid),
            SimpleProbeTarget::ShopSpell => game.players[owner]
                .shop
                .iter()
                .find(|slot| db().get(slot.item.card()).kind.is_spell())
                .map_or(0, |slot| slot.sid),
            SimpleProbeTarget::FriendlyPirate => boards[0]
                .iter()
                .find(|m| m.eid != me.eid && m.is(Races::PIRATE) && m.tier <= 4)
                .map_or(0, |m| m.eid),
            SimpleProbeTarget::Hand => game.players[owner]
                .hand
                .iter()
                .find(|entry| entry.item.as_minion().is_some())
                .map_or(0, |entry| entry.hid),
        };
        let d = db().get(me.card);
        let mut cast = None;
        if d.kind.is_spell() {
            cast = game.players[owner]
                .hand
                .iter()
                .find(|h| h.item.card() == me.card)
                .map(|h| (h.hid, h.src));
        }
        if !d.is_minion() && !(supplemental && me.eid == TARGET) {
            me.eid = 0;
        }

        // Combat boards are copies. Keeping the recruit instances in Game lets
        // permanent buffs write back while transient changes stay on the warband.
        let owners = [Some(owner), combat.then_some(enemy)];
        let tiers = [game.players[owner].tier, game.players[enemy].tier];
        let (after, combat_state) = {
            let mut ctx = Ctx::new(&mut game, boards, owners, combat);
            ctx.src = Some(me.card);
            ctx.cs[0].tier = tiers[0];
            ctx.cs[1].tier = tiers[1];
            if d.kind.is_spell() {
                ctx.cast_card = Some(me.card);
                ctx.cast_from_hand = cast.is_some();
                ctx.cast_on_friendly = target == TARGET;
                if let Some((hid, src)) = cast {
                    ctx.cast_hid = hid;
                    ctx.cast_src = src;
                }
            }
            if source_died {
                let m = ctx.boards[0].remove(me.pos);
                debug_assert_eq!(m.eid, me.eid);
                let killer = ctx.boards[1][0].eid;
                me.data = i32::try_from(killer).unwrap();
                ctx.death_depth = 1;
                ctx.cs[0].deaths = 1;
                ctx.cstats[0].deaths = 1;
                if supplemental {
                    if me.eid != TARGET && ctx.boards[0].iter().any(|unit| {
                        unit.eid == TARGET && unit.races == Races::ABERRATION
                    }) {
                        record_event_death(&mut ctx, 0, TARGET);
                        ctx.cs[0].deaths += 1;
                        ctx.cstats[0].deaths += 1;
                    }
                    let references = ctx.g.players[owner]
                        .hand
                        .iter()
                        .rev()
                        .filter(|entry| entry.item.as_minion().is_some())
                        .take(2)
                        .map(|entry| entry.hid)
                        .collect();
                    ctx.cs[0].striker_refs.insert(me.eid, references);
                    // Stored copies belong to the dead source, independent of
                    // the hand references consumed by other deathrattles.
                    let copies = ctx.boards[0].iter().take(2).cloned().collect();
                    ctx.cs[0].stored.insert(me.eid, copies);
                }
                ctx.cs[0].dead.push(DeadRecord {
                    eid: m.eid,
                    card: m.card,
                    atk: m.atk,
                    max_hp: m.max_hp,
                    peak_atk: m.peak_atk,
                    peak_hp: m.peak_hp,
                    gem_atk: m.gem_atk,
                    gem_hp: m.gem_hp,
                    counter: m.counter,
                    had_deathrattle: true,
                    deathrattle_cards: vec![me.card],
                    races: m.races,
                    pos: me.pos,
                });
            }

            ctx.g.observed_effects.begin();
            f(&mut ctx, me, target);
            let summary = format!(
                "{:?} {:?} {:?}",
                ctx.cs,
                ctx.cstats,
                (
                    ctx.truncated,
                    ctx.queued,
                    ctx.shop_fill_cap,
                    &ctx.shop_priority
                ),
            );
            (std::mem::take(&mut ctx.boards), summary)
        };

        let mut effects = Vec::new();
        game.observed_effects
            .drain(&mut |effect| effects.push(effect));
        SimpleCallbackSnapshot {
            // Game serialization includes the pool, RNG, ID counter, and both
            // owners' persistent state. Keep the context warbands separately.
            game_and_warbands: serde_json::to_vec(&(&game, &after)).unwrap(),
            combat_state,
            effects,
        }
    }

    fn assert_simple_callback_parity(
        card: taverngym::cards::CardId,
        hook: &str,
        old: FxT,
        new: FxT,
    ) -> bool {
        use SimpleProbeTarget::{
            Absent, Enemy, Friendly, FriendlyPirate, Hand, ShopMinion, ShopSpell,
        };
        use std::sync::OnceLock;

        static INITIAL: OnceLock<Game> = OnceLock::new();
        let initial = INITIAL.get_or_init(hint_checks::recruit);
        let d = db().get(card);
        let has_deathrattle =
            d.is_minion() && script(card).is_some_and(|s| s.deathrattle.is_some());
        let natural_grade = d.normal.is_some();
        // Six ordinary cases exercise the fixture variants and use the same
        // registered card in both grades. Include specific missing and enemy
        // targets without multiplying every fixture by the full input product.
        let cases = [
            (0, false, Friendly, natural_grade, false),
            (1, false, Friendly, !natural_grade, false),
            (2, true, Friendly, natural_grade, false),
            (3, true, Enemy, !natural_grade, false),
            (4, false, Friendly, natural_grade, false),
            (5, false, Absent, !natural_grade, false),
        ];
        debug_assert_eq!(cases.len(), NON_EVENT_SCENARIO_COUNT);
        let death_case = has_deathrattle.then_some((2, true, Friendly, natural_grade, true));
        let mut observed = false;
        for (variant, combat, target, golden, source_died) in cases.into_iter().chain(death_case) {
            let (initial, me) = scenario(
                initial,
                Me {
                    side: 0,
                    eid: SOURCE,
                    card,
                    golden,
                    opt: 0,
                    pos: 0,
                    data: 0,
                },
                variant,
            );
            let expected =
                run_simple_callback(&initial, me, old, combat, target, source_died, false);
            let actual = run_simple_callback(&initial, me, new, combat, target, source_died, false);
            assert!(
                expected == actual,
                "callback mismatch for {card:?}: variant {variant}, combat {combat}, \
             target {target:?}, golden {golden}, deathrattle {source_died} \
             (game/warbands {}, combat context {}, ordered effects {})",
                expected.game_and_warbands != actual.game_and_warbands,
                expected.combat_state != actual.combat_state,
                expected.effects != actual.effects,
            );
            if !observed {
                // Starting the journal after setup makes an emitted effect enough
                // to establish coverage. Use the no-op control for direct state edits.
                observed = !expected.effects.is_empty()
                    || expected
                        != run_simple_callback(
                            &initial,
                            me,
                            |_, _, _| {},
                            combat,
                            target,
                            source_died,
                            false,
                        );
            }
        }
        if !observed {
            let targets: &[_] = match hook {
                "spell" => &[ShopMinion, ShopSpell, Friendly],
                "hero_power" | "activate" => &[ShopMinion, Hand, Friendly],
                "followup" => &[ShopMinion],
                "battlecry" => &[Friendly, FriendlyPirate],
                _ => &[Friendly],
            };
            let combat = matches!(
                hook,
                "start_of_combat" | "hand_start_of_combat" | "rally" | "deathrattle"
            );
            let source_died = hook == "deathrattle" && has_deathrattle;
            for golden in [natural_grade, !natural_grade] {
                let (mut game, mut me) = scenario(
                    initial,
                    Me {
                        side: 0,
                        eid: SOURCE,
                        card,
                        golden,
                        opt: 0,
                        pos: 0,
                        data: 0,
                    },
                    3,
                );
                extend_simple_position(&mut game, &mut me, hook);
                for &target in targets {
                    let expected =
                        run_simple_callback(&game, me, old, combat, target, source_died, true);
                    let actual =
                        run_simple_callback(&game, me, new, combat, target, source_died, true);
                    assert!(
                        expected == actual,
                        "callback mismatch for {card:?}: {hook}, supplemental {target:?}, golden {golden}"
                    );
                    observed |= !expected.effects.is_empty()
                        || expected
                            != run_simple_callback(
                                &game,
                                me,
                                |_, _, _| {},
                                combat,
                                target,
                                source_died,
                                true,
                            );
                }
            }
        }
        if !observed
            || (hook == "start_of_turn" && d.kind == CardKind::HeroPower)
            || (hook == "end_of_turn" && d.kind.is_trinket())
            || (hook == "end_of_turn" && d.kind == CardKind::DarkGift)
        {
            for golden in [natural_grade, !natural_grade] {
                let (game, me) = scenario(
                    initial,
                    Me {
                        side: 0,
                        eid: SOURCE,
                        card,
                        golden,
                        opt: 0,
                        pos: 0,
                        data: 0,
                    },
                    3,
                );
                for (position, actor, combat, source_died) in
                    related_callback_positions(game, me, hook)
                {
                    let expected = run_simple_callback(
                        &position,
                        actor,
                        old,
                        combat,
                        Friendly,
                        source_died,
                        true,
                    );
                    let actual = run_simple_callback(
                        &position,
                        actor,
                        new,
                        combat,
                        Friendly,
                        source_died,
                        true,
                    );
                    assert!(
                        expected == actual,
                        "callback mismatch for {card:?}: {hook}, related fixture, golden {golden}, deathrattle {source_died}"
                    );
                    observed |= !expected.effects.is_empty()
                        || expected
                            != run_simple_callback(
                                &position,
                                actor,
                                |_, _, _| {},
                                combat,
                                Friendly,
                                source_died,
                                true,
                            );
                }
            }
        }
        observed
    }

    fn related_callback_positions(
        mut game: Game,
        mut me: Me,
        hook: &str,
    ) -> Vec<(Game, Me, bool, bool)> {
        use taverngym::script::TargetSpec;

        let catalog = db();
        let source = catalog.get(me.card);
        let p = &mut game.players[me.side];
        let target = p.board.iter().position(|m| m.eid == TARGET).unwrap();
        let base_minions = || {
            catalog
                .iter()
                .filter(|d| d.is_minion() && d.normal.is_none() && (1..=7).contains(&d.tier))
        };
        let mut cases = Vec::new();
        match hook {
            "end_of_turn" if source.is_minion() => {
                let host = base_minions().find(|d| d.races.intersects(Races::MECH));
                let part = base_minions().find(|d| {
                    d.cid != catalog.normal_of(me.card) && d.mech.has(Mech::MAGNETIC)
                });
                if let (Some(host), Some(part)) = (host, part) {
                    let mut game = game.clone();
                    let mut minion = Minion::new(TARGET, host.cid);
                    minion.attach(part.cid, 0);
                    game.players[me.side].board[target] = minion;
                    cases.push((game, me, false, false));
                }
                let p = &mut game.players[me.side];
                if let Some(d) =
                    base_minions().find(|d| d.tier == 3 && d.cid != catalog.normal_of(me.card))
                {
                    p.board[target] = Minion::new(TARGET, d.cid);
                    cases.push((game.clone(), me, false, false));
                }
                let p = &mut game.players[me.side];
                let mut neighbors = base_minions().filter(|d| {
                    d.cid != catalog.normal_of(me.card)
                        && script(d.cid).is_some_and(|s| {
                            s.battlecry.is_some()
                                && !s.choose_one
                                && s.battlecry_target == TargetSpec::None
                        })
                });
                if let (Some(left), Some(right)) = (neighbors.next(), neighbors.next()) {
                    p.board.swap(me.pos, 2);
                    me.pos = 2;
                    for (index, card) in [(1, left.cid), (3, right.cid)] {
                        let eid = p.board[index].eid;
                        p.board[index] = Minion::new(eid, card);
                    }
                    cases.push((game, me, false, false));
                }
            }
            "battlecry" if source.is_minion() => {
                let base = catalog.normal_of(me.card);
                // A spell-carrying minion stores the selected spell as a one-based index.
                for &spell in game.spell_universe.iter()
                    .filter(|&&id| script(id).is_some_and(|s| s.spell.is_some())).take(2)
                {
                    let mut charged = game.clone();
                    charged.players[me.side].board[me.pos].counter = i32::from(spell.0) + 1;
                    cases.push((charged, me, false, false));
                }
                for hero in catalog.iter().filter(|d| d.buddy == Some(base)) {
                    if let Some(power) = hero.hero_power {
                        let mut game = game.clone();
                        let p = &mut game.players[me.side];
                        p.hero = Some(hero.cid);
                        p.powers = vec![HeroPowerState::new(power)];
                        cases.push((game, me, false, false));
                    }
                }
            }
            "hero_power" => {
                if script(me.card).is_some_and(|s| {
                    s.hero_power_target == TargetSpec::FriendlyHas(taverngym::script::Hook::Battlecry)
                }) {
                    let profiles = [
                        (false, false),
                        (false, true),
                        (true, false),
                    ];
                    for (choose_one, targeted) in profiles {
                        for card in base_minions().filter(|d| script(d.cid).is_some_and(|s| {
                            s.battlecry.is_some()
                                && s.choose_one == choose_one
                                && (s.battlecry_target != TargetSpec::None) == targeted
                        })).take(4) {
                            let mut triggered = game.clone();
                            triggered.players[me.side].board[target] = Minion::new(TARGET, card.cid);
                            cases.push((triggered, me, false, false));
                        }
                    }
                }
                // Scouting uses the next opponent's last combat snapshot, not the current board.
                let enemy = game.players.iter().enumerate()
                    .find_map(|(i, p)| (i != me.side && p.alive && !p.board.is_empty()).then_some(i))
                    .unwrap();
                let mut next = game.clone();
                next.players[me.side].next_opponent = Some(enemy);
                next.players[enemy].seen_board = game.players[enemy].board.clone();
                cases.push((next, me, false, false));
                if let Some(golden) = base_minions().find_map(|d| d.golden) {
                    for card in [catalog.normal_of(golden), golden] {
                        let mut game = game.clone();
                        let mut minion = Minion::new(TARGET, card);
                        minion.add_stats(3, 2);
                        game.players[me.side].board[target] = minion;
                        cases.push((game, me, false, false));
                    }
                }
            }
            "activate" if source.is_minion() => {
                // A legal battlecry target must have an actual, unambiguous script.
                for card in base_minions().filter(|d| {
                    d.cid != catalog.normal_of(me.card) && script(d.cid).is_some_and(|s| {
                        s.battlecry.is_some() && !s.choose_one && s.battlecry_target == TargetSpec::None
                    })
                }).take(3) {
                    let mut triggered = game.clone();
                    triggered.players[me.side].board[target] = Minion::new(TARGET, card.cid);
                    cases.push((triggered, me, false, false));
                }
            }
            "deathrattle" if source.is_minion() => {
                // A previous friendly casualty qualifies by its race at death.
                p.board[target].races = Races::ABERRATION;
                cases.push((game, me, true, true));
            }
            "deathrattle" if source.kind == CardKind::HeroPower => {
                // A granted Deathrattle uses its host's entity, including after
                // the engine moves that host from the warband to the death log.
                me.eid = TARGET;
                me.pos = target;
                p.board[target].gained_dr.push(me.card);
                cases.push((game.clone(), me, true, false));
                cases.push((game, me, true, true));
            }
            "end_of_turn" if source.kind == CardKind::DarkGift => {
                me.eid = TARGET;
                me.pos = target;
                for stage in [1, 2, 3] {
                    let mut game = game.clone();
                    me.data = stage;
                    game.players[me.side].board[target].attach(me.card, stage);
                    cases.push((game, me, false, false));
                }
            }
            "start_of_turn" if source.kind == CardKind::HeroPower => {
                for turn in [2, 3, 5, 8] {
                    let mut game = game.clone();
                    game.turn = turn;
                    cases.push((game, me, false, false));
                }
                if let Some(unit) = base_minions()
                    .find(|d| d.golden.is_some() && taverngym::content::starcraft::is_zerg(d.cid))
                {
                    for card in [unit.cid, unit.golden.unwrap()] {
                        let mut game = game.clone();
                        game.players[me.side].board[target] = Minion::new(TARGET, card);
                        cases.push((game, me, false, false));
                    }
                }
            }
            "on_attach" | "end_of_turn" if source.kind == CardKind::Quest => {
                if let Some(reward) = catalog.iter().find(|d| d.kind == CardKind::QuestReward) {
                    let total = p.board.iter().filter(|m| m.alive())
                        .fold(0i32, |total, m| total.saturating_add(m.atk));
                    for goal in [total.saturating_add(1), total] {
                        let mut game = game.clone();
                        game.players[me.side].quests = vec![taverngym::state::QuestState {
                            card: me.card,
                            reward: reward.cid,
                            progress: 0,
                            goal,
                            data: 0,
                            reward_data: 0,
                        }];
                        cases.push((game, me, false, false));
                    }
                }
            }
            "start_of_turn" if source.kind == CardKind::DarkGift => {
                me.eid = TARGET;
                me.pos = target;
                for card in base_minions()
                    .filter(|d| script(d.cid).is_some_and(|s| s.end_of_turn.is_some()))
                    .take(4)
                {
                    let mut game = game.clone();
                    let mut host = Minion::new(TARGET, card.cid);
                    host.attach(me.card, 0);
                    game.players[me.side].board[target] = host;
                    cases.push((game, me, false, false));
                }
            }
            "on_attach" | "start_of_turn" if source.kind.is_trinket() => {
                if hook == "on_attach" {
                    // Keep the ordinary board cases. A pair may merge immediately
                    // when the newly equipped trinket changes the required count.
                    let pirate = base_minions().find(|d| {
                        d.golden.is_some() && d.races.intersects(Races::PIRATE)
                    }).expect("a pairable pirate for the attach fixture");
                    for copies in [1, 2] {
                        let mut paired = game.clone();
                        let owner = &mut paired.players[me.side];
                        owner.hand.clear();
                        owner.board.clear();
                        for eid in [TARGET, SOURCE].into_iter().take(copies) {
                            owner.board.push(Minion::new(eid, pirate.cid));
                        }
                        cases.push((paired, me, false, false));
                    }
                }
                let p = &mut game.players[me.side];
                if let Some(golden) = base_minions().find_map(|d| d.golden) {
                    p.board[target] = Minion::new(TARGET, golden);
                    cases.push((game, me, false, false));
                }
            }
            "start_of_combat" | "end_of_turn" if source.kind.is_trinket() => {
                let hand_size = p.hand.len();
                if hook == "end_of_turn" {
                    let mut game = game.clone();
                    game.players[me.side].stats.tavern_spells_cast_turn = 3;
                    cases.push((game, me, false, false));
                }
                // Portraits can grant their own companion on acquisition. Use
                // the established attachment hook to obtain that minion.
                if let Some(attach) = script(me.card).and_then(|s| s.on_attach) {
                    game.with_recruit(me.side, |ctx| {
                        ctx.src = Some(me.card);
                        attach(
                            ctx,
                            Me {
                                eid: 0,
                                pos: 0,
                                ..me
                            },
                        );
                    });
                    for entry in game.players[me.side].hand.iter().skip(hand_size) {
                        if let Item::Minion(mut minion) = entry.item.clone() {
                            let mut game = game.clone();
                            let p = &mut game.players[me.side];
                            p.hand.retain(|h| h.hid != entry.hid);
                            minion.eid = TARGET;
                            p.board[target] = minion;
                            cases.push((game, me, hook == "start_of_combat", false));
                        }
                    }
                }
            }
            _ => {}
        }
        cases
    }

    // Include inside rule_checks.rs, which supplies Game, Minion, db, position,
    // draw_position, SOURCE and TARGET. Event construction is independent of the
    // translator and the generated rule bindings.
    use taverngym::{
        cards::CardId,
        engine::Ctx,
        event::{Event, PlayInfo},
        script::FxE,
        types::{Kw, Mech, Races},
    };

    const EVENT_RIVAL: u32 = TARGET + 10;

    fn provider_events(game: &Game, me: Me) -> Vec<Event> {
        let (spell, special, magnetic) = event_cards();
        let mut events = Vec::new();
        for side in [me.side, 1 - me.side] {
            let player = &game.players[side];
            let board_target = &player.board[1];
            let card = board_target.card;
            let enemy_eid = game.players[1 - side].board[1].eid;
            let hid = player.hand[0].hid;
            let spell_hid = player.hand[1].hid;
            events.extend([
                Event::Refreshed { side, auto: false },
                Event::Refreshed { side, auto: true },
                Event::CardAdded { side, hid },
                Event::CardAdded { side, hid: 0 },
                Event::Discarded { side, card },
                Event::Discarded { side, card: spell },
                Event::Discarded {
                    side,
                    card: special,
                },
                Event::Upgraded { side, tier: 2 },
                Event::Upgraded { side, tier: 6 },
            ]);
            for amount in [4, 5, 6, 7, 8, 9, 39, 40, 81] {
                events.push(Event::GoldSpent { side, amount });
            }
            for amount in [0, 1, 3, 12] {
                events.extend([
                    Event::GoldSpent { side, amount },
                    Event::HeroDamaged {
                        side,
                        amount,
                        in_combat: false,
                    },
                    Event::HeroDamaged {
                        side,
                        amount,
                        in_combat: true,
                    },
                ]);
            }
            for (card, eid, sid, price) in [
                (card, hid, player.shop[0].sid, 3),
                (spell, spell_hid, player.shop[1].sid, 1),
                (spell, spell_hid, player.shop[1].sid, 0),
            ] {
                events.extend([
                    Event::Bought {
                        side,
                        card,
                        eid,
                        sid,
                        price,
                    },
                    Event::Discovered {
                        side,
                        card,
                        hid: eid,
                    },
                    Event::Discovered { side, card, hid: 0 },
                ]);
            }
            // Holding every field fixed except for one entity separates a source
            // check from a friendly-side check and includes a failed lookup.
            events.push(Event::SpellCast {
                side,
                card: spell,
                target: 0,
                tavern: true,
                data: 0,
                opt: 0,
            });
            for eid in [board_target.eid, me.eid, enemy_eid, EVENT_RIVAL + 100] {
                let minion = player
                    .board
                    .iter()
                    .find(|m| m.eid == eid)
                    .unwrap_or(board_target);
                let card = minion.card;
                events.extend([
                    Event::Summoned { side, eid },
                    Event::Sold {
                        side,
                        card,
                        eid,
                        atk: minion.atk,
                        hp: minion.hp,
                    },
                    Event::ShieldLost { side, eid },
                    Event::Died {
                        side,
                        eid,
                        card,
                        races: minion.races,
                    },
                    Event::Reborn { side, eid },
                    Event::Magnetized {
                        side,
                        host: eid,
                        card: magnetic,
                    },
                    Event::BattlecryTriggered { side, eid },
                    Event::DeathrattleTriggered { side, eid },
                    Event::GemPlayed { side, target: eid },
                    Event::AttackDone {
                        side,
                        attacker: eid,
                    },
                    Event::CardPlayed { side, card, eid },
                    Event::CardPlayed {
                        side,
                        card: spell,
                        eid,
                    },
                ]);
                for tavern in [false, true] {
                    events.push(Event::Consumed {
                        side,
                        eater: eid,
                        tavern,
                        card,
                        atk: minion.atk,
                        hp: minion.hp,
                        kw: minion.kw,
                    });
                }
                for (card, tavern, data, opt) in [
                    (spell, true, 0, 0),
                    (spell, true, 7, 1),
                    (special, false, 0, 0),
                ] {
                    events.push(Event::SpellCast {
                        side,
                        card,
                        target: eid,
                        tavern,
                        data,
                        opt,
                    });
                }
                for (source, repeated) in [(eid, false), (hid, false), (eid, true)] {
                    let played = PlayInfo {
                        source,
                        card,
                        races: minion.races,
                        atk: minion.atk,
                        tier: minion.tier,
                        golden: minion.golden,
                        battlecry: script(card)
                            .is_some_and(|s| s.battlecry.is_some() && !s.choose_one),
                        repeated,
                    };
                    events.push(Event::Played { side, eid, played });
                }
                for counterpart in [enemy_eid, board_target.eid, me.eid, 0] {
                    events.extend([
                        Event::Attacks {
                            side,
                            attacker: eid,
                            defender: counterpart,
                        },
                        Event::Killed {
                            side,
                            killer: eid,
                            victim: counterpart,
                        },
                        Event::Damaged {
                            side,
                            eid,
                            amount: 3,
                            source: counterpart,
                        },
                    ]);
                }
                events.push(Event::Damaged {
                    side,
                    eid,
                    amount: 0,
                    source: enemy_eid,
                });
            }
        }
        events
    }

    fn event_cards() -> (CardId, CardId, CardId) {
        let spell = db()
            .iter()
            .find(|d| d.kind == CardKind::TavernSpell && d.tier > 0)
            .unwrap()
            .cid;
        let special = db()
            .iter()
            .find(|d| d.kind == CardKind::Spell && d.spellcraft_spell)
            .unwrap()
            .cid;
        let magnetic = db()
            .iter()
            .find(|d| d.is_minion() && d.kw.has(Kw::MAGNETIC))
            .unwrap()
            .cid;
        (spell, special, magnetic)
    }

    // Select catalog representatives for global and tribal filters. Alternate an
    // ordinary minion with a Battlecry minion when the tribe supports it.
    fn provider_event_targets() -> Vec<CardId> {
        [
            Races::NONE,
            Races::BEAST,
            Races::DEMON,
            Races::DRAGON,
            Races::ELEMENTAL,
            Races::MECH,
            Races::MURLOC,
            Races::NAGA,
            Races::PIRATE,
            Races::QUILBOAR,
            Races::UNDEAD,
            Races::ABERRATION,
        ]
        .into_iter()
        .enumerate()
        .filter_map(|(i, race)| {
            let find = |battlecry| {
                db().iter().find(|d| {
                    d.is_minion()
                        && d.normal.is_none()
                        && (1..=6).contains(&d.tier)
                        && d.races == race
                        && (d.mech.has(Mech::BATTLECRY) == battlecry)
                })
            };
            find(i % 2 == 1).or_else(|| find(i % 2 == 0)).map(|d| d.cid)
        })
        .collect()
    }

    fn event_callback_position(card: CardId, golden: bool, target: CardId) -> (Game, Me) {
        let (game, mut me) = position(false);
        let mut game = draw_position(&game);
        let def = db().get(card);
        me.card = card;
        me.golden = golden;
        me.data = 2;
        let body = game.players[0].board[0].card;
        let (spell, _, _) = event_cards();
        for (side, source, target_eid) in [(0, SOURCE, TARGET), (1, EVENT_RIVAL - 1, EVENT_RIVAL)] {
            let mut actor = Minion::new(
                source,
                if side == 0 && def.is_minion() {
                    card
                } else {
                    body
                },
            );
            actor.counter = 1;
            let mut recipient = Minion::new(target_eid, target);
            recipient.atk += 2;
            recipient.hp += 3;
            recipient.max_hp += 3;
            let p = &mut game.players[side];
            p.board.clear();
            let board = vec![actor, recipient.clone()];
            p.hand.clear();
            p.pending.clear();
            p.powers.clear();
            p.trinkets.clear();
            let shop_id = TARGET + 20 + 2 * side as u32;
            recipient.eid = shop_id;
            p.shop = vec![
                taverngym::state::ShopSlot::new(shop_id, Item::Minion(recipient)),
                taverngym::state::ShopSlot::new(shop_id + 1, Item::spell(spell)),
            ];
            game.with_recruit(side, |ctx| {
                ctx.add_to_hand(0, Item::Minion(Minion::new(0, target)))
                    .unwrap();
                ctx.add_to_hand(
                    0,
                    Item::Spell {
                        card: spell,
                        data: 7,
                    },
                )
                .unwrap();
            });
            game.players[side].board = board;
        }
        if def.kind == CardKind::HeroPower {
            game.players[0].powers.push(HeroPowerState::new(card));
        }
        if def.kind.is_trinket() {
            game.players[0].trinkets.push(card);
        }
        if !def.is_minion() {
            me.eid = 0;
        }
        (game, me)
    }

    fn supplemental_event_targets() -> Vec<CardId> {
        use taverngym::script::{Hook, minion_has};

        let mut cards = provider_event_targets();
        cards.extend(
            [
                taverngym::content::compiled::whelp_fixture(),
                db().iter()
                    .find(|d| d.is_minion() && minion_has(&Minion::new(0, d.cid), Hook::Rally)),
                db().iter()
                    .find(|d| d.is_minion() && d.mech.has(Mech::CHOOSE_ONE)),
                db().iter()
                    .find(|d| d.is_minion() && d.mech.has(Mech::MAGNETIC)),
                db().iter()
                    .find(|d| d.is_minion() && d.kw.has(Kw::DIVINE_SHIELD)),
                db().iter().find(|d| {
                    d.is_minion() && script(d.cid).is_some_and(|s| s.deathrattle.is_some())
                }),
            ]
            .into_iter()
            .flatten()
            .map(|d| d.cid),
        );
        cards.sort_unstable_by_key(|c| c.0);
        cards.dedup();
        cards
    }

    fn supplemental_events(initial: &mut Game, me: Me) -> Vec<Event> {
        let (spell, special, _) = event_cards();
        let p = &mut initial.players[me.side];
        let target = p.board[1].clone();
        let card = target.card;
        let eid = target.eid;
        let shop = p.shop[0].sid;
        let hid = p.hand[0].hid;
        p.board[0].counter = 0;
        if let Some(power) = p.powers.first_mut() {
            power.counter = 1;
            power.memory.push(card);
        }
        let mut events = vec![
            Event::Died {
                side: me.side,
                eid,
                card,
                races: target.races,
            },
            Event::Died {
                side: me.side,
                eid: SOURCE,
                card: me.card,
                races: p.board[0].races,
            },
            Event::Summoned { side: me.side, eid },
            Event::AttackDone {
                side: me.side,
                attacker: eid,
            },
            Event::Bought {
                side: me.side,
                card,
                eid: hid,
                sid: shop,
                price: 3,
            },
            Event::Upgraded {
                side: me.side,
                tier: 6,
            },
            Event::CardPlayed {
                side: me.side,
                card,
                eid,
            },
            Event::Attacks {
                side: me.side,
                attacker: eid,
                defender: EVENT_RIVAL,
            },
            Event::Killed {
                side: me.side,
                killer: eid,
                victim: EVENT_RIVAL,
            },
            Event::SpellCast {
                side: me.side,
                card: special,
                target: eid,
                tavern: false,
                data: 0,
                opt: 0,
            },
            Event::SpellCast {
                side: me.side,
                card: spell,
                target: shop,
                tavern: true,
                data: 0,
                opt: 0,
            },
            Event::Damaged {
                side: me.side,
                eid,
                amount: 3,
                source: EVENT_RIVAL,
            },
            Event::Damaged {
                side: me.side,
                eid,
                amount: 2,
                source: EVENT_RIVAL,
            },
        ];
        if target.races.intersects(Races::QUILBOAR)
            && let Some(chosen) = db().iter().find(|d| d.mech.has(Mech::CHOOSE_ONE))
        {
            events.push(Event::CardPlayed {
                side: me.side,
                card: chosen.cid,
                eid,
            });
            events.push(Event::CardPlayed {
                side: me.side,
                card: chosen.cid,
                eid: me.eid,
            });
        }
        let reward = taverngym::cards::cid(taverngym::recruit::TRIPLE_REWARD);
        if p.board[0].card == me.card && db().get(card).golden.is_some() {
            p.pending.push(taverngym::state::Pending::Discover {
                source: reward,
                options: vec![Item::Minion(target.clone())],
            });
            events.push(Event::SpellCast {
                side: me.side,
                card: reward,
                target: 0,
                tavern: false,
                data: 0,
                opt: 0,
            });
        }
        if db().get(me.card).kind == CardKind::Quest
            && let Some(reward) = db().iter().find(|d| d.kind == CardKind::QuestReward)
        {
            p.quests.push(taverngym::state::QuestState {
                card: me.card,
                reward: reward.cid,
                progress: 0,
                goal: 100,
                data: i32::from(target.races.0),
                reward_data: 0,
            });
        }
        if db().get(me.card).kind == CardKind::Spell {
            p.secrets.push(me.card);
        }
        p.stats.minions_played_turn = 1;
        if let Some(quest) = p.quests.iter_mut().find(|q| q.card == me.card) {
            // Include the exact completion boundary for board-total objectives.
            quest.goal = p
                .board
                .iter()
                .filter(|m| m.alive())
                .map(|m| m.atk)
                .sum::<i32>()
                .max(1);
        }
        if script(card).is_some_and(|s| s.rally.is_some())
            && let Some(other) = db()
                .iter()
                .find(|d| d.is_minion() && script(d.cid).is_some_and(|s| s.deathrattle.is_some()))
        {
            p.board.push(Minion::new(TARGET + 30, other.cid));
        }
        events.extend(provider_events(initial, me).into_iter().filter(|event| {
            matches!(event, Event::Played { side, eid: target_id, .. } if *side == me.side && *target_id == eid)
        }));
        if let Some(gem) = db()
            .iter()
            .find(|d| taverngym::content::is_blood_gem(d.cid))
        {
            for side in [me.side, 1 - me.side] {
                let entry = &mut initial.players[side].hand[1];
                entry.item = Item::Spell {
                    card: gem.cid,
                    data: 7,
                };
                events.push(Event::CardAdded {
                    side,
                    hid: entry.hid,
                });
            }
        }
        events
    }

    fn record_event_death(ctx: &mut Ctx<'_>, side: usize, eid: u32) {
        let Some(pos) = ctx.boards[side].iter().position(|m| m.eid == eid) else {
            return;
        };
        let m = ctx.boards[side].remove(pos);
        let deathrattle_cards = if script(m.card).is_some_and(|s| s.deathrattle.is_some()) {
            vec![m.card]
        } else {
            Vec::new()
        };
        ctx.cs[side].dead.push(taverngym::engine::DeadRecord {
            eid,
            card: m.card,
            atk: m.atk,
            max_hp: m.max_hp,
            peak_atk: m.atk + 4,
            peak_hp: m.max_hp + 5,
            gem_atk: 2,
            gem_hp: 3,
            counter: m.counter,
            had_deathrattle: !deathrattle_cards.is_empty(),
            deathrattle_cards,
            races: m.races,
            pos,
        });
    }

    fn apply_event_callback(
        initial: &Game,
        me: Me,
        f: FxE,
        event: &Event,
        combat: bool,
        supplemental: bool,
    ) -> (Vec<u8>, Vec<u8>, String, Vec<Effect>) {
        apply_prepared_event_callback(initial, me, f, event, combat, supplemental, &|_| {})
    }

    fn apply_prepared_event_callback(
        initial: &Game,
        me: Me,
        f: FxE,
        event: &Event,
        combat: bool,
        supplemental: bool,
        prepare: &dyn Fn(&mut Ctx<'_>),
    ) -> (Vec<u8>, Vec<u8>, String, Vec<Effect>) {
        let mut game = initial.clone();
        game.observed_effects.begin();
        // Leave the warbands on Game as well so permanent combat buffs can write
        // to their recruit instances. Compare the combat board independently.
        let boards = [game.players[0].board.clone(), game.players[1].board.clone()];
        let (boards_after, context) = {
            let mut ctx = Ctx::new(&mut game, boards, [Some(0), Some(1)], combat);
            ctx.src = Some(me.card);
            if let Event::SpellCast { target, card, .. } = *event {
                ctx.cast_card = Some(card);
                ctx.cast_from_hand = true;
                ctx.cast_on_friendly = ctx.boards[event.side()].iter().any(|m| m.eid == target);
            }
            if supplemental {
                match *event {
                    Event::Died { side, eid, .. } if combat => {
                        record_event_death(&mut ctx, side, eid);
                    }
                    Event::SpellCast { side, card, .. }
                        if card == taverngym::cards::cid(taverngym::recruit::TRIPLE_REWARD) =>
                    {
                        ctx.cast_hid = initial.players[side].hand[1].hid;
                        if let Some(m) = ctx.minion_mut(me.eid) {
                            m.counter = 1;
                        }
                    }
                    Event::Bought { side, card, .. } if side == me.side => {
                        ctx.set_card_data(side, me.card, i32::from(db().get(card).races.0));
                    }
                    _ => {}
                }
            }
            prepare(&mut ctx);
            f(&mut ctx, me, event);
            (
                serde_json::to_vec(&ctx.boards).unwrap(),
                format!(
                    "{:?} {:?} {:?}",
                    ctx.cs,
                    ctx.cstats,
                    (
                        ctx.truncated,
                        ctx.queued,
                        ctx.shop_fill_cap,
                        &ctx.shop_priority
                    )
                ),
            )
        };
        let mut effects = Vec::new();
        game.observed_effects
            .drain(&mut |effect| effects.push(effect));
        (
            serde_json::to_vec(&game).unwrap(),
            boards_after,
            context,
            effects,
        )
    }

    fn assert_stateful_event_parity(
        card: CardId,
        golden: bool,
        old: FxE,
        new: FxE,
        mask: u32,
    ) -> bool {
        use taverngym::{content, event::ev, script::flag};

        let mut observed = false;
        let mut compare =
            |game: &Game, me: Me, event: Event, combat, setup: &dyn Fn(&mut Ctx<'_>)| {
                let run =
                    |f| apply_prepared_event_callback(game, me, f, &event, combat, false, setup);
                let expected = run(old);
                assert!(
                    expected == run(new),
                    "stateful event mismatch for {card:?}, {event:?}"
                );
                observed |= expected != run(|_, _, _| {});
            };
        let def = db().get(card);
        let target = provider_event_targets()[0];
        let (spell, special, _) = event_cards();

        if mask & ev::BOUGHT != 0 {
            for cost in [2, 3, 4] {
                let Some(offer) = db()
                    .iter()
                    .find(|d| content::is_tavern_spell(d.cid) && d.cost == cost)
                else {
                    continue;
                };
                let (mut game, me) = event_callback_position(card, golden, target);
                let p = &mut game.players[me.side];
                let sid = p.shop.remove(0).sid;
                p.hand.clear();
                let eid = game.with_recruit(me.side, |ctx| {
                    ctx.add_to_hand(0, Item::spell(offer.cid)).unwrap()
                });
                let event = Event::Bought {
                    side: me.side,
                    card: offer.cid,
                    eid,
                    sid,
                    price: cost.into(),
                };
                compare(&game, me, event, false, &|_| {});
            }
        }

        if def.is_minion()
            && mask & ev::BOUGHT != 0
            && let Some(hero) = db().iter().find(|d| d.buddy == Some(db().normal_of(card)))
            && let Some(power) = hero.hero_power
        {
            let (mut game, me) = event_callback_position(card, golden, target);
            let p = &mut game.players[me.side];
            p.hero = Some(hero.cid);
            p.powers.push(HeroPowerState::new(power));
            p.hand.remove(0);
            let offer = p.shop.remove(0);
            let bought = offer.item.card();
            let eid = game.with_recruit(me.side, |ctx| ctx.add_to_hand(0, offer.item).unwrap());
            let event = Event::Bought {
                side: me.side,
                card: bought,
                eid,
                sid: offer.sid,
                price: 3,
            };
            for counter in [1, 0] {
                game.players[me.side].powers[0].counter = counter;
                compare(&game, me, event.clone(), false, &|_| {});
            }
        }

        if def.is_minion() && mask & ev::CARD_PLAYED != 0 {
            let coin = taverngym::cards::cid(content::TAVERN_COIN);
            // The legacy coin is registered as a regular spell. Exercise the
            // entire kind, including generated spells and unrelated controls.
            let spells = db()
                .iter()
                .filter(|d| d.kind == CardKind::Spell)
                .map(|d| d.cid);
            for played in std::iter::once(coin).chain(spells) {
                let (mut game, me) = event_callback_position(card, golden, target);
                let p = &mut game.players[me.side];
                p.gold = 0;
                p.hand[1].item = Item::spell(played);
                let cast = p.hand.remove(1);
                compare(
                    &game,
                    me,
                    Event::CardPlayed {
                        side: me.side,
                        card: cast.item.card(),
                        eid: cast.hid,
                    },
                    false,
                    &|_| {},
                );
            }
        }

        if def.kind.is_trinket() && mask & (ev::DIED | ev::SPELL_CAST) != 0 {
            let (mut fixture, me) = event_callback_position(card, golden, target);
            let hand_len = fixture.players[me.side].hand.len();
            if let Some(attach) = script(card).and_then(|s| s.on_attach) {
                fixture.with_recruit(me.side, |ctx| attach(ctx, me));
            }
            let attached: Vec<_> = fixture.players[me.side]
                .hand
                .iter()
                .skip(hand_len)
                .filter_map(|entry| entry.item.as_minion().map(|m| m.card))
                .collect();
            if mask & ev::DIED != 0 {
                let beast = provider_event_targets()
                    .into_iter()
                    .find(|&c| db().get(c).races.intersects(Races::BEAST))
                    .unwrap();
                let bait = db().iter().find(|d| {
                    d.races == Races::BEAST
                        && d.normal.is_none()
                        && script(d.cid).is_some_and(|s| {
                            s.has_flag(flag::NO_STAT_GAIN) && s.deathrattle.is_some()
                        })
                });
                let (_, me) = event_callback_position(card, golden, beast);
                for dead in attached
                    .iter()
                    .copied()
                    .chain(
                        bait.into_iter()
                            .flat_map(|d| [Some(d.cid), d.golden].into_iter().flatten()),
                    )
                    .chain(std::iter::once(target))
                {
                    let (mut game, _) = event_callback_position(card, golden, beast);
                    let dying = Minion::new(game.alloc_eid(), dead);
                    let event = Event::Died {
                        side: me.side,
                        eid: dying.eid,
                        card: dead,
                        races: dying.races,
                    };
                    compare(&game, me, event.clone(), false, &|_| {});
                    game.players[me.side].board.push(dying);
                    compare(&game, me, event, true, &|ctx| {
                        let eid = ctx.boards[me.side].last().unwrap().eid;
                        record_event_death(ctx, me.side, eid);
                    });
                }
            }
            if mask & ev::SPELL_CAST != 0 {
                for matched in attached {
                    for (cast, tavern) in [(spell, true), (special, false)] {
                        let (mut game, me) = event_callback_position(card, golden, matched);
                        let p = &mut game.players[me.side];
                        p.hand[1].item = Item::spell(cast);
                        let hid = p.hand.remove(1).hid;
                        compare(
                            &game,
                            me,
                            Event::SpellCast {
                                side: me.side,
                                card: cast,
                                target: TARGET,
                                tavern,
                                data: 0,
                                opt: 0,
                            },
                            false,
                            &|ctx| ctx.cast_hid = hid,
                        );
                    }
                }
            }
        }

        if def.kind.is_trinket()
            && mask & ev::DIED != 0
            && let Some(start) = script(card).and_then(|s| s.start_of_combat)
        {
            // Leave a fourth minion to die after combat-start callbacks have
            // saved and removed the leftmost minions.
            let (mut game, me) = event_callback_position(card, golden, target);
            let plain = db()
                .iter()
                .find(|d| d.is_minion() && script(d.cid).is_none())
                .map_or(target, |d| d.cid);
            game.players[me.side].board = (0..4).map(|i| Minion::new(TARGET + i, plain)).collect();
            let survivor = game.players[me.side].board[3].clone();
            let event = Event::Died {
                side: me.side,
                eid: survivor.eid,
                card: survivor.card,
                races: survivor.races,
            };
            for saved in [false, true] {
                for last in [false, true] {
                    let mut game = game.clone();
                    if !last {
                        game.players[me.side]
                            .board
                            .push(Minion::new(TARGET + 4, plain));
                    }
                    compare(&game, me, event.clone(), true, &|ctx| {
                        if saved {
                            start(ctx, me);
                        } else if last {
                            ctx.boards[me.side].retain(|m| m.eid == survivor.eid);
                        }
                        record_event_death(ctx, me.side, survivor.eid);
                    });
                }
            }
        }

        if def.kind.is_trinket()
            && mask & ev::GEM_PLAYED != 0
            && let Some(gem) = db().iter().find(|d| content::is_blood_gem(d.cid))
        {
            let (mut game, me) = event_callback_position(card, golden, target);
            let p = &mut game.players[me.side];
            p.hand[1].item = Item::spell(gem.cid);
            let cast = p.hand.remove(1);
            for (progress, from_hand) in [(8, true), (9, false), (9, true)] {
                compare(
                    &game,
                    me,
                    Event::GemPlayed {
                        side: me.side,
                        target: TARGET,
                    },
                    false,
                    &|ctx| {
                        ctx.set_card_data(me.side, card, progress);
                        ctx.cast_from_hand = from_hand;
                        ctx.cast_card = Some(cast.item.card());
                        ctx.cast_hid = if from_hand { cast.hid } else { 0 };
                    },
                );
            }
        }

        if def.kind == CardKind::Spell && mask & (ev::ATTACKS | ev::DIED) != 0 {
            let (mut game, me) = event_callback_position(card, golden, target);
            let dying = game.players[me.side].board[1].clone();
            let attacker = game.players[1 - me.side].board[1].eid;
            let prior = game.alloc_eid();
            game.players[me.side].board.push(Minion::new(prior, target));
            for armed in [false, true] {
                game.players[me.side].secrets = if armed { vec![card] } else { Vec::new() };
                if mask & ev::ATTACKS != 0 {
                    for (side, attacker, defender) in [
                        (1 - me.side, attacker, dying.eid),
                        (me.side, dying.eid, attacker),
                    ] {
                        compare(&game, me, Event::Attacks { side, attacker, defender }, true, &|_| {});
                    }
                }
                if mask & ev::DIED != 0 {
                    for second in [false, true] {
                        let event = Event::Died {
                            side: me.side, eid: dying.eid, card: dying.card, races: dying.races,
                        };
                        compare(&game, me, event, true, &|ctx| {
                            if second {
                                record_event_death(ctx, me.side, prior);
                            }
                            record_event_death(ctx, me.side, dying.eid);
                        });
                    }
                }
            }
        }

        if def.kind == CardKind::DarkGift && mask & ev::CARD_PLAYED != 0 {
            let (mut game, mut me) = event_callback_position(card, golden, target);
            let p = &mut game.players[me.side];
            let host = &mut p.board[0];
            host.attach(card, 0);
            me.eid = host.eid;
            me.pos = 0;
            me.data = 0;

            for (side, position, triggers) in [
                (me.side, 0, false),
                (1 - me.side, 1, false),
                (me.side, 1, true),
            ] {
                let played = &game.players[side].board[position];
                let event = Event::CardPlayed {
                    side,
                    card: played.card,
                    eid: played.eid,
                };
                let run = |f| apply_event_callback(&game, me, f, &event, false, false);
                let expected = run(old);
                assert!(
                    expected == run(new),
                    "attached card-play event mismatch for {card:?}"
                );
                let changed = expected != run(|_, _, _| {});
                assert_eq!(
                    changed, triggers,
                    "attached card-play eligibility for {card:?}"
                );
                observed |= changed;
            }
        }

        let gold_recheck = ev::SPELL_CAST | ev::SOLD | ev::CARD_PLAYED;
        if def.kind.is_trinket() && mask == gold_recheck {
            let (mut game, me) = event_callback_position(card, golden, target);
            let prize = db()
                .iter()
                .find(|d| d.is_minion() && d.normal.is_none() && d.tier == 5 && d.golden.is_some())
                .expect("gold threshold fixture requires a golden tier-five pair")
                .cid;
            game.universe
                .retain(|&candidate| db().get(candidate).tier != 5 || candidate == prize);
            if !game.universe.contains(&prize) {
                game.universe.push(prize);
            }
            if game.pool.get(prize) == 0 {
                game.pool.put(prize, 1);
            }
            let sold = game.players[me.side].board.remove(1);
            let event = Event::Sold {
                side: me.side,
                card: sold.card,
                eid: sold.eid,
                atk: sold.atk,
                hp: sold.hp,
            };
            let hand_size = game.players[me.side].hand.len();
            for (gold, spent, triggers) in [(14, 0, false), (15, 0, true), (15, 1, false)] {
                // Snapshot immediately after the sale, before its event is dispatched.
                game.players[me.side].gold = gold;
                let setup = |ctx: &mut Ctx<'_>| ctx.set_card_data(me.side, card, spent);
                let run = |f| apply_prepared_event_callback(&game, me, f, &event, false, false, &setup);
                let expected = run(old);
                assert!(
                    expected == run(new),
                    "gold threshold event mismatch for {card:?}"
                );
                let changed = expected != run(|_, _, _| {});
                assert_eq!(
                    changed, triggers,
                    "gold threshold event eligibility for {card:?}"
                );
                if triggers {
                    let after: Game = serde_json::from_slice(&expected.0).unwrap();
                    let hand = &after.players[me.side].hand;
                    assert_eq!(hand.len(), hand_size + 1);
                    let reward = hand.last().unwrap().item.as_minion().unwrap();
                    assert!(reward.golden && reward.tier == 5);
                }
                observed |= changed;
            }
        }
        observed
    }

    fn assert_quest_event_parity(card: CardId, old: FxE, new: FxE, mask: u32) -> bool {
        let Some(reward) = db().iter().find(|d| {
            d.kind == CardKind::QuestReward && script(d.cid).is_some_and(|s| s.on_attach.is_none())
        }) else {
            return false;
        };
        let mut observed = false;
        let goal = db().get(card).quest_goal.max(2);
        let targets = [
            db().iter()
                .find(|d| d.is_minion() && d.normal.is_none() && d.kw.has(Kw::TAUNT)),
            db().iter().find(|d| {
                d.is_minion()
                    && d.normal.is_none()
                    && script(d.cid).is_some_and(|s| s.battlecry.is_some() && !s.choose_one)
            }),
            db().iter().find(|d| {
                d.is_minion()
                    && d.normal.is_none()
                    && !d.races.is_none()
                    && script(d.cid).is_some_and(|s| s.deathrattle.is_some())
            }),
        ];
        for target in targets.into_iter().flatten() {
            let (initial, me) = event_callback_position(card, false, target.cid);
            let first = (0..Races::COUNT)
                .map(|i| 1u16 << i)
                .find(|&bit| target.races.0 & bit != 0)
                .unwrap_or(Races::BEAST.0);
            let second = if first == Races::BEAST.0 {
                Races::MURLOC.0
            } else {
                Races::BEAST.0
            };
            for event in provider_events(&initial, me) {
                if mask & event.kind() == 0 {
                    continue;
                }
                let side = event.side();
                let p = &initial.players[side];
                let target_eid = p.board[1].eid;
                let combat = match event {
                    Event::Attacks {
                        attacker, defender, ..
                    } if attacker == target_eid
                        && defender == initial.players[1 - side].board[1].eid =>
                    {
                        true
                    }
                    Event::Died { eid, .. } if eid == target_eid => true,
                    Event::DeathrattleTriggered { eid, .. }
                        if eid == target_eid
                            && script(target.cid).is_some_and(|s| s.deathrattle.is_some()) =>
                    {
                        true
                    }
                    Event::Summoned { eid, .. } if eid == target_eid => false,
                    Event::Played { eid, played, .. }
                        if eid == target_eid && played.source == target_eid && !played.repeated =>
                    {
                        false
                    }
                    Event::Sold { eid, .. } if eid == target_eid => false,
                    Event::Bought { .. } | Event::Refreshed { .. } | Event::GoldSpent { .. } => {
                        false
                    }
                    Event::SpellCast {
                        tavern: true,
                        target: 0,
                        ..
                    } => false,
                    Event::CardAdded { hid, .. } if hid == p.hand[0].hid => false,
                    _ => continue,
                };
                let mut fixture = initial.clone();
                match event {
                    Event::Sold { .. } => {
                        fixture.players[side].board.remove(1);
                    }
                    Event::Bought { sid, .. } => {
                        fixture.players[side].shop.retain(|slot| slot.sid != sid);
                    }
                    _ => {}
                }
                let setup = |ctx: &mut Ctx<'_>| {
                    if let Event::Died { side, eid, .. }
                    | Event::DeathrattleTriggered { side, eid } = event
                    {
                        record_event_death(ctx, side, eid);
                    }
                };
                for progress in [None, Some(goal - 2), Some(goal - 1)] {
                    let quests = &mut fixture.players[me.side].quests;
                    quests.clear();
                    if let Some(progress) = progress {
                        quests.push(taverngym::state::QuestState {
                            card,
                            reward: reward.cid,
                            progress,
                            goal,
                            data: i32::from(first | second),
                            reward_data: 0,
                        });
                    }
                    let run = |f| {
                        apply_prepared_event_callback(
                            &fixture, me, f, &event, combat, false, &setup,
                        )
                    };
                    let expected = run(old);
                    assert!(
                        expected == run(new),
                        "quest event mismatch for {card:?}, progress {progress:?}, {event:?}"
                    );
                    let changed = expected != run(|_, _, _| {});
                    if progress.is_none() {
                        assert!(!changed, "quest event advanced an inactive quest {card:?}");
                    }
                    observed |= changed;
                }
            }
        }
        observed
    }

    // Returns whether at least one generated input made the original observable.
    // The caller may add a targeted fixture for providers that need more setup.
    fn assert_event_callback_parity(card: CardId, old: FxE, new: FxE) -> bool {
        let mask = script(card).map_or(u32::MAX, |s| s.listens);
        assert_event_callback_parity_mask(card, old, new, mask)
    }

    fn assert_event_callback_parity_mask(card: CardId, old: FxE, new: FxE, mask: u32) -> bool {
        let def = db().get(db().normal_of(card));
        let mut observed = false;
        let targets = provider_event_targets();
        for (card, golden) in std::iter::once((def.cid, false))
            .chain(def.golden.filter(|&c| c != def.cid).map(|c| (c, true)))
        {
            for (n, &target) in targets.iter().enumerate() {
                let (initial, me) = event_callback_position(card, golden, target);
                let mut negative = n == 0;
                for event in provider_events(&initial, me) {
                    let listens = mask & event.kind() != 0;
                    if !listens && !std::mem::take(&mut negative) {
                        continue;
                    }
                    for combat in [false, true] {
                        let expected =
                            apply_event_callback(&initial, me, old, &event, combat, false);
                        assert!(
                            expected
                                == apply_event_callback(&initial, me, new, &event, combat, false),
                            "event mismatch for {:?}, combat {combat}, golden {golden}, {event:?}",
                            me.card
                        );
                        if listens && !observed {
                            observed = expected
                                != apply_event_callback(
                                    &initial,
                                    me,
                                    |_, _, _| {},
                                    &event,
                                    combat,
                                    false,
                                );
                        }
                    }
                }
            }
        }
        let route = taverngym::event::ev::ATTACKS | taverngym::event::ev::KILLED;
        if def.is_minion() && mask & route == route {
            let (initial, me) = event_callback_position(def.cid, false, targets[0]);
            let rival = initial.players[1 - me.side].board[1].eid;
            let others = initial.players[me.side].board[1].eid;
            let killed = Event::Killed {
                side: me.side,
                killer: me.eid,
                victim: rival,
            };
            for attacker in [others, me.eid] {
                let attack = Event::Attacks {
                    side: me.side,
                    attacker,
                    defender: rival,
                };
                let run = |first: FxE, last| {
                    apply_prepared_event_callback(&initial, me, last, &killed, true, false, &|ctx| {
                        first(ctx, me, &attack);
                    })
                };
                let expected = run(old, old);
                assert!(
                    expected == run(new, new),
                    "combat event sequence mismatch for {card:?}"
                );
                observed |= expected != run(old, |_, _, _| {});
            }
        }
        if def.is_minion() && mask & taverngym::event::ev::DISCOVERED != 0 {
            let (mut initial, me) = event_callback_position(def.cid, false, targets[0]);
            let queued = initial.players[me.side].hand.remove(0);
            let hand_space = initial.players[me.side].hand.len()..initial.cfg.hand_size;
            let (spell, _, _) = event_cards();
            initial.with_recruit(me.side, |ctx| {
                for _ in hand_space {
                    ctx.add_to_hand(0, Item::spell(spell)).unwrap();
                }
            });
            let p = &mut initial.players[me.side];
            let event = Event::Discovered {
                side: me.side,
                card: queued.item.card(),
                hid: queued.hid,
            };
            p.queue_marks().push(taverngym::state::QueueMark {
                hid: queued.hid,
                ..Default::default()
            });
            p.hand_queue.push(queued.item);
            let run = |f| apply_event_callback(&initial, me, f, &event, false, false);
            let expected = run(old);
            assert!(
                expected == run(new),
                "queued Discover mismatch for {card:?}"
            );
            observed |= expected != run(|_, _, _| {});
        }
        if def.kind == CardKind::Quest {
            observed |= assert_quest_event_parity(card, old, new, mask);
        }
        if observed {
            return true;
        }
        // Replay stateful event inputs only for callbacks without a baseline
        // positive. Keep both side and mode checks in the original matrix.
        for (card, golden) in std::iter::once((def.cid, false))
            .chain(def.golden.filter(|&c| c != def.cid).map(|c| (c, true)))
        {
            for target in supplemental_event_targets() {
                let (mut initial, me) = event_callback_position(card, golden, target);
                for event in supplemental_events(&mut initial, me) {
                    if mask & event.kind() == 0 {
                        continue;
                    }
                    for combat in [false, true] {
                        let expected =
                            apply_event_callback(&initial, me, old, &event, combat, true);
                        assert!(
                            expected
                                == apply_event_callback(&initial, me, new, &event, combat, true),
                            "supplemental event mismatch for {:?}, combat {combat}, golden {golden}, {event:?}",
                            me.card
                        );
                        if !observed {
                            observed = expected
                                != apply_event_callback(
                                    &initial,
                                    me,
                                    |_, _, _| {},
                                    &event,
                                    combat,
                                    true,
                                );
                        }
                    }
                }
            }
        }
        // A card listening in hand cannot be tested by leaving its source
        // entity on the board. Use the actual hand entity for both callbacks.
        if !observed && def.is_minion() {
            for (kind, golden) in std::iter::once((def.cid, false))
                .chain(def.golden.filter(|&c| c != def.cid).map(|c| (c, true)))
            {
                for target in provider_event_targets() {
                    let (mut initial, mut me) = event_callback_position(kind, golden, target);
                    let events = provider_events(&initial, me);
                    let p = &mut initial.players[me.side];
                    let mut actor = p.board.remove(0);
                    me.eid = p.hand[0].hid;
                    actor.eid = me.eid;
                    p.hand[0].item = Item::Minion(actor);
                    for event in events {
                        if mask & event.kind() == 0
                            || !matches!(event, Event::Played { eid: TARGET, .. })
                        {
                            continue;
                        }
                        let run = |f| apply_event_callback(&initial, me, f, &event, false, false);
                        let expected = run(old);
                        assert!(expected == run(new), "hand event mismatch for {card:?}");
                        observed |= expected != run(|_, _, _| {});
                    }
                }
            }
        }
        if !observed {
            for (kind, golden) in std::iter::once((def.cid, false))
                .chain(def.golden.filter(|&c| c != def.cid).map(|c| (c, true)))
            {
                observed |= assert_stateful_event_parity(kind, golden, old, new, mask);
            }
        }
        observed
    }

    fn assert_host_spell_parity(card: CardId, host: CardId, old: FxT, new: FxT) -> bool {
        let initial = hint_checks::recruit();
        let source = Me {
            side: 0,
            eid: SOURCE,
            card,
            golden: false,
            opt: 0,
            pos: 0,
            data: 0,
        };
        for (board, hand) in [(false, false), (false, true), (true, false), (true, true)] {
            let (mut game, me) = scenario(&initial, source, 0);
            let enemy = game
                .players
                .iter_mut()
                .skip(1)
                .find(|p| p.alive && !p.board.is_empty())
                .unwrap();
            enemy.board[0] = Minion::new(enemy.board[0].eid, host);
            if hand {
                game.with_recruit(0, |ctx| {
                    ctx.add_to_hand(0, Item::Minion(Minion::new(0, host))).unwrap();
                });
            }
            if board {
                // Two copies make the first friendly board position observable.
                for minion in &mut game.players[0].board {
                    *minion = Minion::new(minion.eid, host);
                }
            }
            let run = |f| {
                run_simple_callback(&game, me, f, false, SimpleProbeTarget::Absent, false, false)
            };
            let expected = run(old);
            assert!(
                expected == run(new),
                "host spell mismatch for {card:?}: board {board}, hand {hand}"
            );
            assert_eq!(
                expected != run(|_, _, _| {}),
                board || hand,
                "host spell eligibility for {card:?}: board {board}, hand {hand}"
            );
        }
        true
    }

    fn assert_scheduled_parity(
        card: CardId,
        old: taverngym::content::compiled::ScheduledFlow,
        new: taverngym::content::compiled::ScheduledFlow,
    ) -> bool {
        let initial = hint_checks::recruit();
        let mut observed = false;
        for (variant, target, a, b) in [(0, 0, 0, 0), (1, TARGET, 3, 5), (3, TARGET, 8, 4), (5, TARGET, 7, 2)] {
            let (game, mut me) = scenario(&initial, Me {
                side: 0,
                eid: SOURCE,
                card,
                golden: variant == 5,
                opt: 0,
                pos: 0,
                data: 0,
            }, variant);
            me.eid = target;
            let payload = taverngym::state::Scheduled {
                script: card,
                turns_left: 0,
                target,
                a,
                b,
                if_won: false,
            };
            let run = |callback: taverngym::content::compiled::ScheduledFlow| {
                run_simple_callback(
                    &game,
                    me,
                    |ctx, actor, _| {
                        ctx.cast_card = None;
                        ctx.cast_from_hand = false;
                        ctx.cast_hid = 0;
                        ctx.cast_src = 0;
                        ctx.cast_on_friendly = false;
                        callback(ctx, actor, &payload);
                    },
                    false,
                    SimpleProbeTarget::Absent,
                    false,
                    true,
                )
            };
            let expected = run(old);
            assert!(
                expected == run(new),
                "scheduled result differs for {card:?}, variant {variant}, target {target}, payload {a}/{b}"
            );
            observed |= expected != run(|_, _, _| {});
        }
        observed
    }

#[test]
    fn resolution_registration_parity() {
        use taverngym::content::compiled::{ResolutionCheck, resolution_checks};
        let tests = resolution_checks();
        assert_eq!(tests.len(), 7);
        let mut covered = [0usize; 2];
        for pair in tests {
            match pair {
                ResolutionCheck::Merge(old, new) => {
                    let cards = flow_sources("on_merge", new as usize);
                    assert_eq!(cards.len(), 1);
                    let base = Minion::new(SOURCE, cards[0]);
                    let mut changed = false;
                    for init in [0, 3, 1 | (9 << 15)] {
                        for values in [&[][..], &[0,0,0], &[35,34,36], &[35,36,37], &[9, 13, 4],
                                       &[7 << 15, 3 | (6 << 15), 21]] {
                            let mut initial = base.clone();
                            initial.counter = init;
                            let parts: Vec<_> = values.iter().map(|n| {
                                let mut part = base.clone();
                                part.counter = *n;
                                part
                            }).collect();
                            let mut expected = initial.clone();
                            let mut actual = initial.clone();
                            old(&mut expected, &parts);
                            new(&mut actual, &parts);
                            assert_eq!(serde_json::to_vec(&expected).unwrap(), serde_json::to_vec(&actual).unwrap());
                            changed |= expected.counter != init;
                        }
                    }
                    assert!(changed);
                    covered[0] += 1;
                }
                ResolutionCheck::Pick(old,new) => {
                    let cards = flow_sources("discover_pick", new as usize);
                    assert_eq!(cards.len(), 1);
                    let card = cards[0];
                    let mut changed = false;
                    for variant in 0..6 {
                        let (initial, _) = position(variant == 4);
                        let run = |action:taverngym::script::FxPick| {
                            let mut game=initial.clone();
                            let mut selected=game.players[0].board[1].clone();
                            selected.eid=SOURCE+102;
                            selected.gift_data=if variant==1 {0} else {-(SOURCE as i32)};
                            selected.atk=14;
                            let mut offer=Item::Minion(selected);
                            if variant==2 {
                                let spell=db().iter().find(|d| d.kind==CardKind::TavernSpell).unwrap();
                                offer=Item::Spell{card:spell.cid,data:0};
                            }
                            if db().get(card).is_minion() {
                                game.players[0].board[0]=Minion::new(SOURCE,card);
                            }
                            game.players[0].board[0].counter=if variant==1 {0} else {100};
                            game.players[0].board[0].atk=42;
                            if variant==3 {game.players[0].board.clear();}
                            if variant!=1 && variant!=3 {
                                game.players[0].discover_targets.push((card,TARGET));
                                game.players[0].discover_targets.push((card,SOURCE));
                            }
                            let mut result=None;
                            game.with_recruit(0,|ctx| {result=action(ctx,0,card,offer);});
                            let mut effects=Vec::new();
                            game.observed_effects.drain(&mut |e|effects.push(e));
                            (serde_json::to_vec(&(game,result)).unwrap(),effects)
                        };
                        let expected=run(old);
                        assert!(expected==run(new),"pick {card:?} variant {variant}");
                        changed |= expected!=run(|_,_,_,_| None);
                    }
                    assert!(changed,"unobserved pick {card:?}");
                    covered[1] += 1;
                }
            }
        }
        assert_eq!(covered,[3,4]);
    }

    fn assert_power_usage_lifecycle(card: CardId) -> bool {
        use taverngym::content::compiled::{power_accounting_fixture, with_reference_power_accounting};

        let (power, doubling) = power_accounting_fixture();
        assert_eq!(card, power);
        let mut initial = hint_checks::recruit();
        initial.turn = 4;
        let ordinary = db()
            .iter()
            .find(|d| d.is_minion() && d.normal.is_none() && d.hp > 0 && script(d.cid).is_none())
            .unwrap()
            .cid;
        let other_power = db().iter().find(|d| d.kind == CardKind::HeroPower && d.cid != power)
            .unwrap().cid;
        let player = &mut initial.players[0];
        player.powers = vec![HeroPowerState::new(other_power), HeroPowerState::new(power)];
        player.board = vec![Minion::new(SOURCE, ordinary)];
        player.trinkets.clear();
        let price = initial.hero_power_price(0, 1).unwrap();
        assert!(price > 0);
        let atk = initial.players[0].board[0].atk;
        let hp = initial.players[0].board[0].max_hp;
        for (press, enough, repeats) in [
            (false, true, false),
            (true, false, false),
            (true, true, false),
            (true, true, true),
        ] {
            let run = || {
                let mut game = initial.clone();
                let gold = if enough { price + 1 } else { price - 1 };
                game.players[0].gold = gold;
                if repeats {
                    game.players[0].trinkets.push(doubling);
                }
                game.observed_effects.begin();
                if press {
                    assert_eq!(game.hero_power(0, 1).is_ok(), enough);
                }
                let uses = u32::from(press && enough);
                let player = &game.players[0];
                assert_eq!(player.powers[1].uses_turn, uses);
                assert_eq!(player.powers[1].uses_game, uses);
                assert_eq!(player.powers[0].uses_turn, 0);
                assert_eq!(player.gold, gold - price * uses as i32);
                assert_eq!((player.board[0].atk, player.board[0].max_hp), (atk, hp));
                game.end_turn(0).unwrap();
                let unit = &game.players[0].board[0];
                let buff = game.turn as i32 * uses as i32;
                assert_eq!((unit.atk, unit.max_hp), (atk + buff, hp + buff));
                let mut effects = Vec::new();
                game.observed_effects.drain(&mut |effect| effects.push(effect));
                (serde_json::to_vec(&game).unwrap(), effects)
            };
            assert!(with_reference_power_accounting(run) == run());
        }
        true
    }

    #[test]
    fn hero_power_accounting_preserves_action_and_end_turn() {
        let (card, _) = taverngym::content::compiled::power_accounting_fixture();
        assert!(assert_power_usage_lifecycle(card));
    }

    #[test]
    fn flow_registration_parity() {
        use taverngym::content::compiled::{FlowCheck, flow_checks};
        let tests = flow_checks();
        assert_eq!(tests.len(), 921);
        let mut bindings = 0;
        for (index, (hook, check)) in tests.into_iter().enumerate() {
            let address = match check {
                FlowCheck::Event(_, new) => new as usize,
                FlowCheck::PowerAccounting(new) => new as usize,
                FlowCheck::Scheduled(_, new) => new as usize,
                FlowCheck::Plain(_, entry, _) => entry as usize,
                FlowCheck::Simple(_, new) | FlowCheck::HostSpell(_, new, _) => new as usize,
            };
            let hooks: &[&str] = if hook == "every_turn!" {
                &["on_attach", "start_of_turn"]
            } else {
                std::slice::from_ref(&hook)
            };
            let cards = flow_sources(hooks[0], address);
            assert!(!cards.is_empty(), "unbound program {index} for {hook}");
            for &field in hooks {
                if field != hooks[0] {
                    assert_eq!(
                        flow_sources(field, address),
                        cards,
                        "different cards bind program {index} for {field}"
                    );
                }
                bindings += cards.len();
                for &card in &cards {
                    let observed = match check {
                        FlowCheck::Event(old, new) if field == "persistent_event" => {
                            assert_event_callback_parity_mask(
                                card,
                                old,
                                new,
                                script(card).unwrap().persistent_listens,
                            )
                        }
                        FlowCheck::Event(old, new) => assert_event_callback_parity(card, old, new),
                        FlowCheck::PowerAccounting(_) => assert_power_usage_lifecycle(card),
                        FlowCheck::Scheduled(old, new) => assert_scheduled_parity(card, old, new),
                        FlowCheck::HostSpell(old, new, host) => {
                            assert_host_spell_parity(card, host(), old, new)
                        }
                        FlowCheck::Plain(old, _, new) | FlowCheck::Simple(old, new) => {
                            let normal = assert_simple_callback_parity(card, field, old, new);
                            if taverngym::content::qa_craft_slots().contains(&index) {
                                // Compare the unmodified empty pool first, then require an
                                // observable change in an isolated nonempty input as well.
                                assert!(!normal, "review the frozen pool membership");
                                taverngym::content::qa_with_craft_choices(|| {
                                    assert_simple_callback_parity(card, field, old, new)
                                })
                            } else {
                                normal
                            }
                        }
                    };
                    assert!(observed, "vacuous program {index} for {field}");
                }
            }
        }
        assert_eq!(bindings, 1044);
    }
}
