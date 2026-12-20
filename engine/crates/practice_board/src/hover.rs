//! Optional detail for the native enchantment banner. The engine still owns all stats.
use super::{Minion, db};
use std::{collections::BTreeMap, fmt::Write};
use taverngym::{state::ModKind, types::Kw};

pub(super) fn write_changes(out: &mut String, zone: char, slot: usize, m: &Minion) -> Option<()> {
    let base = db().get(m.card);
    let mut rows = BTreeMap::new();
    // A set replaces earlier changes. Use the last absolute value as the new
    // baseline and never show replaced bonuses as still active.
    let reset = m.mods.iter().rposition(|x| x.kind == ModKind::Set);
    let mut atk = i64::from(base.atk);
    let mut hp = i64::from(base.hp);
    for change in &m.mods[reset.unwrap_or(0)..] {
        let src = change.src.map_or("", |c| db().get(c).id.as_str());
        let kind = match change.kind {
            ModKind::Set => {
                atk = change.atk.into();
                hp = change.hp.into();
                if (change.atk, change.hp) == (base.atk, base.hp) {
                    continue;
                }
                "SET"
            }
            ModKind::Add => "ADD",
            ModKind::Tavern => "SHOP",
            ModKind::Merge => "MERGE",
            ModKind::Magnetic => "MAGNET",
        };
        if change.kind != ModKind::Set {
            atk += i64::from(change.atk);
            hp += i64::from(change.hp);
        }
        let sum = rows.entry((kind, src)).or_insert((0i64, 0i64));
        sum.0 += i64::from(change.atk);
        sum.1 += i64::from(change.hp);
    }
    // SET already includes global, temporary and held bonuses at the time of the write.
    if reset.is_none() {
        for (kind, a, h) in [
            ("GLOBAL", m.pbonus_atk, m.pbonus_hp),
            ("TEMP", m.temp_atk, m.temp_hp),
            ("HELD", m.tavern_held_atk, m.tavern_held_hp),
        ] {
            if a != 0 || h != 0 {
                rows.insert((kind, ""), (a.into(), h.into()));
                atk += i64::from(a);
                hp += i64::from(h);
            }
        }
    }
    // Gems and magnetizations already contribute to mods. Never add their totals twice.
    // Damage reduces current HP, not the buff on the card.
    let rest = (i64::from(m.atk) - atk, i64::from(m.max_hp) - hp);
    if rest != (0, 0) {
        rows.insert(("OTHER", ""), rest);
    }
    for name in Kw::NAMES {
        let kw = Kw::from_name(name);
        if m.has(kw) && !base.kw.has(kw) {
            let kind = if m.temp_kw.has(kw) { "TEMP_KW" } else { "KW" };
            rows.insert((kind, name.as_ref()), (1, 0));
        }
    }
    for &card in &m.gained_dr {
        rows.entry(("DR", db().get(card).id.as_str())).or_default().0 += 1;
    }
    rows.retain(|(kind, _), v| *kind == "SET" || *v != (0, 0));
    if rows.is_empty() {
        return Some(());
    }
    write!(out, "MOD|{zone}|{slot}|{}", m.eid).ok()?;
    for ((kind, source), (a, h)) in rows {
        write!(out, "|{kind},{source},{a},{h}").ok()?;
    }
    out.push('\n');
    Some(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use super::super::effect_checks::vanilla;

    #[test]
    fn hover_is_scoped_to_live_sources_and_max_health() {
        let mut m = Minion::new(901, vanilla());
        let gem = db().id("BG20_GEM");
        let mut s = String::new();
        m.hp -= 1;
        write_changes(&mut s, 'X', 0, &m).unwrap();
        assert!(s.is_empty(), "damage is not a buff");
        m.gems = 2;
        m.gem_atk = 4;
        m.gem_hp = 6;
        m.record(Some(gem), ModKind::Add, 2, 3);
        m.record(None, ModKind::Tavern, 1, 2);
        m.record(Some(gem), ModKind::Add, 2, 3);
        m.add_stats(5, 8);
        let mut game = taverngym::Game::new(722, taverngym::RulesConfig::from_json(super::super::PRESET).unwrap());
        game.players[0].board.push(m);
        game.with_recruit(0, |c| c.buff_temp(901, 1, 4));
        let mut m = game.players[0].board.pop().unwrap();
        for zone in ['H', 'B', 'S', 'C', 'X'] {
            s.clear();
            write_changes(&mut s, zone, 2, &m).unwrap();
            assert_eq!(s, format!("MOD|{zone}|2|901|ADD,BG20_GEM,4,6|SHOP,,1,2|TEMP,,1,4\n"));
        }
        m.record(None, ModKind::Set, 123, 456);
        m.atk = 123;
        m.max_hp = 456;
        m.hp = 18;
        s.clear();
        write_changes(&mut s, 'X', 1, &m).unwrap();
        assert_eq!(s, "MOD|X|1|901|SET,,123,456\n");
        m.max_hp += 7;
        s.clear();
        write_changes(&mut s, 'B', 1, &m).unwrap();
        assert!(s.contains("OTHER,,0,7"));
    }
}
