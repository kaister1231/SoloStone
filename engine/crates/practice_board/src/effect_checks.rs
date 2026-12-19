//! Private fixture tests only. No observer or export in either DLL.
use super::*;
use taverngym::cards::CardKind;
use taverngym::script::{Me, script};
use taverngym::state::ModKind;

pub(super) fn vanilla() -> CardId {
    db().iter()
        .find(|d| {
            d.is_minion()
                && d.hp > 0
                && d.kw == taverngym::types::Kw::NONE
                && d.golden.is_some()
                && script(d.cid).is_none()
        })
        .expect("plain control minion")
        .cid
}

#[test]
fn effect_registry() {
    // Walk the database, including entries absent from the registry or layouts.
    // Keep the captured stdout private and emit nothing during regular tests.
    let report = std::env::var_os("TAVERN_QA_EFFECTS").is_some();
    let host = vanilla();
    let mut gifts = 0;
    let mut pending = 0;
    let mut dynamic = 0;
    for d in db().iter() {
        let s = script(d.cid);
        if report {
            let mut hooks = vec![];
            if let Some(sc) = s {
                macro_rules! mark {
                    ($($field:ident),*) => {$(
                        if sc.$field.is_some() { hooks.push(stringify!($field)); }
                    )*};
                }
                mark!(
                    battlecry,
                    deathrattle,
                    start_of_combat,
                    rally,
                    avenge,
                    on_sell,
                    hand_start_of_combat,
                    start_of_turn,
                    end_of_turn,
                    activate,
                    persistent_event,
                    on_fill_shop,
                    on_event,
                    on_attach,
                    spell,
                    hero_power,
                    scheduled,
                    on_create,
                    followup,
                    after_attack,
                    on_stats,
                    on_merge,
                    discover_pick,
                    shown
                );
                if sc.choose_one {
                    hooks.push("choose_one");
                }
                if sc.listens_in_hand {
                    hooks.push("listens_in_hand");
                }
                if hooks.is_empty() {
                    hooks.push("registered");
                }
            }
            let cost = s.and_then(|sc| sc.activate).map_or(-1, |a| a.0);
            println!("HOOK|{}|{}|{cost}", d.id, hooks.join(","));
        }
        if d.kind != CardKind::DarkGift {
            continue;
        }
        gifts += 1;
        let layout = GIFT_LAYOUTS.iter().find(|row| row.0 == d.id);
        if layout.is_none() {
            // The sole known gap has delayed state outside of the host cycle.
            assert!(s.is_some_and(|sc| sc.scheduled.is_some()));
            pending += 1;
        }
        // Synthetic attachments test the actual encoder, not offer eligibility.
        let mut m = Minion::new(901, host);
        m.attach(d.cid, 1);
        m.cycle = 1;
        let counts = GiftCounts {
            battlecries: 11,
            deathrattles: 13,
            spells: 17,
            discards: 19,
        };
        for zone in ['H', 'S', 'B', 'C', 'X'] {
            let mut text = String::new();
            keywords(&mut text, zone, 2, &m, 0, Some(counts)).unwrap();
            let mut rows = text.lines().filter(|r| r.starts_with("ATT|"));
            let row = rows.next().unwrap();
            assert!(rows.next().is_none());
            assert!(row.starts_with(&format!("ATT|{zone}|2|901|0|{}|{}|1|", d.id, d.dbf)));
            let (_, fields) = row.split_once("|G|").unwrap();
            if let Some((_, effect, slots)) = layout {
                let mut parts = fields.split('|');
                assert_eq!(parts.next(), Some(*effect));
                for &slot in slots {
                    use GiftValue::*;
                    let expected = match slot {
                        Printed => "",
                        Remaining(2) => "1",
                        Remaining(_) => panic!("unverified cycle"),
                        GrowthAttack => "2",
                        GrowthHealth => "3",
                        Battlecries => "11",
                        Deathrattles => "13",
                        Spells => "17",
                        Discards => "19",
                    };
                    assert_eq!(parts.next(), Some(expected));
                }
                assert_eq!(parts.next(), None);
                if zone == 'H' && !fields.ends_with("||||") {
                    dynamic += 1;
                }
            } else {
                assert!(fields.is_empty());
            }
            if report && zone == 'H' {
                println!("LAYOUT|{}|{fields}", d.id);
            }
        }
    }
    assert_eq!((gifts, pending, dynamic), (47, 1, 10));
}

