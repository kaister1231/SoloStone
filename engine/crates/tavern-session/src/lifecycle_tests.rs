//! Check lifecycle writes at the actual mutation boundaries.
use super::*;
use tavern_core::effect::{LifeOp, LifeWrite};
use taverngym::{
    cards::{CardKind, db},
    content::starcraft::morph,
    recruit::magnetize_onto,
    script::script,
    state::{Item, ShopSlot},
};

fn life(g: &mut Game) -> Vec<LifeWrite> {
    take(g)
        .into_iter()
        .filter_map(|e| match e {
            Effect::Life(row) => Some(row),
            _ => None,
        })
        .collect()
}

// Avoid card-specific summons, auras and deathrattles on a fresh reborn body.
fn plain(g: &mut Game) -> Minion {
    let def = db()
        .iter()
        .find(|d| {
            d.kind == CardKind::Minion
                && d.normal.is_none()
                && d.tier == 1
                && d.kw == Kw::NONE
                && script(d.cid).is_none_or(|s| {
                    s.innate == Kw::NONE
                        && s.on_event.is_none()
                        && s.deathrattle.is_none()
                        && s.on_attach.is_none()
                })
        })
        .unwrap();
    let mut m = Minion::new(g.alloc_eid(), def.cid);
    m.set_stats(3, 8);
    m
}

#[test]
fn reborn_is_one_insertion_and_each_body_dies_once() {
    let (mut g, _) = setup();
    let mut original = plain(&mut g);
    original.give(Kw::REBORN);
    let killer = plain(&mut g);
    let (old, src) = (original.eid, killer.eid);
    g.observed_effects.begin();
    let child = {
        let mut c = Ctx::new(&mut g, [vec![], vec![killer]], [Some(3), Some(2)], true);
        assert_eq!(c.summon(0, 0, original), Some(old));
        c.damage(src, old, 99);
        c.resolve_deaths();
        assert_eq!(c.boards[0].len(), 1);
        let child = c.boards[0][0].eid;
        assert_ne!(old, child);
        c.damage(src, child, 99);
        c.resolve_deaths();
        c.resolve_deaths();
        assert!(c.boards[0].is_empty());
        child
    };
    let rows = life(&mut g);
    let [birth, death, rebirth, last] = rows.as_slice() else {
        panic!("expected exactly four lifecycle writes, got {}", rows.len())
    };
    assert_eq!(
        rows.iter()
            .map(|r| (r.op, r.actor, r.target))
            .collect::<Vec<_>>(),
        [
            (LifeOp::Summon, 0, old),
            (LifeOp::Death, src, old),
            (LifeOp::Reborn, old, child),
            (LifeOp::Death, src, child),
        ]
    );
    for r in &rows {
        assert_eq!((r.phase, r.seat), (Phase::Combat, Some(3)));
        assert_eq!((r.zone, r.position), (BuffZone::Board, Some(0)));
    }
    for (entry, exit) in [(birth, death), (rebirth, last)] {
        assert!(entry.before.is_none() && exit.after.is_none());
        assert_eq!(entry.after.unwrap().id, entry.target);
        assert_eq!(exit.before.unwrap().id, exit.target);
    }
    let fresh = rebirth.after.unwrap();
    assert_eq!(fresh.card, birth.after.unwrap().card);
    assert_eq!(fresh.state.health, 1);
    assert_eq!(fresh.state.keywords & Kw::REBORN.0, 0);
}

#[test]
fn rejected_summon_never_creates_a_body() {
    let (mut g, _) = setup();
    let board = (0..g.cfg.board_size).map(|_| plain(&mut g)).collect();
    let extra = plain(&mut g);
    g.observed_effects.begin();
    {
        let mut c = Ctx::new(&mut g, [board, vec![]], [Some(3), None], true);
        assert_eq!(c.summon(0, 0, extra), None);
    }
    assert!(life(&mut g).is_empty());
}

