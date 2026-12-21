//! Check the projected v1 hints, including transitions that must remove them.
use super::*;
use crate::{Historical, exports::Provider};
use taverngym::{
    cards::{CardDef, CardKind},
    script::{TargetSpec, script},
    state::ShopSlot,
    types::{Mech, Races},
};

pub(super) fn recruit() -> Game {
    let mut game = Game::new(722, RulesConfig::from_json(PRESET).unwrap());
    for seat in 0..game.players.len() {
        game.choose(seat, 0).unwrap();
    }
    let p = &mut game.players[0];
    p.pending.clear();
    p.powers.clear();
    p.shop.clear();
    p.hand.clear();
    p.board.clear();
    game
}

fn field<'a>(text: &'a str, prefix: &str) -> &'a str {
    let mut rows = text.lines().filter_map(|row| row.strip_prefix(prefix));
    let first = rows.next().expect("missing projection row");
    assert!(rows.next().is_none(), "duplicate projection row");
    first.split('|').next().unwrap()
}

#[test]
fn combined_is_an_instance_flag_separate_from_choose_one() {
    let mut g = recruit();
    let card = db()
        .iter()
        .find(|d| {
            d.kind == CardKind::Minion
                && d.normal.is_none()
                && d.mech.has(Mech::CHOOSE_ONE)
                && script(d.cid).is_some_and(|s| s.choose_one)
        })
        .expect("missing choose-one sample")
        .cid;
    g.with_recruit(0, |c| {
        let m = c.new_minion(0, card);
        c.add_to_hand(0, Item::Minion(m)).unwrap();
    });
    for (combined, temporary, expected) in [
        (false, false, None),
        (true, false, Some("F|0|1|0|0")),
        (false, true, Some("F|0|0|1|0")),
        (false, false, None),
    ] {
        let hand = &mut g.players[0].hand[0];
        hand.combined = combined;
        hand.temporary = temporary;
        let output = view(&g).unwrap();
        assert!(
            field(&output, "K|H|0|")
                .split(',')
                .any(|f| f == "CHOOSE_ONE")
        );
        let mut flags = output.lines().filter(|row| row.starts_with("F|0|"));
        assert_eq!(flags.next(), expected);
        assert!(flags.next().is_none());
    }
}

// Match CardDb's ordered, NUL-separated FNV-1a fingerprint. Check every
// candidate before taking the first so a changed locator cannot swap samples.
#[track_caller]
fn checked_samples(
    matches: impl Fn(&CardDef) -> bool,
    count: usize,
    fingerprint: u64,
) -> Vec<&'static CardDef> {
    let samples: Vec<_> = db().iter().filter(|d| matches(d)).collect();
    let mut hash = 0xcbf2_9ce4_8422_2325u64;
    for d in &samples {
        for b in d.id.bytes().chain(std::iter::once(0)) {
            hash = (hash ^ u64::from(b)).wrapping_mul(0x0100_0000_01b3);
        }
    }
    assert_eq!(
        (samples.len(), hash),
        (count, fingerprint),
        "hint sample drift"
    );
    samples
}

#[test]
fn discovered_choices_arrive_combined_without_mutating_sibling_cards() {
    // Locate the discover source without embedding a fixture identifier. Let
    // the real pick handler set combined, including on a discovered spell.
    let sources = checked_samples(
        |d| {
            d.kind == CardKind::TavernSpell
                && d.reachable
                && script(d.cid).is_some_and(|s| s.spell.is_some() && !s.choose_one)
                && d.display().text.contains("Discover")
                && d.display().text.contains("Choose One")
        },
        1,
        0x2e4a_2218_f70b_9136,
    );
    let mut checked = 0;
    for d in checked_samples(
        |d| d.reachable && script(d.cid).is_some_and(|s| s.choose_one),
        19,
        0x9549_ed5d_ec55_4aa3,
    ) {
        let mut g = recruit();
        g.with_recruit(0, |c| {
            let first = if d.is_minion() {
                Item::Minion(c.new_minion(0, d.cid))
            } else {
                Item::Spell {
                    card: d.cid,
                    data: 0,
                }
            };
            c.add_to_hand(0, first).unwrap();
            let second = if d.is_minion() {
                Item::Minion(c.new_minion(0, d.cid))
            } else {
                Item::Spell {
                    card: d.cid,
                    data: 0,
                }
            };
            c.take_discover_pick(0, sources[0].cid, second);
        });
        let out = view(&g).unwrap();
        for prefix in ["K|H|0|", "K|H|1|"] {
            assert!(
                field(&out, prefix)
                    .split(',')
                    .any(|tag| tag == "CHOOSE_ONE")
            );
        }
        assert_eq!(
            out.lines()
                .filter(|l| l.starts_with("F|"))
                .collect::<Vec<_>>(),
            ["F|1|1|0|0"]
        );
        g.players[0].hand.remove(1);
        assert!(!view(&g).unwrap().lines().any(|l| l.starts_with("F|")));
        checked += 1;
    }
    assert_eq!(checked, 19);
}

