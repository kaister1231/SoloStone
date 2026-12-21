// Preview-only numeric definitions. No localized strings or source table writes.
// IDs and stat deltas are reviewed against the references in README.md.
use super::{RawCard, db};
use crate::{
    engine::Ctx,
    event::{Event, ev},
    script::{Me, Script, TargetSpec},
    types::{EntityId, Kw, Races},
};

// Ordered by hand insertion, not by tier. The distinction matters at the hand limit.
const INVOCATIONS: [(&str, u32, u8, Kw); 4] = [
    ("BG37_890", 135222, 5, Kw::DIVINE_SHIELD),
    ("BG37_893", 135225, 4, Kw::WINDFURY),
    ("BG37_891", 135223, 2, Kw::TAUNT),
    ("BG37_892", 135224, 3, Kw::REBORN),
];

struct Unit {
    id: &'static str,
    dbfs: [u32; 2],
    tier: u8,
    stats: (i32, i32),
    race: &'static str,
    tags: &'static [&'static str],
    script: Script,
}

fn units() -> Vec<Unit> {
    vec![
        Unit {
            id: "BG37_005",
            dbfs: [134521, 134522],
            tier: 2,
            stats: (2, 4),
            race: "DEMON",
            tags: &["RESILIENT"],
            script: Script::EMPTY,
        },
        Unit {
            id: "BG37_006",
            dbfs: [134523, 134524],
            tier: 5,
            stats: (6, 5),
            race: "DEMON",
            tags: &["RESILIENT", "TRIGGER_VISUAL"],
            script: Script {
                listens: ev::ATTACKS,
                on_event: Some(|c, me, e| {
                    if matches!(e, Event::Attacks{defender,..} if *defender == me.eid) {
                        let tier = c.tier(me.side);
                        for _ in 0..me.g() {
                            if let Some(card) = c.random_spell(|d| d.tier <= tier) {
                                c.give_card(me.side, card);
                            }
                        }
                    }
                }),
                ..Script::EMPTY
            },
        },
        Unit {
            id: "BG37_013",
            dbfs: [134537, 134538],
            tier: 5,
            stats: (5, 5),
            race: "ELEMENTAL",
            tags: &[],
            script: Script {
                on_sell: Some(|c, me| {
                    for _ in 0..me.g() {
                        c.give_card(me.side, db().id("BG37_894"));
                    }
                }),
                ..Script::EMPTY
            },
        },
        Unit {
            id: "BG37_014",
            dbfs: [134539, 134540],
            tier: 6,
            stats: (9, 3),
            race: "ELEMENTAL",
            tags: &["DEATHRATTLE"],
            script: Script {
                deathrattle: Some(|c, me| {
                    let played = c
                        .player_ref(me.side)
                        .map_or(0, |p| p.stats.elementals_played);
                    grow_elementals(c, me, 3 + played, 2 + played, me.g());
                }),
                ..Script::EMPTY
            },
        },
        Unit {
            id: "BG37_015",
            dbfs: [134541, 134542],
            tier: 3,
            stats: (3, 3),
            race: "ELEMENTAL",
            tags: &["END_OF_TURN_TRIGGER"],
            script: Script {
                end_of_turn: Some(draw_invocation),
                ..Script::EMPTY
            },
        },
        Unit {
            id: "BG37_016",
            dbfs: [134543, 134544],
            tier: 4,
            stats: (4, 4),
            race: "ELEMENTAL",
            tags: &["BATTLECRY", "DEATHRATTLE"],
            script: Script {
                battlecry: Some(|c, me, _| draw_invocation(c, me)),
                deathrattle: Some(draw_invocation),
                ..Script::EMPTY
            },
        },
        Unit {
            id: "BG37_883",
            dbfs: [135215, 135216],
            tier: 5,
            stats: (4, 9),
            race: "ELEMENTAL",
            tags: &["END_OF_TURN_TRIGGER"],
            script: Script {
                end_of_turn: Some(|c, me| {
                    let kinds = crate::content::distinct_bonus_keywords(c, me.side);
                    grow_elementals(c, me, 4, 3, (1 + kinds) * me.g());
                }),
                ..Script::EMPTY
            },
        },
        Unit {
            id: "BG37_238",
            dbfs: [136260, 136261],
            tier: 1,
            stats: (2, 2),
            race: "PIRATE",
            tags: &["TAUNT"],
            script: Script::EMPTY,
        },
        Unit {
            id: "BG37_314",
            dbfs: [136262, 136263],
            tier: 2,
            stats: (1, 7),
            race: "PIRATE",
            tags: &["TRIGGER_VISUAL"],
            script: Script {
                end_of_turn: Some(|c, me| {
                    if let Some(m) = c.minion_mut(me.eid)
                        && m.counter == 0
                        && m.atk >= 7
                    {
                        m.counter = 1;
                        c.add_max_gold(me.side, me.g());
                    }
                }),
                ..Script::EMPTY
            },
        },
        Unit {
            id: "BG37_001",
            dbfs: [134513, 134514],
            tier: 2,
            stats: (3, 3),
            race: "",
            tags: &["TRIGGER_VISUAL", "DISCOVER"],
            script: Script {
                listens: ev::BOUGHT,
                on_event: Some(|c, me, e| {
                    if matches!(e, Event::Bought{side,..} if *side==me.side)
                        && let Some(m) = c.minion_mut(me.eid)
                        && m.counter < 5
                    {
                        m.counter += 1;
                        if m.counter == 5 {
                            for _ in 0..me.g() {
                                c.discover_minion(me.side, me.card, 3, |d| d.tier == 4);
                            }
                        }
                    }
                }),
                ..Script::EMPTY
            },
        },
        Unit {
            id: "BG37_051",
            dbfs: [134613, 134614],
            tier: 4,
            stats: (6, 4),
            race: "ABERRATION",
            tags: &["DEATHRATTLE"],
            script: Script {
                deathrattle: Some(|c, me| {
                    let Some((attack, _)) = c.deathrattle_stats(me.side, me.eid) else {
                        return;
                    };
                    let token = db().id(crate::content::TENTACLE);
                    for id in c.summon_card(me.side, me.pos, token, (2 * me.g()) as usize) {
                        c.buff(id, attack, 0);
                    }
                }),
                ..Script::EMPTY
            },
        },
        Unit {
            id: "BG37_400",
            dbfs: [136159, 136160],
            tier: 1,
            stats: (2, 3),
            race: "",
            tags: &["TRIGGER_VISUAL"],
            script: Script {
                listens: ev::SUMMONED,
                on_event: Some(|c, me, e| {
                    if matches!(e, Event::Summoned{side,..} if *side==me.side)
                        && c.board_full(me.side)
                        && c.minion(me.eid).is_some_and(|m| m.counter == 0)
                    {
                        c.counter_perm(me.side, me.eid, 1);
                        for id in c.friendly(me.side) {
                            c.buff_perm(me.side, id, 2 * me.g(), me.g());
                        }
                    }
                }),
                ..Script::EMPTY
            },
        },
        Unit {
            id: "BG37_886",
            dbfs: [135872, 135873],
            tier: 4,
            stats: (7, 7),
            race: "ELEMENTAL",
            tags: &["TRIGGER_VISUAL"],
            script: Script {
                listens: ev::BONUS_GAINED,
                on_event: Some(|c, me, e| {
                    if matches!(e,Event::BonusGained{side} if *side==me.side)
                        && c.minion(me.eid).is_some_and(|m| m.counter < 8)
                        && c.counter_perm(me.side, me.eid, 1) == 8
                    {
                        for _ in 0..me.g() {
                            c.give_card(me.side, db().id("BG26_175"));
                        }
                    }
                }),
                ..Script::EMPTY
            },
        },
        Unit {
            id: "BG37_887",
            dbfs: [135874, 135875],
            tier: 3,
            stats: (6, 5),
            race: "ELEMENTAL",
            tags: &["TRIGGER_VISUAL"],
            script: Script {
                listens: ev::BONUS_GAINED,
                on_event: Some(|c, me, e| {
                    if matches!(e,Event::BonusGained{side} if *side==me.side) {
                        for _ in 0..me.g() {
                            c.buff(me.eid, 3, 4);
                        }
                    }
                }),
                ..Script::EMPTY
            },
        },
        Unit {
            id: "BG37_888",
            dbfs: [135876, 135877],
            tier: 6,
            stats: (6, 6),
            race: "ELEMENTAL",
            tags: &["TRIGGER_VISUAL"],
            script: Script {
                listens: ev::BONUS_GAINED,
                on_event: Some(|c, me, e| {
                    if matches!(e,Event::BonusGained{side} if *side==me.side) {
                        for _ in 0..me.g() {
                            for id in c.friendly(me.side) {
                                c.buff(id, 6, 6);
                            }
                        }
                    }
                }),
                ..Script::EMPTY
            },
        },
        Unit {
            id: "BG37_054",
            dbfs: [134619, 134620],
            tier: 4,
            stats: (2, 7),
            race: "ABERRATION",
            tags: &["AVENGE"],
            script: Script {
                avenge: Some((3, 3, |c, me| {
                    let value = 7 * me.g();
                    crate::content::buff_deity(c, me.side, me.eid, Some(me.card), value, value);
                })),
                ..Script::EMPTY
            },
        },
        Unit {
            id: "BG37_052",
            dbfs: [134615, 134616],
            tier: 5,
            stats: (4, 8),
            race: "ABERRATION",
            tags: &["ACTIVATE"],
            script: Script {
                activate: Some((0, TargetSpec::Hand, |c, me, target| {
                    let Some(p) = c.player_ref(me.side) else {
                        return;
                    };
                    let Some(i) = p.hand.iter().position(|h| h.hid == target) else {
                        return;
                    };
                    // Select by original identity even if a discard adds a card or consumes a linked card.
                    let ids: Vec<_> = p.hand[i.saturating_sub(1)..(i + 2).min(p.hand.len())]
                        .iter()
                        .map(|h| h.hid)
                        .collect();
                    for hid in ids {
                        if crate::recruit::discard_card(c, me.side, hid).is_some() {
                            c.gain_gold(me.side, me.g());
                        }
                    }
                })),
                ..Script::EMPTY
            },
        },
        Unit {
            id: "BG37_512",
            dbfs: [135981, 135982],
            tier: 3,
            stats: (5, 1),
            race: "ABERRATION",
            tags: &["ACTIVATE", "REBORN"],
            script: Script {
                activate: Some((0, TargetSpec::Hand, |c, me, target| {
                    if crate::recruit::discard_card(c, me.side, target).is_some() {
                        let ids = c.friendly_where(me.side, |m| m.is(Races::ABERRATION));
                        for id in ids.into_iter().take(me.g() as usize) {
                            c.give_kw_temp(id, Kw::REBORN);
                        }
                    }
                })),
                ..Script::EMPTY
            },
        },
        Unit {
            id: "BG37_514",
            dbfs: [135985, 135986],
            tier: 5,
            stats: (5, 3),
            race: "ABERRATION",
            tags: &["BATTLECRY", "DEATHRATTLE"],
            script: Script {
                battlecry: Some(|c, me, _| give_ooze(c, me)),
                deathrattle: Some(give_ooze),
                ..Script::EMPTY
            },
        },
        Unit {
            id: "BG37_521",
            dbfs: [136344, 136345],
            tier: 4,
            stats: (4, 6),
            race: "ABERRATION",
            tags: &["BACON_RALLY"],
            script: Script {
                rally: Some(|c, me, _| give_ooze(c, me)),
                ..Script::EMPTY
            },
        },
        Unit {
            id: "BG37_050",
            dbfs: [134611, 134612],
            tier: 3,
            stats: (1, 6),
            race: "ABERRATION",
            tags: &["TRIGGER_VISUAL"],
            script: Script {
                listens: ev::SUMMONED,
                on_event: Some(|c, me, e| {
                    if let Event::Summoned { side, eid } = *e
                        && side == me.side
                        && eid != me.eid
                        && c.minion(eid).is_some_and(|m| m.is(Races::ABERRATION))
                    {
                        let n = me.g();
                        c.buff(me.eid, 2 * n, n);
                        crate::content::buff_deity(c, me.side, me.eid, Some(me.card), 2 * n, n);
                    }
                }),
                ..Script::EMPTY
            },
        },
    ]
}