#[test]
fn temporary_effects_expire_once_per_changed_slot_before_refresh() {
    let (mut g, _) = setup();
    let board = plain(&mut g);
    let hand = plain(&mut g);
    let offer = plain(&mut g);
    let (eid, sid, offer_id) = (board.eid, g.alloc_eid(), offer.eid);
    let unchanged = plain(&mut g);
    g.players[0].board = vec![board];
    g.players[0].shop = vec![
        ShopSlot::new(sid, Item::Minion(offer)),
        ShopSlot::new(unchanged.eid, Item::Minion(unchanged)),
    ];
    let hid = g.with_recruit(0, |c| {
        let hid = c.add_to_hand(0, Item::Minion(hand)).unwrap();
        for id in [eid, hid, sid] {
            c.buff_temp(id, 2, 3);
            c.give_kw_temp(id, Kw::DIVINE_SHIELD);
        }
        hid
    });
    g.observed_effects.begin();
    g.start_turn();
    let rows = life(&mut g)
        .into_iter()
        .filter(|r| r.op == LifeOp::Expire && r.seat == Some(0))
        .collect::<Vec<_>>();
    assert_eq!(rows.len(), 3);
    assert_eq!(rows[2].before.unwrap().id, offer_id);
    for (r, slot) in rows.iter().zip([
        (BuffZone::Board, eid),
        (BuffZone::Hand, hid),
        (BuffZone::Shop, sid),
    ]) {
        assert_eq!((r.zone, r.target), slot);
        assert_eq!((r.phase, r.turn), (Phase::Recruit, g.turn));
        let (a, b) = (r.before.unwrap(), r.after.unwrap());
        assert_eq!((a.id, a.card), (b.id, b.card));
        assert_eq!((a.ta, a.th, b.ta, b.th), (2, 3, 0, 0));
        assert_eq!(a.state.attack - b.state.attack, 2);
        assert_eq!(a.state.maximum - b.state.maximum, 3);
        assert_eq!((a.state.shields, b.state.shields), (1, 0));
        assert_eq!(a.state.temporary, Kw::DIVINE_SHIELD.0);
        assert_eq!(b.state.temporary, 0);
    }
}

#[test]
fn magnetic_merge_identifies_component_and_host_without_a_summon() {
    let (mut g, _) = setup();
    let mut host = plain(&mut g);
    host.races = Races::MECH;
    let mut part = plain(&mut g);
    part.give(Kw::MAGNETIC);
    part.give(Kw::TAUNT);
    let (eid, actor, source) = (host.eid, part.eid, part.card.0);
    g.players[0].board = vec![host];
    g.observed_effects.begin();
    g.with_recruit(0, |c| magnetize_onto(c, 0, eid, part));
    let rows = life(&mut g);
    assert_eq!(rows.len(), 1);
    let r = rows[0];
    assert_eq!((r.op, r.target, r.actor), (LifeOp::Magnetic, eid, actor));
    assert_eq!(
        (r.phase, r.seat, r.source),
        (Phase::Recruit, Some(0), Some(source))
    );
    assert_eq!((r.zone, r.position), (BuffZone::Board, Some(0)));
    let (a, b) = (r.before.unwrap(), r.after.unwrap());
    assert_eq!((a.id, b.id), (eid, eid));
    assert_eq!(b.links, a.links + 1);
    assert_eq!(b.state.attack - a.state.attack, 3);
    assert_eq!(b.state.maximum - a.state.maximum, 8);
    assert_ne!(b.state.keywords & Kw::TAUNT.0, 0);
    assert_eq!(b.state.keywords & Kw::MAGNETIC.0, 0);
}

#[test]
fn morph_tracks_shop_handle_and_skips_missing_and_unchanged_forms() {
    let (mut g, _) = setup();
    let offer = plain(&mut g);
    let (eid, old, sid) = (offer.eid, offer.card, g.alloc_eid());
    let new = db()
        .iter()
        .find(|d| d.kind == CardKind::Minion && d.normal.is_none() && d.tier == 2)
        .unwrap()
        .cid;
    g.players[0].shop = vec![ShopSlot::new(sid, Item::Minion(offer))];
    g.observed_effects.begin();
    g.with_recruit(0, |c| {
        morph(c, 0, new);
        morph(c, sid, old);
        morph(c, sid, new);
        morph(c, sid, new);
    });
    let rows = life(&mut g);
    assert_eq!(rows.len(), 1);
    let r = rows[0];
    assert_eq!((r.op, r.target, r.seat), (LifeOp::Transform, sid, Some(0)));
    assert_eq!((r.zone, r.position), (BuffZone::Shop, Some(0)));
    let (a, b) = (r.before.unwrap(), r.after.unwrap());
    assert_eq!((a.id, b.id), (eid, eid));
    assert_eq!((a.card, b.card), (old.0, new.0));
    assert_eq!(
        (a.state.attack, a.state.maximum),
        (b.state.attack, b.state.maximum)
    );
    assert_eq!(g.players[0].shop[0].item.as_minion().unwrap().card, new);
}