// One host, two sources, different bonuses on each axis. An aggregate delta
// cannot distinguish the two applications or the later reset to base stats.
#[test]
fn bonus_counters_and_applications() {
    let mut results = Vec::new();
    for record in [false, true] {
        let mut g = Game::new(722, RulesConfig::from_json(PRESET).unwrap());
        g.cfg.record_log = record;
        g.players[0].pending.clear();
        let host = Minion::new(901, vanilla());
        let base = (host.atk, host.max_hp);
        g.players[0].board.push(host);
        let gem = db().id(taverngym::content::BLOOD_GEM);
        g.with_recruit(0, |c| {
            c.add_to_hand(0, Item::Spell { card: gem, data: 0 })
                .unwrap();
        });
        let spell = db()
            .iter()
            .find(|d| d.kind == CardKind::TavernSpell && d.tier > 0 && d.reachable)
            .unwrap()
            .cid;
        let token = db()
            .iter()
            .find(|d| d.kind == CardKind::TavernSpell && d.tier == 0)
            .unwrap()
            .cid;
        let snapshot = |g: &Game| {
            let mut out = String::new();
            live_numbers(&mut out, g).unwrap();
            out
        };
        assert!(snapshot(&g).lines().any(|l| l == "G|0|0|0|0|0|0"));
        assert!(snapshot(&g).lines().any(|l| l == "V|H|0|1|1"));
        let p = &mut g.players[0].stats;
        (p.gem_atk, p.gem_hp) = (2, 4);
        assert!(snapshot(&g).lines().any(|l| l == "G|2|4|0|0|0|0"));
        let p = &mut g.players[0].stats;
        (p.spell_atk, p.spell_hp) = (7, 9);
        let counters = snapshot(&g);
        assert!(counters.lines().any(|l| l == "G|2|4|7|9|0|0"));
        assert!(counters.lines().any(|l| l == "V|H|0|3|5"));
        g.with_recruit(0, |c| {
            let stats = |m: &Minion| (m.atk - base.0, m.max_hp - base.1);
            assert_eq!(stats(c.minion(901).unwrap()), (0, 0));
            c.src = Some(gem);
            c.play_gem(0, 901);
            let m = c.minion(901).unwrap();
            assert_eq!(stats(m), (3, 5));
            assert_eq!((m.gems, m.gem_atk, m.gem_hp), (1, 3, 5));
            // Exercise the tavern spell modifier path with a synthetic base.
            let me = Me {
                side: 0,
                eid: 0,
                card: spell,
                golden: false,
                opt: 0,
                pos: 0,
                data: 0,
            };
            c.src = Some(spell);
            c.spell_buff(me, 901, 1, 2);
            assert_eq!(stats(c.minion(901).unwrap()), (11, 16));
            // A tierless token of the same catalog kind gets no tavern bonus.
            c.src = Some(token);
            c.spell_buff(Me { card: token, ..me }, 901, 1, 2);
            assert_eq!(stats(c.minion(901).unwrap()), (12, 18));
            c.src = None;
            c.set_stats(901, base.0, base.1);
            let m = c.minion(901).unwrap();
            assert_eq!(stats(m), (0, 0));
            if record {
                let mods: Vec<_> = m
                    .mods
                    .iter()
                    .map(|r| (r.src, r.kind, r.atk, r.hp))
                    .collect();
                assert_eq!(
                    mods,
                    vec![
                        (Some(gem), ModKind::Add, 3, 5),
                        (Some(spell), ModKind::Add, 8, 11),
                        (Some(token), ModKind::Add, 1, 2),
                        (None, ModKind::Set, base.0, base.1)
                    ]
                );
            } else {
                assert!(m.mods.is_empty());
            }
        });
        let after = snapshot(&g);
        assert!(after.lines().any(|l| l == "G|2|4|7|9|0|0"));
        results.push(view(&g).unwrap());
    }
    assert_eq!(results[0], results[1]);
}