const OOZE: &str = "BG36_305";

fn give_ooze(c: &mut Ctx, me: Me) {
    for _ in 0..me.g() {
        c.give_card(me.side, db().id(OOZE));
    }
}

pub(crate) fn discard_ooze(c: &mut Ctx, side: usize, card: super::CardId) {
    let Some(p) = c.player(side) else { return };
    p.stats.oozes_discarded = p.stats.oozes_discarded.saturating_add(1);
    let n = p.stats.oozes_discarded;
    let atk = n.saturating_mul(2);
    for eid in c.friendly(side) {
        c.buff(eid, atk, n);
    }
    crate::content::buff_deity(c, side, 0, Some(card), atk, n);
}

fn grow_elementals(c: &mut Ctx, me: Me, atk: i32, hp: i32, times: i32) {
    for _ in 0..times {
        for eid in c.friendly_where(me.side, |m| m.is(Races::ELEMENTAL)) {
            c.buff(eid, atk, hp);
        }
    }
}

fn draw_invocation(c: &mut Ctx, me: Me) {
    for _ in 0..me.g() {
        let id = INVOCATIONS[c.g.rng.below(INVOCATIONS.len())].0;
        c.give_card(me.side, db().id(id));
    }
}

fn invoke(c: &mut Ctx, me: Me, t: EntityId) {
    let id = db().get(me.card).id.as_str();
    let &(_, _, tier, kw) = INVOCATIONS
        .iter()
        .find(|r| r.0 == id)
        .expect("registered invocation");
    let stats = i32::from(tier) + 1;
    let elemental = c.find_any(t).is_some_and(|m| m.is(Races::ELEMENTAL));
    c.spell_buff(me, t, stats, stats);
    if elemental {
        c.give_kw_temp(t, kw);
    }
}