#[test]
fn conditional_double_choice_has_a_distinct_preview_boundary() {
    // Select the two growth cases in the pinned fixture. Text is only a
    // locator. Play through Game and inspect typed state and the real view.
    let both = |kind, fingerprint| {
        checked_samples(
            |d| {
                d.kind == kind
                    && d.reachable
                    && !d.is_golden()
                    && d.display().text.contains("both effects")
            },
            1,
            fingerprint,
        )[0]
        .cid
    };
    let turn = both(CardKind::Minion, 0x2429_bd42_8ea8_593d);
    let trinket = both(CardKind::TrinketGreater, 0xd076_dbb3_7ff9_82d6);
    let discover = both(CardKind::TavernSpell, 0x2e4a_2218_f70b_9136);
    for (needle, growth, fingerprint) in [
        ("Your Tavern spells", "G|0|0|1|1|0|0", 0x2dcc_0192_a0b6_f8d0),
        ("Your Blood Gems", "G|1|1|0|0|0|0", 0xf862_2b0f_6f66_16d6),
    ] {
        let card = checked_samples(
            |d| {
                d.is_minion()
                    && d.reachable
                    && !d.is_golden()
                    && script(d.cid).is_some_and(|s| s.choose_one)
                    && d.display().text.contains(needle)
            },
            1,
            fingerprint,
        )[0]
        .cid;
        for mode in ["ordinary", "discover", "turn", "trinket"] {
            let mut g = recruit();
            if mode == "turn" {
                let mut source = Minion::new(1001, turn);
                source.counter = 1;
                g.players[0].board.push(source);
            } else if mode == "trinket" {
                g.players[0].trinkets.push(trinket);
            }
            g.with_recruit(0, |c| {
                let item = Item::Minion(c.new_minion(0, card));
                if mode == "discover" {
                    c.take_discover_pick(0, discover, item);
                } else {
                    c.add_to_hand(0, item).unwrap();
                }
            });
            let before = view(&g).unwrap();
            assert_eq!(before, view(&g).unwrap());
            assert!(before.lines().any(|l| l == "G|0|0|0|0|0|0"));
            // Pin the existing omission for conditional sources. Do not call
            // choose_both from a preview, since that would spend a charge.
            assert_eq!(
                before.lines().any(|l| l.starts_with("F|0|1|")),
                mode == "discover"
            );
            if mode == "turn" {
                assert_eq!(g.players[0].board[0].counter, 1);
            }
            let pos = g.players[0].board.len();
            g.play(0, 0, pos).unwrap();
            let p = &g.players[0];
            if mode == "ordinary" {
                assert!(matches!(p.pending.last(), Some(Pending::ChooseOne { .. })));
                continue;
            }
            assert!(p.pending.is_empty());
            if mode == "turn" {
                assert_eq!(p.board[0].counter, 0);
            }
            assert!(view(&g).unwrap().lines().any(|l| l == growth));
            if needle == "Your Blood Gems" {
                assert_eq!(p.hand.len(), 4);
                assert!(
                    p.hand
                        .iter()
                        .all(|h| taverngym::content::is_blood_gem(h.item.card()))
                );
            }
        }
    }
}

#[test]
fn shop_and_discovery_arrows_follow_owned_copies() {
    let mut g = recruit();
    g.cfg.triple_copies = 3;
    let card = db()
        .iter()
        .find(|d| {
            d.kind == CardKind::Minion
                && d.tier == 1
                && d.normal.is_none()
                && d.golden.is_some()
                && !d.races.intersects(Races::ELEMENTAL)
                && script(d.cid).is_none_or(|s| s.discover_pick.is_none())
        })
        .expect("missing ordinary triple sample")
        .cid;
    let item = |eid| Item::Minion(Minion::new(eid, card));
    g.players[0].shop.push(ShopSlot::new(1000, item(1000)));
    g.players[0].pending.push(Pending::Discover {
        source: card,
        options: vec![item(1001)],
    });
    for copies in [0, 1, 2, 1, 0] {
        g.players[0].board = (0..copies).map(|i| Minion::new(1002 + i, card)).collect();
        let output = view(&g).unwrap();
        for prefix in ["K|S|0|", "K|C|0|"] {
            let has = |tag: &str| field(&output, prefix).split(',').any(|f| f == tag);
            assert_eq!(has("BACON_PAIR_CANDIDATE"), copies == 1);
            assert_eq!(has("BACON_TRIPLE_CANDIDATE"), copies == 2);
        }
    }
}

#[test]
fn shop_activation_cost_is_not_a_use_action() {
    let mut g = recruit();
    let mut offers = 0;
    for d in db().iter().filter(|d| d.is_minion()) {
        let expected = script(d.cid).and_then(|s| s.activate).map_or(-1, |a| a.0);
        assert_eq!(Historical.activation_cost(&d.id), expected);
        if expected >= 0 {
            g.players[0].shop = vec![ShopSlot::new(1200, Item::Minion(Minion::new(1200, d.cid)))];
            let out = view(&g).unwrap();
            assert_eq!(Historical.activation_cost(field(&out, "S|0|")), expected);
            assert!(
                !out.lines()
                    .any(|l| l.starts_with("A|") && l.split('|').nth(2) == Some("use"))
            );
            offers += 1;
        }
    }
    let preview = db().find("BG37_052").is_some();
    if preview {
        for id in ["BG37_052", "BG37_052_G", "BG37_512", "BG37_512_G"] {
            assert_eq!(Historical.activation_cost(id), 0);
        }
    }
    assert_eq!(offers, if preview { 60 } else { 56 });
    g.players[0].shop.clear();
    let (card, cost) = db()
        .iter()
        .find_map(|d| {
            let (cost, target, _) = script(d.cid)?.activate?;
            (d.kind == CardKind::Minion
                && d.normal.is_none()
                && cost > 0
                && target == TargetSpec::None)
                .then_some((d.cid, cost))
        })
        .expect("missing untargeted activation sample");
    let has_use = |text: &str| {
        text.lines()
            .any(|row| row.starts_with("A|") && row.split('|').nth(2) == Some("use"))
    };
    g.players[0].gold = cost;
    g.players[0]
        .shop
        .push(ShopSlot::new(1100, Item::Minion(Minion::new(1100, card))));
    let output = view(&g).unwrap();
    assert_eq!(Historical.activation_cost(field(&output, "S|0|")), cost);
    assert!(!has_use(&output));
    let item = g.players[0].shop.pop().unwrap().item;
    g.players[0].board.push(item.as_minion().unwrap().clone());
    assert!(has_use(&view(&g).unwrap()));
    g.players[0].gold -= 1;
    assert!(!has_use(&view(&g).unwrap()));
    // A zero cost still means that the offer carries an ability.
    let free = db()
        .iter()
        .find(|d| {
            d.kind == CardKind::Minion
                && script(d.cid).is_some_and(|s| matches!(s.activate, Some((0, _, _))))
        })
        .expect("missing free activation sample");
    g.players[0].board.clear();
    g.players[0].shop.push(ShopSlot::new(
        1101,
        Item::Minion(Minion::new(1101, free.cid)),
    ));
    let output = view(&g).unwrap();
    assert_eq!(Historical.activation_cost(field(&output, "S|0|")), 0);
    assert!(!has_use(&output));
}

#[test]
fn demo_choice_and_gems() {
    let mut g = recruit();
    let food = db().id("BG30_123");
    g.with_recruit(0, |c| {
        let card = c.new_minion(0, food);
        c.add_to_hand(0, Item::Minion(card)).unwrap();
        let mut m = c.new_minion(0, db().id("BG31_327"));
        m.counter = 1;
        m.gems = 2;
        m.gem_atk = 6;
        m.gem_hp = 8;
        c.boards[0].push(m);
    });
    let text = view(&g).unwrap();
    assert!(text.contains("GLOW|B|0") && text.contains("GLOW|H|0"));
    assert!(text.contains("|GEM||6|8"));
    assert_eq!(g.players[0].board[0].counter, 1);
    g.players[0].board[0].counter = 0;
    assert!(!view(&g).unwrap().contains("GLOW|"));
    let eid = g.players[0].board[0].eid;
    g.players[0].pending.push(Pending::ChooseOne {
        card: food, cont: Continuation::Battlecry { eid, opt: 0, played: None },
    });
    for (golden, expected) in [(false, "V|C|0|1|1\nV|C|1|4"), (true, "V|C|0|2|2\nV|C|1|8")] {
        g.players[0].board[0].golden = golden;
        assert!(view(&g).unwrap().contains(expected));
    }
}