pub(crate) fn scripts() -> Vec<(&'static str, Script)> {
    let mut out: Vec<_> = units().into_iter().map(|u| (u.id, u.script)).collect();
    out.push((OOZE, Script::EMPTY));
    for (id, _, _, _) in INVOCATIONS {
        out.push((
            id,
            Script {
                spell: Some(invoke),
                spell_target: TargetSpec::FriendlyOrTavern,
                ..Script::EMPTY
            },
        ));
    }
    out.push((
        "BG37_894",
        Script {
            spell: Some(|c, me, _| {
                for (id, _, _, _) in INVOCATIONS {
                    c.give_card(me.side, db().id(id));
                }
            }),
            ..Script::EMPTY
        },
    ));
    out
}

pub(super) fn extend(rows: &mut Vec<RawCard>) {
    for (id, grade) in [("BGFYM_002t", 1), ("BGFYM_002t_G", 2)] {
        let row = rows
            .iter_mut()
            .find(|r| r.id == id)
            .expect("tentacle input");
        assert_eq!((row.atk, row.hp), (0, 2 * grade));
        assert_eq!(row.keywords, ["TAUNT"]);
        row.keywords.clear();
        (row.atk, row.hp) = (grade, grade);
    }
    let mut push = |mut row: RawCard| {
        assert!(
            !rows.iter().any(|r| r.id == row.id || r.dbf == row.dbf),
            "S15 collision {}",
            row.id
        );
        row.reachable = true;
        row.name = row.id.clone();
        rows.push(row);
    };
    for u in units() {
        for (i, dbf) in u.dbfs.into_iter().enumerate() {
            let normal = i == 0;
            let grade = i as i32 + 1;
            let gold = format!("{}_G", u.id);
            push(RawCard {
                id: if normal {
                    u.id.to_owned()
                } else {
                    gold.clone()
                },
                dbf,
                kind: "minion".into(),
                tier: u.tier,
                atk: u.stats.0 * grade,
                hp: u.stats.1 * grade,
                races: if u.race.is_empty() {
                    vec![]
                } else {
                    vec![u.race.into()]
                },
                keywords: u.tags.iter().map(|s| s.to_string()).collect(),
                pools: if normal {
                    vec!["minion".into()]
                } else {
                    vec![]
                },
                pool_tag: u8::from(normal),
                normal: if normal { String::new() } else { u.id.into() },
                golden: if normal { gold } else { String::new() },
                ..Default::default()
            });
        }
    }
    // Generated only. No shop flag and no golden link.
    push(RawCard {
        id: OOZE.into(),
        dbf: 132156,
        kind: "minion".into(),
        tier: 1,
        atk: 2,
        hp: 1,
        races: vec!["ABERRATION".into()],
        ..Default::default()
    });
    let mut spell = |id: &str, dbf, tier, cost| {
        push(RawCard {
            id: id.into(),
            dbf,
            kind: "tavern_spell".into(),
            tier,
            cost,
            pools: vec!["spell".into()],
            assoc: vec!["ELEMENTAL".into()],
            lobby_req: vec!["ELEMENTAL".into()],
            ..Default::default()
        })
    };
    for (id, dbf, tier, _) in INVOCATIONS {
        spell(id, dbf, tier, 1);
    }
    spell("BG37_894", 135226, 5, 3);
}
